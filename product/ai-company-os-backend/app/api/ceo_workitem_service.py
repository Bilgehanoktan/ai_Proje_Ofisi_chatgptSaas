"""T05 (E06-04, E06-11) Server-side CEO WorkItem POST + same-ID GET readback service.

Binds:
  - T02: postgres_t02_iam_org_store (atomic HUMAN IAM/ORG FOR SHARE fence + existence-leak denial)
  - T03/T04: postgres_t03_workitem_store (atomic 5-table WorkItem persistence + idempotency/CAS)
  - E06-04: Real server-side Project revision + POST create + same-ID GET readback
  - E06-11: Explicit conflict (409), commit interruption UNKNOWN (503, fail-closed),
            and freshness / project_revision drift detection (CURRENT vs STALE_REVISION)
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from hmac import compare_digest
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    authorize_and_persist_workitem_atomic,
    authorize_human_action_for_write,
    verify_db_clock_session_before_commit,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03IdempotencyConflictError,
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
)


class CommitInterruptedError(RuntimeError):
    """Raised when transport or commit acknowledgement is interrupted after write attempt."""


@dataclass(frozen=True)
class CeoWorkItemPostResponse:
    status_code: int
    outcome: str
    reason: str
    workitem_id: str | None = None
    event_id: str | None = None
    version: int | None = None
    project_revision_no: int | None = None
    idempotent_replay: bool = False
    committed: bool = False
    decision: str = field(default="HOLD", init=False)
    dispatch_allowed: bool = field(default=False, init=False)
    protected_commit_ratified: bool = field(default=False, init=False)


@dataclass(frozen=True)
class CeoWorkItemGetResponse:
    status_code: int
    outcome: str
    reason: str
    workitem_id: str | None = None
    project_id: str | None = None
    project_revision_no: int | None = None
    current_project_revision_no: int | None = None
    freshness: str | None = None
    worktype_id: str | None = None
    worktype_version: str | None = None
    binding_revision: str | None = None
    requester_principal_id: str | None = None
    latest_event_id: str | None = None
    outbox_dispatched: bool | None = None
    decision: str = field(default="HOLD", init=False)
    dispatch_allowed: bool = field(default=False, init=False)


@contextmanager
def _transaction_cursor(conn: Any):
    """Close before COMMIT; preserve the original failure if cleanup also fails."""
    cur = conn.cursor()
    try:
        yield cur
    except BaseException:
        try:
            cur.close()
        except BaseException:
            pass
        raise
    else:
        cur.close()


def ceo_post_workitem(
    conn: Any,
    *,
    scope: T03Scope,
    credential: str,
    now_epoch: int,
    expected_issuer_ref: str,
    command: T03WorkItemPersistCommand,
    enforce_db_clock_precommit: bool = False,
) -> CeoWorkItemPostResponse:
    """E06-04 + E06-11: Authorize via T02, persist via T03, handle conflict & UNKNOWN safely."""
    # FOR SHARE locks and T03 writes must survive until the same COMMIT.
    if getattr(conn, "autocommit", None) is not False:
        return CeoWorkItemPostResponse(403, "DENIED", "T02_AUTHZ_DENIED")
    try:
        with _transaction_cursor(conn) as cur:
            auth_ctx, receipt = authorize_and_persist_workitem_atomic(
                cur,
                scope=scope,
                credential=credential,
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
                command=command,
            )
            if enforce_db_clock_precommit:
                expected_rev = int(auth_ctx.authz_revision.removeprefix("authz-v"))
                verify_db_clock_session_before_commit(
                    cur,
                    scope=scope,
                    session_id=auth_ctx.session_id,
                    expected_authz_revision=expected_rev,
                )
    except T02AuthzDeniedError:
        conn.rollback()
        return CeoWorkItemPostResponse(
            status_code=403,
            outcome="DENIED",
            reason="T02_AUTHZ_DENIED",
            committed=False,
        )
    except (T03IdempotencyConflictError, T03StoreConflictError) as exc:
        conn.rollback()
        return CeoWorkItemPostResponse(
            status_code=409,
            outcome="CONFLICT",
            reason=str(exc),
            committed=False,
        )
    except T03StoreError as exc:
        conn.rollback()
        return CeoWorkItemPostResponse(
            status_code=422,
            outcome="REJECTED",
            reason=str(exc),
            committed=False,
        )
    except BaseException:
        # Unexpected driver/cursor failure before COMMIT: roll back, never commit.
        try:
            conn.rollback()
        except BaseException:
            pass
        raise

    try:
        conn.commit()
    except Exception:
        # E06-11 / E02-10: Commit acknowledgement interrupted -> UNKNOWN, never fake success.
        return CeoWorkItemPostResponse(
            status_code=503,
            outcome="UNKNOWN",
            reason="COMMIT_OUTCOME_UNKNOWN",
            workitem_id=receipt.workitem_id,
            event_id=receipt.event_id,
            version=receipt.version,
            project_revision_no=command.project_revision_no,
            idempotent_replay=receipt.idempotent_replay,
            committed=False,
        )
    except BaseException as exc:
        # Cancellation after COMMIT starts is also ambiguous; never roll back/retry.
        raise CommitInterruptedError("COMMIT_OUTCOME_UNKNOWN") from exc

    return CeoWorkItemPostResponse(
        status_code=200 if receipt.idempotent_replay else 201,
        outcome="REPLAYED" if receipt.idempotent_replay else "CREATED_HOLD",
        reason="IDEMPOTENT_REPLAY" if receipt.idempotent_replay else "PERSISTED_ISOLATED_DEV_HOLD",
        workitem_id=receipt.workitem_id,
        event_id=receipt.event_id,
        version=receipt.version,
        project_revision_no=command.project_revision_no,
        idempotent_replay=receipt.idempotent_replay,
        committed=True,
    )


def ceo_get_workitem_same_id(
    conn: Any,
    *,
    scope: T03Scope,
    credential: str,
    now_epoch: int,
    expected_issuer_ref: str,
    project_id: str,
    workitem_id: str,
    expected_project_revision_no: int | None = None,
) -> CeoWorkItemGetResponse:
    """E06-04 + E06-11 + E10-06: Same-ID readback with T02 READ fence and freshness check."""
    # An autocommit read releases the authorization fence before readback.
    if getattr(conn, "autocommit", None) is not False:
        return CeoWorkItemGetResponse(403, "DENIED", "T02_AUTHZ_DENIED")
    try:
        with _transaction_cursor(conn) as cur:
            authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=credential,
                project_id=project_id,
                action="READ",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT w.workitem_id, w.project_id, w.project_revision_no, p.current_revision, "
                "w.worktype_id, w.worktype_version, w.binding_revision, w.requester_principal_id "
                "FROM t03_a1_candidate.workitem_heads w "
                "JOIN t03_a1_candidate.project_heads p "
                "  ON p.tenant_id = w.tenant_id AND p.company_id = w.company_id "
                " AND p.environment_id = w.environment_id AND p.project_id = w.project_id "
                "WHERE w.tenant_id = %s AND w.company_id = %s AND w.environment_id = %s "
                "  AND w.project_id = %s AND w.workitem_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                return CeoWorkItemGetResponse(
                    status_code=404,
                    outcome="NOT_FOUND",
                    reason="WORKITEM_NOT_FOUND",
                )

            (
                found_wid,
                found_pid,
                wi_proj_rev,
                cur_proj_rev,
                wt_id,
                wt_ver,
                bind_rev,
                req_principal,
            ) = row

            cur.execute(
                "SELECT event_id FROM t03_a1_candidate.workitem_events "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                "  AND project_id = %s AND workitem_id = %s ORDER BY seq_no DESC LIMIT 1",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id),
            )
            ev_row = cur.fetchone()
            latest_event_id = ev_row[0] if ev_row is not None else None

            cur.execute(
                "SELECT dispatched FROM t03_a1_candidate.workitem_outbox "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                "  AND project_id = %s AND workitem_id = %s ORDER BY event_id DESC LIMIT 1",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id),
            )
            ob_row = cur.fetchone()
            outbox_dispatched = bool(ob_row[0]) if ob_row is not None else None
        conn.rollback()
    except T02AuthzDeniedError:
        conn.rollback()
        return CeoWorkItemGetResponse(403, "DENIED", "T02_AUTHZ_DENIED")
    except BaseException:
        try:
            conn.rollback()
        except BaseException:
            pass
        raise

    if expected_project_revision_no is not None and int(cur_proj_rev) != int(expected_project_revision_no):
        freshness = "STALE_REVISION"
    elif int(wi_proj_rev) != int(cur_proj_rev):
        freshness = "PROJECT_ADVANCED"
    else:
        freshness = "CURRENT"

    return CeoWorkItemGetResponse(
        status_code=200,
        outcome="FOUND_HOLD",
        reason="SAME_ID_READBACK_VERIFIED",
        workitem_id=found_wid,
        project_id=found_pid,
        project_revision_no=int(wi_proj_rev),
        current_project_revision_no=int(cur_proj_rev),
        freshness=freshness,
        worktype_id=wt_id,
        worktype_version=wt_ver,
        binding_revision=bind_rev,
        requester_principal_id=req_principal,
        latest_event_id=latest_event_id,
        outbox_dispatched=outbox_dispatched,
    )


def reconcile_unknown_workitem_commit(
    conn: Any,
    *,
    scope: T03Scope,
    credential: str,
    now_epoch: int,
    expected_issuer_ref: str,
    project_id: str,
    idempotency_key: str,
    expected_request_digest: str,
) -> CeoWorkItemPostResponse:
    """E06-11/T04 (D0): Deterministic readback reconciliation after COMMIT_OUTCOME_UNKNOWN (no blind retry)."""
    if getattr(conn, "autocommit", None) is not False:
        return CeoWorkItemPostResponse(403, "DENIED", "T02_AUTHZ_DENIED")
    try:
        with _transaction_cursor(conn) as cur:
            authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=credential,
                project_id=project_id,
                action="READ",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT f.request_digest, f.workitem_id, w.project_revision_no, w.version "
                "FROM t03_a1_candidate.workitem_fences f "
                "JOIN t03_a1_candidate.workitem_heads w "
                "  ON w.tenant_id = f.tenant_id AND w.company_id = f.company_id "
                " AND w.environment_id = f.environment_id AND w.workitem_id = f.workitem_id "
                "WHERE f.tenant_id = %s AND f.company_id = %s AND f.environment_id = %s "
                "  AND f.idempotency_key = %s AND w.project_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id, idempotency_key, project_id),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                return CeoWorkItemPostResponse(
                    status_code=404,
                    outcome="RECONCILED_NOT_COMMITTED",
                    reason="NO_DURABLE_FENCE_FOUND",
                    committed=False,
                )
            stored_digest, workitem_id, proj_rev_no, version = row
            if not isinstance(stored_digest, str) or not compare_digest(stored_digest, expected_request_digest):
                conn.rollback()
                return CeoWorkItemPostResponse(
                    status_code=409,
                    outcome="CONFLICT",
                    reason="RECONCILE_REQUEST_DIGEST_MISMATCH",
                    workitem_id=workitem_id,
                    committed=False,
                )
            cur.execute(
                "SELECT event_id FROM t03_a1_candidate.workitem_events "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                "  AND project_id = %s AND workitem_id = %s ORDER BY seq_no DESC LIMIT 1",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id),
            )
            ev_row = cur.fetchone()
            event_id = ev_row[0] if ev_row is not None else None
        conn.rollback()
    except T02AuthzDeniedError:
        conn.rollback()
        return CeoWorkItemPostResponse(403, "DENIED", "T02_AUTHZ_DENIED")
    except BaseException:
        try:
            conn.rollback()
        except BaseException:
            pass
        raise

    return CeoWorkItemPostResponse(
        status_code=200,
        outcome="RECONCILED_COMMITTED",
        reason="DURABLE_COMMIT_VERIFIED_BY_READBACK",
        workitem_id=workitem_id,
        event_id=event_id,
        version=int(version),
        project_revision_no=int(proj_rev_no),
        idempotent_replay=True,
        committed=True,
    )
