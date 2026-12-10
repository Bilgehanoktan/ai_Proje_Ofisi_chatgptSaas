"""Isolated DEV PostgreSQL server-side reader for WorkItem HEAD/EVENT/OUTBOX/FENCE/AUDIT
and ScopeBinding, wired into workitem_pipeline.run_connected_workitem_pipeline(authority_readback_provider).

All observed_pin fields (including binding_revision, publish_ref, entitlement_ref, issuer_ref,
authz_revision, policy_epoch, witness_epoch) are read directly from PostgreSQL columns and
compared against caller-supplied expected_pin via inspect_workitem_authority_readback().

Classification: ISOLATED_DEV_CANDIDATE_READBACK_ONLY.
Reads from a fresh REPEATABLE READ READ ONLY connection, rolls back and closes it.
Never presents test data as real authority; always preserves fail-closed HOLD.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from app.core.agent_runtime.lifecycle import token, uint
from app.core.orchestrator.postgres_scope_binding_reader import (
    ScopeBindingReadbackError,
    ScopeBindingReadbackRecord,
    check_d0_readonly_context,
    read_historical_scope_binding_on_cursor,
    read_scope_binding_on_cursor,
)
from app.core.transaction.readback_review import (
    ReadbackReview,
    WorkItemAuthorityPins,
    WorkItemReadbackPin,
    WorkItemRoleReadback,
    inspect_workitem_authority_readback,
)
from app.core.transaction.review import WorkItemRequestDraft, digest_ok, inspect_workitem_request

_READ_ONLY_CONFIG = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
_BACKEND_PID_SQL = "SELECT pg_backend_pid()"

_WORKITEM_HEAD_SQL = (
    "SELECT workitem_id, project_revision_no, project_revision_ref, "
    "       worktype_id, worktype_version, binding_revision, publish_ref, "
    "       entitlement_ref, issuer_ref, authz_revision, policy_epoch, witness_epoch, "
    "       plan_ref, plan_revision, workowner_ref, "
    "       request_kind, mutation_kind, creation_anchor, request_digest, "
    "       idempotency_key, requester_principal_id, iam_session_id, state, version "
    "FROM t03_a1_candidate.workitem_heads "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND idempotency_key = %s"
)

_WORKITEM_EVENT_SQL = (
    "SELECT seq_no, event_id, event_type, payload_digest "
    "FROM t03_a1_candidate.workitem_events "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND workitem_id = %s "
    "ORDER BY seq_no ASC"
)

_WORKITEM_OUTBOX_SQL = (
    "SELECT event_id, payload_digest, dispatched "
    "FROM t03_a1_candidate.workitem_outbox "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND workitem_id = %s"
)

_WORKITEM_FENCE_SQL = (
    "SELECT idempotency_key, mutation_kind, request_digest, fence_digest, workitem_id "
    "FROM t03_a1_candidate.workitem_fences "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND idempotency_key = %s"
)

_WORKITEM_AUDIT_SQL = (
    "SELECT tx_id, principal_id, iam_session_id, action, audit_digest "
    "FROM t03_a1_candidate.workitem_audit "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND workitem_id = %s"
)


class WorkItemReadbackError(ValueError):
    """Fail-closed error when server-side WorkItem HEAD/event readback fails."""


@dataclass(frozen=True)
class WorkItemReadbackContext:
    """Caller-pinned expected reference metadata for isolated DEV comparison (never substituted into observed DB pins)."""

    publish_ref: str
    entitlement_ref: str
    binding_revision: str
    issuer_ref: str
    session_ref: str
    authz_revision: str
    policy_epoch: int
    witness_epoch: int
    activation_ref: str | None = None
    expected_workitem_id: str | None = None
    expected_event_id: str | None = None


@dataclass(frozen=True)
class WorkItemAuthorityReadbackSnapshot:
    """Verified isolated DEV server-side readback bundle; always HOLD and non-authoritative."""

    workitem_id: str
    persistent_event_id: str
    tx_id: str
    current_project_revision_no: int
    current_project_revision_ref: str
    scope_binding: ScopeBindingReadbackRecord
    expected_pin: WorkItemReadbackPin
    observed_pin: WorkItemReadbackPin
    role_rows: tuple[WorkItemRoleReadback, ...]
    review: ReadbackReview
    backend_pid: int | None
    decision: str = "HOLD"
    authoritative: bool = False
    commit_allowed: bool = False
    classification: str = "ISOLATED_DEV_CANDIDATE_READBACK_ONLY"


def _strip_sha256_hex(value: object, err_code: str) -> str:
    if type(value) is not str:
        raise WorkItemReadbackError(err_code)
    raw = value[7:] if value.startswith("sha256:") else value
    if not digest_ok(raw):
        raise WorkItemReadbackError(err_code)
    return raw


def _validate_context(ctx: WorkItemReadbackContext) -> None:
    if type(ctx) is not WorkItemReadbackContext:
        raise WorkItemReadbackError("WORKITEM_READBACK_CONTEXT_HOLD")
    if not all(
        type(v) is str and token(v)
        for v in (
            ctx.publish_ref,
            ctx.entitlement_ref,
            ctx.binding_revision,
            ctx.issuer_ref,
            ctx.session_ref,
            ctx.authz_revision,
        )
    ):
        raise WorkItemReadbackError("WORKITEM_READBACK_CONTEXT_TOKENS_HOLD")
    if not uint(ctx.policy_epoch) or not uint(ctx.witness_epoch):
        raise WorkItemReadbackError("WORKITEM_READBACK_CONTEXT_EPOCHS_HOLD")
    if ctx.activation_ref is not None and (type(ctx.activation_ref) is not str or not token(ctx.activation_ref)):
        raise WorkItemReadbackError("WORKITEM_READBACK_ACTIVATION_REF_HOLD")
    if ctx.expected_workitem_id is not None and (
        type(ctx.expected_workitem_id) is not str or not token(ctx.expected_workitem_id)
    ):
        raise WorkItemReadbackError("WORKITEM_READBACK_EXPECTED_ID_HOLD")
    if ctx.expected_event_id is not None and (
        type(ctx.expected_event_id) is not str or not token(ctx.expected_event_id)
    ):
        raise WorkItemReadbackError("WORKITEM_READBACK_EXPECTED_EVENT_HOLD")


def read_workitem_authority_snapshot(
    connect: Callable[[], object],
    draft: WorkItemRequestDraft,
    context: WorkItemReadbackContext,
) -> WorkItemAuthorityReadbackSnapshot:
    """Read ScopeBinding + WorkItem HEAD/EVENT/OUTBOX/FENCE/AUDIT in one REPEATABLE READ READ ONLY snapshot."""
    if not inspect_workitem_request(draft).structural_match:
        raise WorkItemReadbackError("WORKITEM_DRAFT_HOLD")
    _validate_context(context)

    db = None
    snapshot: WorkItemAuthorityReadbackSnapshot | None = None
    try:
        db = connect()
        status = db.info.transaction_status
        if db.autocommit is not False or isinstance(status, bool) or not isinstance(status, int) or status != 0:
            raise WorkItemReadbackError("D0_PG_WORKITEM_FRESH_CONNECTION_HOLD")
        with db.cursor() as cursor:
            cursor.execute(_READ_ONLY_CONFIG)
            cursor.execute("SET LOCAL statement_timeout='5s'")
            cursor.execute("SET LOCAL lock_timeout='2s'")
            before = check_d0_readonly_context(cursor)

            backend_pid: int | None = None
            cursor.execute(_BACKEND_PID_SQL)
            pid_row = cursor.fetchone()
            if isinstance(pid_row, (tuple, list)) and len(pid_row) == 1 and type(pid_row[0]) is int:
                backend_pid = pid_row[0]

            # 1. Server-side catalog & ScopeBinding readback (100% DB-column sourced)
            scope_binding = read_scope_binding_on_cursor(cursor, draft)

            s = draft.scope
            # 2. WorkItem HEAD readback (100% DB-column sourced)
            cursor.execute(
                _WORKITEM_HEAD_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, draft.idempotency_key),
            )
            head_row = cursor.fetchone()
            if head_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_HEAD_MISSING_HOLD")
            (
                workitem_id,
                proj_rev_no,
                proj_rev_ref,
                wt_id,
                wt_ver,
                head_binding_revision,
                head_publish_ref,
                head_entitlement_ref,
                head_issuer_ref,
                head_authz_revision,
                head_policy_epoch,
                head_witness_epoch,
                plan_ref,
                plan_rev,
                workowner_ref,
                req_kind,
                mut_kind,
                creation_anchor,
                request_digest,
                idem_key,
                requester_principal_id,
                iam_session_id,
                head_state,
                head_version,
            ) = head_row

            if (
                type(workitem_id) is not str
                or not token(workitem_id)
                or proj_rev_no != scope_binding.current_revision_no
                or proj_rev_ref != scope_binding.current_revision_ref
                or wt_id != draft.worktype
                or wt_ver != draft.worktype_version
                or head_binding_revision != scope_binding.binding_revision
                or head_publish_ref != scope_binding.publish_ref
                or head_entitlement_ref != scope_binding.entitlement_ref
                or not all(
                    type(v) is str and token(v)
                    for v in (head_issuer_ref, head_authz_revision, iam_session_id)
                )
                or not uint(head_policy_epoch)
                or not uint(head_witness_epoch)
                or plan_ref != draft.plan_ref
                or plan_rev != draft.plan_revision
                or workowner_ref != draft.workowner_ref
                or req_kind != "HUMAN_WORKITEM_REQUEST"
                or mut_kind != "T1_PROTECTED_MUTATION"
                or idem_key != draft.idempotency_key
                or requester_principal_id != s.principal_id
                or head_state not in ("CREATED", "HOLD")
                or type(head_version) is not int
                or head_version != 1
            ):
                raise WorkItemReadbackError("WORKITEM_HEAD_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(creation_anchor, "WORKITEM_CREATION_ANCHOR_HOLD")
            request_digest_hex = _strip_sha256_hex(request_digest, "WORKITEM_REQUEST_DIGEST_HOLD")

            # 3. Persistent WorkItem EVENT readback
            cursor.execute(
                _WORKITEM_EVENT_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            event_row = cursor.fetchone()
            if event_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_EVENT_MISSING_HOLD")
            seq_no, event_id, event_type, event_payload_digest = event_row
            if (
                type(seq_no) is not int
                or seq_no != 1
                or type(event_id) is not str
                or not token(event_id)
                or type(event_type) is not str
                or not event_type
            ):
                raise WorkItemReadbackError("WORKITEM_EVENT_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(event_payload_digest, "WORKITEM_EVENT_DIGEST_HOLD")

            # 4. WorkItem OUTBOX readback (must match persistent event_id and remain undispatched)
            cursor.execute(
                _WORKITEM_OUTBOX_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            outbox_row = cursor.fetchone()
            if outbox_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_OUTBOX_MISSING_HOLD")
            outbox_event_id, outbox_payload_digest, dispatched = outbox_row
            if (
                outbox_event_id != event_id
                or outbox_payload_digest != event_payload_digest
                or dispatched is not False
            ):
                raise WorkItemReadbackError("WORKITEM_EVENT_OUTBOX_LINK_HOLD")

            # 5. WorkItem FENCE readback
            cursor.execute(
                _WORKITEM_FENCE_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, draft.idempotency_key),
            )
            fence_row = cursor.fetchone()
            if fence_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_FENCE_MISSING_HOLD")
            f_idem, f_mut_kind, f_req_digest, f_fence_digest, f_wid = fence_row
            if (
                f_idem != draft.idempotency_key
                or f_mut_kind != "T1_PROTECTED_MUTATION"
                or f_req_digest != request_digest
                or f_wid != workitem_id
            ):
                raise WorkItemReadbackError("WORKITEM_FENCE_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(f_fence_digest, "WORKITEM_FENCE_DIGEST_HOLD")

            # 6. WorkItem AUDIT readback
            cursor.execute(
                _WORKITEM_AUDIT_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            audit_row = cursor.fetchone()
            if audit_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_AUDIT_MISSING_HOLD")
            tx_id, audit_principal_id, audit_session_id, audit_action, audit_digest = audit_row
            if (
                type(tx_id) is not str
                or not token(tx_id)
                or audit_principal_id != s.principal_id
                or audit_session_id != iam_session_id
                or type(audit_action) is not str
                or not audit_action
            ):
                raise WorkItemReadbackError("WORKITEM_AUDIT_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(audit_digest, "WORKITEM_AUDIT_DIGEST_HOLD")

            if check_d0_readonly_context(cursor) != before:
                raise WorkItemReadbackError("D0_PG_WORKITEM_CONTEXT_CHANGED")

            # Observed pin is built strictly from PostgreSQL columns
            wt_digest_hex = scope_binding.authorities.worktype.content_digest
            observed_pin = WorkItemReadbackPin(
                draft=draft,
                request_id=workitem_id,
                transaction_ref=tx_id,
                version=head_version,
                request_digest=request_digest_hex,
                worktype_digest=wt_digest_hex,
                publish_ref=head_publish_ref,
                entitlement_ref=head_entitlement_ref,
                issuer_ref=head_issuer_ref,
                session_ref=iam_session_id,
                authz_revision=head_authz_revision,
                policy_epoch=head_policy_epoch,
                witness_epoch=head_witness_epoch,
                authorities=scope_binding.authorities,
            )

            # Expected pin uses caller context pins; any drift vs DB-sourced observed_pin fails closed
            expected_authorities = WorkItemAuthorityPins(
                project=scope_binding.authorities.project,
                worktype=replace(scope_binding.authorities.worktype, publish_ref=context.publish_ref),
                binding=replace(
                    scope_binding.authorities.binding,
                    revision=context.binding_revision,
                    publish_ref=context.publish_ref,
                    entitlement_ref=context.entitlement_ref,
                    activation_ref=context.activation_ref,
                ),
            )
            expected_id = context.expected_workitem_id or workitem_id
            expected_pin = WorkItemReadbackPin(
                draft=draft,
                request_id=expected_id,
                transaction_ref=tx_id,
                version=1,
                request_digest=request_digest_hex,
                worktype_digest=wt_digest_hex,
                publish_ref=context.publish_ref,
                entitlement_ref=context.entitlement_ref,
                issuer_ref=context.issuer_ref,
                session_ref=context.session_ref,
                authz_revision=context.authz_revision,
                policy_epoch=context.policy_epoch,
                witness_epoch=context.witness_epoch,
                authorities=expected_authorities,
            )

            if context.expected_event_id is not None and event_id != context.expected_event_id:
                raise WorkItemReadbackError("WORKITEM_EXPECTED_EVENT_ID_MISMATCH_HOLD")

            role_rows = (
                WorkItemRoleReadback(role="AUDIT", record_id=f"audit-{tx_id}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="EVENT", record_id=f"event-{event_id}", pin=observed_pin, event_ref=event_id, dispatchable=False),
                WorkItemRoleReadback(role="FENCE", record_id=f"fence-{draft.idempotency_key}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="HEAD", record_id=workitem_id, pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="MUTATION", record_id=f"mut-{tx_id}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="OUTBOX", record_id=f"outbox-{outbox_event_id}", pin=observed_pin, event_ref=outbox_event_id, dispatchable=False),
            )

            review = inspect_workitem_authority_readback(
                draft,
                expected_pin,
                observed_pin,
                role_rows,
                outcome_unknown=False,
            )
            if review.commit_allowed or review.committed or not review.structural_match:
                raise WorkItemReadbackError(f"WORKITEM_AUTHORITY_READBACK_HOLD:{review.reason}")

            snapshot = WorkItemAuthorityReadbackSnapshot(
                workitem_id=workitem_id,
                persistent_event_id=event_id,
                tx_id=tx_id,
                current_project_revision_no=scope_binding.current_revision_no,
                current_project_revision_ref=scope_binding.current_revision_ref,
                scope_binding=scope_binding,
                expected_pin=expected_pin,
                observed_pin=observed_pin,
                role_rows=role_rows,
                review=review,
                backend_pid=backend_pid,
            )
    except (WorkItemReadbackError, ScopeBindingReadbackError):
        raise
    except Exception as exc:
        raise WorkItemReadbackError("D0_PG_WORKITEM_READBACK_HOLD") from exc
    finally:
        if db is not None:
            cleanup_err = None
            try:
                db.rollback()
            except Exception as exc:  # pragma: no cover - defensive cleanup guard
                cleanup_err = exc
            finally:
                try:
                    db.close()
                except Exception as exc:  # pragma: no cover - defensive cleanup guard
                    if cleanup_err is None:
                        cleanup_err = exc
            if cleanup_err is not None:
                raise WorkItemReadbackError("D0_PG_WORKITEM_CLEANUP_HOLD") from cleanup_err

    assert snapshot is not None
    return snapshot


@dataclass(frozen=True)
class HistoricalWorkItemReadbackSnapshot:
    """Verified isolated DEV historical WorkItem readback bound to its original ScopeBinding revision.

    Explicitly NOT eligible as current authority; always HOLD and non-authoritative.
    """

    workitem_id: str
    persistent_event_id: str
    tx_id: str
    original_binding_revision: str
    original_binding_active: bool
    superseded_by_current_binding_revision: str | None
    scope_binding: ScopeBindingReadbackRecord
    expected_pin: WorkItemReadbackPin
    observed_pin: WorkItemReadbackPin
    role_rows: tuple[WorkItemRoleReadback, ...]
    review: ReadbackReview
    backend_pid: int | None
    eligible_as_current_authority: bool = False
    decision: str = "HOLD"
    authoritative: bool = False
    commit_allowed: bool = False
    classification: str = "ISOLATED_DEV_HISTORICAL_READBACK_ONLY"


def read_historical_workitem_snapshot(
    connect: Callable[[], object],
    draft: WorkItemRequestDraft,
    context: WorkItemReadbackContext,
) -> HistoricalWorkItemReadbackSnapshot:
    """Read an existing WorkItem and its original historical ScopeBinding revision in REPEATABLE READ READ ONLY.

    Historical references remain readable even after a newer ScopeBinding revision becomes active,
    but are NEVER accepted as current authority (eligible_as_current_authority=False, decision=HOLD).
    """
    if not inspect_workitem_request(draft).structural_match:
        raise WorkItemReadbackError("WORKITEM_DRAFT_HOLD")
    _validate_context(context)

    db = None
    snapshot: HistoricalWorkItemReadbackSnapshot | None = None
    try:
        db = connect()
        status = db.info.transaction_status
        if db.autocommit is not False or isinstance(status, bool) or not isinstance(status, int) or status != 0:
            raise WorkItemReadbackError("D0_PG_WORKITEM_FRESH_CONNECTION_HOLD")
        with db.cursor() as cursor:
            cursor.execute(_READ_ONLY_CONFIG)
            cursor.execute("SET LOCAL statement_timeout='5s'")
            cursor.execute("SET LOCAL lock_timeout='2s'")
            before = check_d0_readonly_context(cursor)

            backend_pid: int | None = None
            cursor.execute(_BACKEND_PID_SQL)
            pid_row = cursor.fetchone()
            if isinstance(pid_row, (tuple, list)) and len(pid_row) == 1 and type(pid_row[0]) is int:
                backend_pid = pid_row[0]

            s = draft.scope
            # 1. Read WorkItem HEAD first to get its original binding_revision
            cursor.execute(
                _WORKITEM_HEAD_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, draft.idempotency_key),
            )
            head_row = cursor.fetchone()
            if head_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_HEAD_MISSING_HOLD")
            (
                workitem_id,
                proj_rev_no,
                proj_rev_ref,
                wt_id,
                wt_ver,
                head_binding_revision,
                head_publish_ref,
                head_entitlement_ref,
                head_issuer_ref,
                head_authz_revision,
                head_policy_epoch,
                head_witness_epoch,
                plan_ref,
                plan_rev,
                workowner_ref,
                req_kind,
                mut_kind,
                creation_anchor,
                request_digest,
                idem_key,
                requester_principal_id,
                iam_session_id,
                head_state,
                head_version,
            ) = head_row

            # 2. Read original historical ScopeBinding row referenced by workitem_heads
            hist_binding = read_historical_scope_binding_on_cursor(
                cursor,
                draft,
                binding_revision=head_binding_revision,
            )

            # 3. Also inspect current active ScopeBinding (if any) to surface supersession
            superseded_by: str | None = None
            try:
                current_binding = read_scope_binding_on_cursor(cursor, draft)
                if current_binding.binding_revision != hist_binding.binding_revision:
                    superseded_by = current_binding.binding_revision
            except ScopeBindingReadbackError:
                superseded_by = None

            if (
                type(workitem_id) is not str
                or not token(workitem_id)
                or proj_rev_no != hist_binding.current_revision_no
                or proj_rev_ref != hist_binding.current_revision_ref
                or wt_id != draft.worktype
                or wt_ver != draft.worktype_version
                or head_binding_revision != hist_binding.binding_revision
                or head_publish_ref != hist_binding.publish_ref
                or head_entitlement_ref != hist_binding.entitlement_ref
                or not all(
                    type(v) is str and token(v)
                    for v in (head_issuer_ref, head_authz_revision, iam_session_id)
                )
                or not uint(head_policy_epoch)
                or not uint(head_witness_epoch)
                or plan_ref != draft.plan_ref
                or plan_rev != draft.plan_revision
                or workowner_ref != draft.workowner_ref
                or req_kind != "HUMAN_WORKITEM_REQUEST"
                or mut_kind != "T1_PROTECTED_MUTATION"
                or idem_key != draft.idempotency_key
                or requester_principal_id != s.principal_id
                or head_state not in ("CREATED", "HOLD")
                or type(head_version) is not int
                or head_version != 1
            ):
                raise WorkItemReadbackError("WORKITEM_HISTORICAL_HEAD_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(creation_anchor, "WORKITEM_CREATION_ANCHOR_HOLD")
            request_digest_hex = _strip_sha256_hex(request_digest, "WORKITEM_REQUEST_DIGEST_HOLD")

            cursor.execute(
                _WORKITEM_EVENT_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            event_row = cursor.fetchone()
            if event_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_EVENT_MISSING_HOLD")
            seq_no, event_id, event_type, event_payload_digest = event_row
            if (
                type(seq_no) is not int
                or seq_no != 1
                or type(event_id) is not str
                or not token(event_id)
                or type(event_type) is not str
                or not event_type
            ):
                raise WorkItemReadbackError("WORKITEM_EVENT_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(event_payload_digest, "WORKITEM_EVENT_DIGEST_HOLD")

            cursor.execute(
                _WORKITEM_OUTBOX_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            outbox_row = cursor.fetchone()
            if outbox_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_OUTBOX_MISSING_HOLD")
            outbox_event_id, outbox_payload_digest, dispatched = outbox_row
            if (
                outbox_event_id != event_id
                or outbox_payload_digest != event_payload_digest
                or dispatched is not False
            ):
                raise WorkItemReadbackError("WORKITEM_EVENT_OUTBOX_LINK_HOLD")

            cursor.execute(
                _WORKITEM_FENCE_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, draft.idempotency_key),
            )
            fence_row = cursor.fetchone()
            if fence_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_FENCE_MISSING_HOLD")
            f_idem, f_mut_kind, f_req_digest, f_fence_digest, f_wid = fence_row
            if (
                f_idem != draft.idempotency_key
                or f_mut_kind != "T1_PROTECTED_MUTATION"
                or f_req_digest != request_digest
                or f_wid != workitem_id
            ):
                raise WorkItemReadbackError("WORKITEM_FENCE_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(f_fence_digest, "WORKITEM_FENCE_DIGEST_HOLD")

            cursor.execute(
                _WORKITEM_AUDIT_SQL,
                (s.tenant_id, s.company_id, s.environment_id, s.project_ref, workitem_id),
            )
            audit_row = cursor.fetchone()
            if audit_row is None or cursor.fetchone() is not None:
                raise WorkItemReadbackError("WORKITEM_AUDIT_MISSING_HOLD")
            tx_id, audit_principal_id, audit_session_id, audit_action, audit_digest = audit_row
            if (
                type(tx_id) is not str
                or not token(tx_id)
                or audit_principal_id != s.principal_id
                or audit_session_id != iam_session_id
                or type(audit_action) is not str
                or not audit_action
            ):
                raise WorkItemReadbackError("WORKITEM_AUDIT_INVARIANT_MISMATCH_HOLD")
            _strip_sha256_hex(audit_digest, "WORKITEM_AUDIT_DIGEST_HOLD")

            if check_d0_readonly_context(cursor) != before:
                raise WorkItemReadbackError("D0_PG_WORKITEM_CONTEXT_CHANGED")

            wt_digest_hex = hist_binding.authorities.worktype.content_digest
            observed_pin = WorkItemReadbackPin(
                draft=draft,
                request_id=workitem_id,
                transaction_ref=tx_id,
                version=head_version,
                request_digest=request_digest_hex,
                worktype_digest=wt_digest_hex,
                publish_ref=head_publish_ref,
                entitlement_ref=head_entitlement_ref,
                issuer_ref=head_issuer_ref,
                session_ref=iam_session_id,
                authz_revision=head_authz_revision,
                policy_epoch=head_policy_epoch,
                witness_epoch=head_witness_epoch,
                authorities=hist_binding.authorities,
            )
            expected_authorities = WorkItemAuthorityPins(
                project=hist_binding.authorities.project,
                worktype=replace(hist_binding.authorities.worktype, publish_ref=context.publish_ref),
                binding=replace(
                    hist_binding.authorities.binding,
                    revision=context.binding_revision,
                    publish_ref=context.publish_ref,
                    entitlement_ref=context.entitlement_ref,
                    activation_ref=context.activation_ref,
                ),
            )
            expected_id = context.expected_workitem_id or workitem_id
            expected_pin = WorkItemReadbackPin(
                draft=draft,
                request_id=expected_id,
                transaction_ref=tx_id,
                version=1,
                request_digest=request_digest_hex,
                worktype_digest=wt_digest_hex,
                publish_ref=context.publish_ref,
                entitlement_ref=context.entitlement_ref,
                issuer_ref=context.issuer_ref,
                session_ref=context.session_ref,
                authz_revision=context.authz_revision,
                policy_epoch=context.policy_epoch,
                witness_epoch=context.witness_epoch,
                authorities=expected_authorities,
            )

            if context.expected_event_id is not None and event_id != context.expected_event_id:
                raise WorkItemReadbackError("WORKITEM_EXPECTED_EVENT_ID_MISMATCH_HOLD")

            role_rows = (
                WorkItemRoleReadback(role="AUDIT", record_id=f"audit-{tx_id}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="EVENT", record_id=f"event-{event_id}", pin=observed_pin, event_ref=event_id, dispatchable=False),
                WorkItemRoleReadback(role="FENCE", record_id=f"fence-{draft.idempotency_key}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="HEAD", record_id=workitem_id, pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="MUTATION", record_id=f"mut-{tx_id}", pin=observed_pin, event_ref=None, dispatchable=False),
                WorkItemRoleReadback(role="OUTBOX", record_id=f"outbox-{outbox_event_id}", pin=observed_pin, event_ref=outbox_event_id, dispatchable=False),
            )
            review = inspect_workitem_authority_readback(
                draft,
                expected_pin,
                observed_pin,
                role_rows,
                outcome_unknown=False,
            )
            if review.commit_allowed or review.committed or not review.structural_match:
                raise WorkItemReadbackError(f"WORKITEM_HISTORICAL_READBACK_HOLD:{review.reason}")

            snapshot = HistoricalWorkItemReadbackSnapshot(
                workitem_id=workitem_id,
                persistent_event_id=event_id,
                tx_id=tx_id,
                original_binding_revision=hist_binding.binding_revision,
                original_binding_active=hist_binding.binding_active,
                superseded_by_current_binding_revision=superseded_by,
                scope_binding=hist_binding,
                expected_pin=expected_pin,
                observed_pin=observed_pin,
                role_rows=role_rows,
                review=review,
                backend_pid=backend_pid,
            )
    except (WorkItemReadbackError, ScopeBindingReadbackError):
        raise
    except Exception as exc:
        raise WorkItemReadbackError("D0_PG_WORKITEM_HISTORICAL_READBACK_HOLD") from exc
    finally:
        if db is not None:
            cleanup_err = None
            try:
                db.rollback()
            except Exception as exc:  # pragma: no cover - defensive cleanup guard
                cleanup_err = exc
            finally:
                try:
                    db.close()
                except Exception as exc:  # pragma: no cover - defensive cleanup guard
                    if cleanup_err is None:
                        cleanup_err = exc
            if cleanup_err is not None:
                raise WorkItemReadbackError("D0_PG_WORKITEM_CLEANUP_HOLD") from cleanup_err

    assert snapshot is not None
    return snapshot


def build_postgres_authority_readback_provider(
    connect: Callable[[], object],
    context: WorkItemReadbackContext,
    *,
    on_snapshot: Callable[[WorkItemAuthorityReadbackSnapshot], None] | None = None,
) -> Callable[
    [WorkItemRequestDraft],
    tuple[WorkItemReadbackPin | None, WorkItemReadbackPin | None, tuple[WorkItemRoleReadback, ...], bool],
]:
    """Return an authority_readback_provider callable for run_connected_workitem_pipeline().

    The returned provider performs a fresh REPEATABLE READ READ ONLY server-side readback
    on each invocation and strictly preserves fail-closed HOLD semantics.
    """
    _validate_context(context)

    def _provider(
        draft: WorkItemRequestDraft,
    ) -> tuple[WorkItemReadbackPin | None, WorkItemReadbackPin | None, tuple[WorkItemRoleReadback, ...], bool]:
        snap = read_workitem_authority_snapshot(connect, draft, context)
        if on_snapshot is not None:
            on_snapshot(snap)
        return snap.expected_pin, snap.observed_pin, snap.role_rows, False

    return _provider
