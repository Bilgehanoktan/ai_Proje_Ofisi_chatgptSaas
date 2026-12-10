"""Isolated DEV PostgreSQL server-side reader for ProjectRevision, WorkTypeVersion,
and WorkTypeScopeBinding (t03_a1_candidate).

Classification: ISOLATED_DEV_CANDIDATE_READBACK_ONLY.
Never grants authority, entitlement, G8 approval, or protected COMMIT permission.
Every returned record remains fail-closed HOLD.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.core.agent_runtime.lifecycle import token
from app.core.transaction.readback_review import (
    ProjectRevisionPin,
    WorkItemAuthorityPins,
    WorkTypeScopeBindingPin,
    WorkTypeVersionPin,
)
from app.core.transaction.review import WorkItemRequestDraft, digest_ok, inspect_workitem_request

_READ_ONLY_CONFIG = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
_CONTEXT_CHECK = (
    "SELECT current_database(), current_setting('transaction_isolation'), "
    "current_setting('transaction_read_only'), rolsuper, rolbypassrls "
    "FROM pg_catalog.pg_roles WHERE rolname = current_user"
)

_PROJECT_CURRENT_REV_SQL = (
    "SELECT ph.current_revision, ph.workowner_ref, ph.status, "
    "       pr.revision_no, pr.revision_ref, pr.content_digest "
    "FROM t03_a1_candidate.project_heads AS ph "
    "JOIN t03_a1_candidate.project_revisions AS pr "
    "  ON pr.tenant_id = ph.tenant_id "
    " AND pr.company_id = ph.company_id "
    " AND pr.environment_id = ph.environment_id "
    " AND pr.project_id = ph.project_id "
    " AND pr.revision_no = ph.current_revision "
    "WHERE ph.tenant_id = %s "
    "  AND ph.company_id = %s "
    "  AND ph.environment_id = %s "
    "  AND ph.project_id = %s"
)

_WORKTYPE_VERSION_SQL = (
    "SELECT worktype_id, worktype_version, plan_digest, publication_owner_id, status "
    "FROM t03_a1_candidate.worktype_versions "
    "WHERE worktype_id = %s "
    "  AND worktype_version = %s"
)

_SCOPE_BINDING_SQL = (
    "SELECT binding_digest, active, bound_by "
    "FROM t03_a1_candidate.worktype_scope_bindings "
    "WHERE tenant_id = %s "
    "  AND company_id = %s "
    "  AND environment_id = %s "
    "  AND project_id = %s "
    "  AND worktype_id = %s "
    "  AND worktype_version = %s"
)


class ScopeBindingReadbackError(ValueError):
    """Fail-closed error when catalog or scope binding readback cannot be verified."""


@dataclass(frozen=True)
class ScopeBindingReadbackRecord:
    """Server-side isolated DEV readback of current Project revision, WorkTypeVersion, and ScopeBinding.

    Not an authoritative MI-02/03 approval, entitlement, or COMMIT grant.
    """

    authorities: WorkItemAuthorityPins
    current_revision_no: int
    current_revision_ref: str
    publication_owner_id: str
    binding_active: bool
    bound_by: str
    decision: str = "HOLD"
    authoritative: bool = False
    commit_allowed: bool = False
    classification: str = "ISOLATED_DEV_CANDIDATE_READBACK_ONLY"


def _strip_sha256_prefix(value: object, err_code: str) -> str:
    if type(value) is not str:
        raise ScopeBindingReadbackError(err_code)
    raw = value[7:] if value.startswith("sha256:") else value
    if not digest_ok(raw):
        raise ScopeBindingReadbackError(err_code)
    return raw


def check_d0_readonly_context(cursor) -> tuple:
    """Verify isolated DEV read-only snapshot boundary (mirrors postgres_snapshot._check_context)."""
    cursor.execute(_CONTEXT_CHECK)
    row = cursor.fetchone()
    if (
        not isinstance(row, (tuple, list))
        or len(row) != 5
        or not isinstance(row[0], str)
        or not row[0].startswith("aicos_d0_")
        or tuple(row[1:]) != ("repeatable read", "on", False, False)
        or type(row[3]) is not bool
        or type(row[4]) is not bool
        or cursor.fetchone() is not None
    ):
        raise ScopeBindingReadbackError("D0_PG_SCOPE_BINDING_CONTEXT_HOLD")
    return tuple(row)


def read_scope_binding_on_cursor(
    cursor,
    draft: WorkItemRequestDraft,
    *,
    publish_ref: str,
    entitlement_ref: str,
    binding_revision: str,
    activation_ref: str | None = None,
) -> ScopeBindingReadbackRecord:
    """Read and validate current Project revision, published WorkTypeVersion, and active ScopeBinding."""
    if not inspect_workitem_request(draft).structural_match:
        raise ScopeBindingReadbackError("WORKITEM_DRAFT_HOLD")
    if not all(type(v) is str and token(v) for v in (publish_ref, entitlement_ref, binding_revision)):
        raise ScopeBindingReadbackError("SCOPE_BINDING_REFERENCE_HOLD")
    if activation_ref is not None and (type(activation_ref) is not str or not token(activation_ref)):
        raise ScopeBindingReadbackError("SCOPE_BINDING_ACTIVATION_REF_HOLD")

    s = draft.scope
    scope_tuple = (s.tenant_id, s.company_id, s.environment_id)

    # 1. Project head + current revision (strictly reject stale or inactive project)
    cursor.execute(
        _PROJECT_CURRENT_REV_SQL,
        (s.tenant_id, s.company_id, s.environment_id, s.project_ref),
    )
    proj_row = cursor.fetchone()
    if proj_row is None or cursor.fetchone() is not None:
        raise ScopeBindingReadbackError("PROJECT_CURRENT_REVISION_MISSING_HOLD")
    current_rev_no, workowner_ref, proj_status, rev_no, rev_ref, rev_content_digest = proj_row
    if (
        type(current_rev_no) is not int
        or type(rev_no) is not int
        or current_rev_no < 1
        or rev_no != current_rev_no
        or proj_status != "ACTIVE"
    ):
        raise ScopeBindingReadbackError("PROJECT_HEAD_NOT_ACTIVE_CURRENT_HOLD")
    if rev_ref != draft.project_revision:
        raise ScopeBindingReadbackError("PROJECT_REVISION_NOT_CURRENT_HOLD")
    if workowner_ref != draft.workowner_ref:
        raise ScopeBindingReadbackError("PROJECT_WORKOWNER_MISMATCH_HOLD")
    rev_digest_hex = _strip_sha256_prefix(rev_content_digest, "PROJECT_REVISION_DIGEST_HOLD")

    # 2. Immutable WorkTypeVersion (must be PUBLISHED and match draft.plan_revision)
    cursor.execute(_WORKTYPE_VERSION_SQL, (draft.worktype, draft.worktype_version))
    wt_row = cursor.fetchone()
    if wt_row is None or cursor.fetchone() is not None:
        raise ScopeBindingReadbackError("WORKTYPE_VERSION_MISSING_HOLD")
    wt_id, wt_ver, plan_digest, pub_owner_id, wt_status = wt_row
    if (
        wt_id != draft.worktype
        or wt_ver != draft.worktype_version
        or wt_status != "PUBLISHED"
        or plan_digest != draft.plan_revision
        or type(pub_owner_id) is not str
        or not token(pub_owner_id)
    ):
        raise ScopeBindingReadbackError("WORKTYPE_VERSION_NOT_PUBLISHED_HOLD")

    # 3. Scoped WorkTypeScopeBinding (must exist and be active=TRUE)
    cursor.execute(
        _SCOPE_BINDING_SQL,
        (s.tenant_id, s.company_id, s.environment_id, s.project_ref, draft.worktype, draft.worktype_version),
    )
    bind_row = cursor.fetchone()
    if bind_row is None or cursor.fetchone() is not None:
        raise ScopeBindingReadbackError("SCOPE_BINDING_MISSING_HOLD")
    binding_digest, active, bound_by = bind_row
    if active is not True:
        raise ScopeBindingReadbackError("SCOPE_BINDING_INACTIVE_HOLD")
    if type(bound_by) is not str or not token(bound_by):
        raise ScopeBindingReadbackError("SCOPE_BINDING_ACTOR_HOLD")
    binding_digest_hex = _strip_sha256_prefix(binding_digest, "SCOPE_BINDING_DIGEST_HOLD")

    wt_content_digest = draft.worktype_content_digest or _strip_sha256_prefix(plan_digest, "WORKTYPE_PLAN_DIGEST_HOLD")
    wt_provenance_digest = draft.worktype_provenance_digest or _strip_sha256_prefix(
        plan_digest, "WORKTYPE_PROVENANCE_DIGEST_HOLD"
    )

    authorities = WorkItemAuthorityPins(
        project=ProjectRevisionPin(
            scope=scope_tuple,
            project_ref=s.project_ref,
            revision=rev_ref,
            revision_digest=rev_digest_hex,
            workowner_ref=workowner_ref,
        ),
        worktype=WorkTypeVersionPin(
            worktype_id=wt_id,
            version=wt_ver,
            content_digest=wt_content_digest,
            provenance_digest=wt_provenance_digest,
            publish_ref=publish_ref,
        ),
        binding=WorkTypeScopeBindingPin(
            scope=scope_tuple,
            worktype_id=wt_id,
            version=wt_ver,
            content_digest=wt_content_digest,
            revision=binding_revision,
            binding_digest=binding_digest_hex,
            publish_ref=publish_ref,
            entitlement_ref=entitlement_ref,
            activation_ref=activation_ref,
        ),
    )
    return ScopeBindingReadbackRecord(
        authorities=authorities,
        current_revision_no=current_rev_no,
        current_revision_ref=rev_ref,
        publication_owner_id=pub_owner_id,
        binding_active=True,
        bound_by=bound_by,
    )


def read_scope_binding_snapshot(
    connect: Callable[[], object],
    draft: WorkItemRequestDraft,
    *,
    publish_ref: str,
    entitlement_ref: str,
    binding_revision: str,
    activation_ref: str | None = None,
) -> ScopeBindingReadbackRecord:
    """Open a fresh REPEATABLE READ READ ONLY connection, read ScopeBinding, rollback and close."""
    db = None
    record: ScopeBindingReadbackRecord | None = None
    try:
        db = connect()
        status = db.info.transaction_status
        if db.autocommit is not False or isinstance(status, bool) or not isinstance(status, int) or status != 0:
            raise ScopeBindingReadbackError("D0_PG_SCOPE_BINDING_FRESH_CONNECTION_HOLD")
        with db.cursor() as cursor:
            cursor.execute(_READ_ONLY_CONFIG)
            cursor.execute("SET LOCAL statement_timeout='5s'")
            cursor.execute("SET LOCAL lock_timeout='2s'")
            before = check_d0_readonly_context(cursor)
            record = read_scope_binding_on_cursor(
                cursor,
                draft,
                publish_ref=publish_ref,
                entitlement_ref=entitlement_ref,
                binding_revision=binding_revision,
                activation_ref=activation_ref,
            )
            if check_d0_readonly_context(cursor) != before:
                raise ScopeBindingReadbackError("D0_PG_SCOPE_BINDING_CONTEXT_CHANGED")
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
                raise ScopeBindingReadbackError("D0_PG_SCOPE_BINDING_CLEANUP_HOLD") from cleanup_err
    assert record is not None
    return record
