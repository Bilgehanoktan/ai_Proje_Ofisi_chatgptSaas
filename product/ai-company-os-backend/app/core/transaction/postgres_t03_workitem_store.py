"""T03 (E02-01..05) & T04 PostgreSQL physical store bindings for t03_a1_candidate.

Implements isolated DEV server-side persistence for:
  - E02-01: Project heads & immutable project revisions with CAS advancement
  - E02-02: Immutable WorkTypeVersion publication & single-active ScopeBinding activation
  - E02-03: WorkItem head persistence (HUMAN_WORKITEM_REQUEST, separate from AgentRun)
  - E02-04: Atomic event, outbox (dispatched=FALSE), fence (idempotency/digest), and audit writes
  - E02-05: Direct-login non-superuser RLS context verification (current_user == session_user)
  - T04: Protected strict-expiry entry point remains fail-closed via require_strict_postgres_commit()
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, NoReturn

from app.core.transaction.postgres_session import require_strict_postgres_commit

_SHA256_PREFIX_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_REV_REF_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class T03StoreError(ValueError):
    """Fail-closed error for T03/T04 physical persistence boundary violations."""


class T03StoreConflictError(T03StoreError):
    """Raised on CAS version/revision mismatch."""


class T03IdempotencyConflictError(T03StoreError):
    """Raised when an idempotency_key is reused with a different request_digest."""


def _req_str(value: Any, code: str) -> str:
    if type(value) is not str or not value.strip():
        raise T03StoreError(code)
    return value


def _req_sha256(value: Any, code: str) -> str:
    if type(value) is not str or not _SHA256_PREFIX_RE.fullmatch(value):
        raise T03StoreError(code)
    return value


def _req_rev_ref(value: Any, code: str) -> str:
    if type(value) is not str or not _REV_REF_RE.fullmatch(value):
        raise T03StoreError(code)
    return value


def _req_int(value: Any, min_val: int, code: str) -> int:
    if type(value) is not int or value < min_val:
        raise T03StoreError(code)
    return value


@dataclass(frozen=True)
class T03Scope:
    tenant_id: str
    company_id: str
    environment_id: str

    def __post_init__(self) -> None:
        _req_str(self.tenant_id, "T03_SCOPE_TENANT_INVALID")
        _req_str(self.company_id, "T03_SCOPE_COMPANY_INVALID")
        _req_str(self.environment_id, "T03_SCOPE_ENV_INVALID")


@dataclass(frozen=True)
class T03WorkItemPersistCommand:
    scope: T03Scope
    project_id: str
    workitem_id: str
    project_revision_no: int
    project_revision_ref: str
    worktype_id: str
    worktype_version: str
    binding_revision: str
    publish_ref: str
    entitlement_ref: str
    issuer_ref: str
    authz_revision: str
    policy_epoch: int
    witness_epoch: int
    plan_ref: str
    plan_revision: str
    workowner_ref: str
    creation_anchor: str
    request_digest: str
    idempotency_key: str
    requester_principal_id: str
    iam_session_id: str
    org_membership_digest: str
    event_id: str
    event_type: str
    payload_digest: str
    fence_digest: str
    tx_id: str
    audit_digest: str

    def __post_init__(self) -> None:
        if type(self.scope) is not T03Scope:
            raise T03StoreError("T03_CMD_SCOPE_INVALID")
        for attr in (
            "project_id", "workitem_id", "worktype_id", "worktype_version",
            "binding_revision", "publish_ref", "entitlement_ref", "issuer_ref",
            "authz_revision", "plan_ref", "workowner_ref", "idempotency_key",
            "requester_principal_id", "iam_session_id", "event_id", "event_type", "tx_id",
        ):
            _req_str(getattr(self, attr), f"T03_CMD_{attr.upper()}_INVALID")
        _req_int(self.project_revision_no, 1, "T03_CMD_PROJECT_REVISION_NO_INVALID")
        _req_rev_ref(self.project_revision_ref, "T03_CMD_PROJECT_REVISION_REF_INVALID")
        _req_int(self.policy_epoch, 0, "T03_CMD_POLICY_EPOCH_INVALID")
        _req_int(self.witness_epoch, 0, "T03_CMD_WITNESS_EPOCH_INVALID")
        for attr in (
            "plan_revision", "creation_anchor", "request_digest",
            "org_membership_digest", "payload_digest", "fence_digest", "audit_digest",
        ):
            _req_sha256(getattr(self, attr), f"T03_CMD_{attr.upper()}_INVALID")


@dataclass(frozen=True)
class T03PersistReceipt:
    workitem_id: str
    event_id: str
    idempotency_key: str
    request_digest: str
    fence_digest: str
    version: int
    idempotent_replay: bool
    decision: str = field(default="HOLD", init=False)
    dispatch_allowed: bool = field(default=False, init=False)
    protected_commit_ratified: bool = field(default=False, init=False)


def verify_t03_rls_context(cursor: Any) -> dict[str, Any]:
    """E02-05: Verify direct-login non-superuser RLS execution context (zero GUC authority)."""
    cursor.execute(
        "SELECT current_user, session_user, r.rolsuper, r.rolbypassrls "
        "FROM pg_catalog.pg_roles r WHERE r.rolname = current_user"
    )
    row = cursor.fetchone()
    if not isinstance(row, tuple) or len(row) != 4:
        raise T03StoreError("T03_RLS_CONTEXT_UNAVAILABLE")
    cur_user, sess_user, is_super, bypass_rls = row
    if cur_user != sess_user or is_super is not False or bypass_rls is not False:
        raise T03StoreError("T03_RLS_NON_SUPERUSER_DIRECT_LOGIN_REQUIRED")
    return {"current_user": cur_user, "session_user": sess_user, "rolsuper": False, "rolbypassrls": False}


def create_project_head_and_revision(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    revision_ref: str,
    content_digest: str,
    owner_principal_id: str,
    workowner_ref: str,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E02-01: Atomically create project_heads (rev 1) and immutable project_revisions (rev 1)."""
    if type(scope) is not T03Scope:
        raise T03StoreError("T03_PROJECT_SCOPE_INVALID")
    _req_str(project_id, "T03_PROJECT_ID_INVALID")
    _req_rev_ref(revision_ref, "T03_PROJECT_REV_REF_INVALID")
    _req_sha256(content_digest, "T03_PROJECT_DIGEST_INVALID")
    _req_str(owner_principal_id, "T03_PROJECT_OWNER_INVALID")
    _req_str(workowner_ref, "T03_PROJECT_WORKOWNER_INVALID")
    if status not in ("ACTIVE", "ARCHIVED", "HOLD"):
        raise T03StoreError("T03_PROJECT_STATUS_INVALID")

    cursor.execute(
        "INSERT INTO t03_a1_candidate.project_heads "
        "(tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, workowner_ref, status, version) "
        "VALUES (%s, %s, %s, %s, 1, %s, %s, %s, 1)",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, owner_principal_id, workowner_ref, status),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.project_revisions "
        "(tenant_id, company_id, environment_id, project_id, revision_no, revision_ref, parent_revision_no, content_digest, author_principal_id) "
        "VALUES (%s, %s, %s, %s, 1, %s, NULL, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, revision_ref, content_digest, owner_principal_id),
    )
    return {"project_id": project_id, "current_revision": 1, "revision_ref": revision_ref, "version": 1}


def advance_project_revision(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    expected_revision_no: int,
    new_revision_ref: str,
    content_digest: str,
    author_principal_id: str,
) -> dict[str, Any]:
    """E02-01 + E02-04: CAS-protected immutable project revision advancement."""
    if type(scope) is not T03Scope:
        raise T03StoreError("T03_PROJECT_SCOPE_INVALID")
    _req_str(project_id, "T03_PROJECT_ID_INVALID")
    _req_int(expected_revision_no, 1, "T03_PROJECT_EXPECTED_REV_INVALID")
    _req_rev_ref(new_revision_ref, "T03_PROJECT_REV_REF_INVALID")
    _req_sha256(content_digest, "T03_PROJECT_DIGEST_INVALID")
    _req_str(author_principal_id, "T03_PROJECT_AUTHOR_INVALID")

    next_rev = expected_revision_no + 1
    cursor.execute(
        "INSERT INTO t03_a1_candidate.project_revisions "
        "(tenant_id, company_id, environment_id, project_id, revision_no, revision_ref, parent_revision_no, content_digest, author_principal_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id, project_id,
            next_rev, new_revision_ref, expected_revision_no, content_digest, author_principal_id,
        ),
    )
    cursor.execute(
        "UPDATE t03_a1_candidate.project_heads "
        "SET current_revision = %s, version = version + 1, updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "AND project_id = %s AND current_revision = %s "
        "RETURNING current_revision, version",
        (next_rev, scope.tenant_id, scope.company_id, scope.environment_id, project_id, expected_revision_no),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreConflictError("T03_PROJECT_REVISION_CAS_CONFLICT")
    return {"project_id": project_id, "current_revision": row[0], "revision_ref": new_revision_ref, "version": row[1]}


def publish_worktype_version(
    cursor: Any,
    *,
    worktype_id: str,
    worktype_version: str,
    plan_digest: str,
    content_digest: str,
    provenance_digest: str,
    publish_ref: str,
    publication_owner_id: str,
) -> dict[str, Any]:
    """E02-02: Publish an immutable WorkTypeVersion."""
    _req_str(worktype_id, "T03_WORKTYPE_ID_INVALID")
    _req_str(worktype_version, "T03_WORKTYPE_VERSION_INVALID")
    _req_sha256(plan_digest, "T03_WORKTYPE_PLAN_DIGEST_INVALID")
    _req_sha256(content_digest, "T03_WORKTYPE_CONTENT_DIGEST_INVALID")
    _req_sha256(provenance_digest, "T03_WORKTYPE_PROVENANCE_DIGEST_INVALID")
    _req_str(publish_ref, "T03_WORKTYPE_PUBLISH_REF_INVALID")
    _req_str(publication_owner_id, "T03_WORKTYPE_OWNER_INVALID")

    cursor.execute(
        "INSERT INTO t03_a1_candidate.worktype_versions "
        "(worktype_id, worktype_version, plan_digest, content_digest, provenance_digest, publish_ref, publication_owner_id, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, 'PUBLISHED')",
        (worktype_id, worktype_version, plan_digest, content_digest, provenance_digest, publish_ref, publication_owner_id),
    )
    return {
        "worktype_id": worktype_id,
        "worktype_version": worktype_version,
        "content_digest": content_digest,
        "publish_ref": publish_ref,
        "status": "PUBLISHED",
    }


def activate_worktype_scope_binding(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    worktype_id: str,
    worktype_version: str,
    content_digest: str,
    binding_revision: str,
    binding_digest: str,
    publish_ref: str,
    entitlement_ref: str,
    bound_by: str,
    activation_ref: str | None = None,
) -> dict[str, Any]:
    """E02-02: Supersede any previous active ScopeBinding (TRUE->FALSE) and activate new immutable binding."""
    if type(scope) is not T03Scope:
        raise T03StoreError("T03_BINDING_SCOPE_INVALID")
    for val, code in (
        (project_id, "T03_BINDING_PROJECT_INVALID"),
        (worktype_id, "T03_BINDING_WORKTYPE_INVALID"),
        (worktype_version, "T03_BINDING_VERSION_INVALID"),
        (binding_revision, "T03_BINDING_REVISION_INVALID"),
        (publish_ref, "T03_BINDING_PUBLISH_REF_INVALID"),
        (entitlement_ref, "T03_BINDING_ENTITLEMENT_INVALID"),
        (bound_by, "T03_BINDING_BOUND_BY_INVALID"),
    ):
        _req_str(val, code)
    _req_sha256(content_digest, "T03_BINDING_CONTENT_DIGEST_INVALID")
    _req_sha256(binding_digest, "T03_BINDING_DIGEST_INVALID")
    if activation_ref is not None:
        _req_str(activation_ref, "T03_BINDING_ACTIVATION_REF_INVALID")

    # Supersede existing active revision while preserving immutable history.
    cursor.execute(
        "UPDATE t03_a1_candidate.worktype_scope_bindings SET active = FALSE "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "AND project_id = %s AND worktype_id = %s AND worktype_version = %s AND active IS TRUE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, worktype_id, worktype_version),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.worktype_scope_bindings "
        "(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, "
        " content_digest, binding_revision, binding_digest, publish_ref, entitlement_ref, activation_ref, active, bound_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id, project_id,
            worktype_id, worktype_version, content_digest, binding_revision,
            binding_digest, publish_ref, entitlement_ref, activation_ref, bound_by,
        ),
    )
    return {
        "project_id": project_id,
        "worktype_id": worktype_id,
        "worktype_version": worktype_version,
        "binding_revision": binding_revision,
        "active": True,
    }


def persist_workitem_atomic(cursor: Any, cmd: T03WorkItemPersistCommand) -> T03PersistReceipt:
    """E02-03 + E02-04 + E02-05 + T04: Atomically persist WorkItem HEAD/EVENT/OUTBOX/FENCE/AUDIT.

    Enforces:
      - Mandatory direct-login non-superuser RLS context check at entry.
      - Idempotent replay returning persisted event_id and version (rejecting tampered request/payload digest).
      - FOR SHARE row locks on project_heads and worktype_scope_bindings against concurrent mutation.
      - D0 isolated DEV persistence only; protected callers must use protected_persist_workitem (HOLD).
    """
    if type(cmd) is not T03WorkItemPersistCommand:
        raise T03StoreError("T03_WORKITEM_CMD_INVALID")
    # 0. Mandatory E02-05 RLS direct-login non-superuser context check at persistence entry
    verify_t03_rls_context(cursor)
    s = cmd.scope

    # 1. T04 Fencing & Idempotency check before any write
    cursor.execute(
        "SELECT request_digest, fence_digest, workitem_id "
        "FROM t03_a1_candidate.workitem_fences "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND idempotency_key = %s",
        (s.tenant_id, s.company_id, s.environment_id, cmd.idempotency_key),
    )
    existing_fence = cursor.fetchone()
    if existing_fence is not None:
        ex_req_digest, ex_fence_digest, ex_wid = existing_fence
        if ex_req_digest != cmd.request_digest or ex_fence_digest != cmd.fence_digest:
            raise T03IdempotencyConflictError("T03_IDEMPOTENCY_DIGEST_CONFLICT")
        cursor.execute(
            "SELECT version FROM t03_a1_candidate.workitem_heads "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "AND project_id = %s AND workitem_id = %s",
            (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, ex_wid),
        )
        head_row = cursor.fetchone()
        if head_row is None or type(head_row[0]) is not int or head_row[0] < 1:
            raise T03StoreError("T03_IDEMPOTENCY_HEAD_MISSING")
        cursor.execute(
            "SELECT event_id, payload_digest FROM t03_a1_candidate.workitem_events "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "AND project_id = %s AND workitem_id = %s AND seq_no = 1",
            (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, ex_wid),
        )
        evt_row = cursor.fetchone()
        if evt_row is None:
            raise T03StoreError("T03_IDEMPOTENCY_EVENT_MISSING")
        persisted_event_id, persisted_payload_digest = evt_row
        if persisted_payload_digest != cmd.payload_digest:
            raise T03IdempotencyConflictError("T03_IDEMPOTENCY_EVENT_DIGEST_CONFLICT")
        return T03PersistReceipt(
            workitem_id=ex_wid,
            event_id=persisted_event_id,
            idempotency_key=cmd.idempotency_key,
            request_digest=ex_req_digest,
            fence_digest=ex_fence_digest,
            version=head_row[0],
            idempotent_replay=True,
        )

    # 2. Lock & verify active project head current_revision (FOR SHARE against concurrent revision advance)
    cursor.execute(
        "SELECT current_revision, status FROM t03_a1_candidate.project_heads "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
        "FOR SHARE",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id),
    )
    proj_row = cursor.fetchone()
    if proj_row is None or proj_row[0] != cmd.project_revision_no or proj_row[1] != "ACTIVE":
        raise T03StoreConflictError("T03_PROJECT_HEAD_REVISION_OR_STATUS_HOLD")

    # 3. Lock & verify active ScopeBinding (FOR SHARE against concurrent supersession)
    cursor.execute(
        "SELECT binding_revision, publish_ref, entitlement_ref FROM t03_a1_candidate.worktype_scope_bindings "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "AND project_id = %s AND worktype_id = %s AND worktype_version = %s AND active IS TRUE "
        "FOR SHARE",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.worktype_id, cmd.worktype_version),
    )
    bind_row = cursor.fetchone()
    if bind_row != (cmd.binding_revision, cmd.publish_ref, cmd.entitlement_ref):
        raise T03StoreConflictError("T03_ACTIVE_SCOPE_BINDING_MISMATCH_HOLD")

    # 4. Atomic 5-table write (HEAD, EVENT, OUTBOX, FENCE, AUDIT)
    cursor.execute(
        "INSERT INTO t03_a1_candidate.workitem_heads "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, "
        " project_revision_no, project_revision_ref, worktype_id, worktype_version, "
        " binding_revision, publish_ref, entitlement_ref, issuer_ref, authz_revision, "
        " policy_epoch, witness_epoch, plan_ref, plan_revision, workowner_ref, "
        " request_kind, mutation_kind, creation_anchor, request_digest, idempotency_key, "
        " requester_principal_id, iam_session_id, org_membership_digest, state, version) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
        "        'HUMAN_WORKITEM_REQUEST','T1_PROTECTED_MUTATION',%s,%s,%s,%s,%s,%s,'HOLD',1)",
        (
            s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.workitem_id,
            cmd.project_revision_no, cmd.project_revision_ref, cmd.worktype_id, cmd.worktype_version,
            cmd.binding_revision, cmd.publish_ref, cmd.entitlement_ref, cmd.issuer_ref, cmd.authz_revision,
            cmd.policy_epoch, cmd.witness_epoch, cmd.plan_ref, cmd.plan_revision, cmd.workowner_ref,
            cmd.creation_anchor, cmd.request_digest, cmd.idempotency_key,
            cmd.requester_principal_id, cmd.iam_session_id, cmd.org_membership_digest,
        ),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.workitem_events "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, seq_no, event_id, event_type, payload_digest) "
        "VALUES (%s,%s,%s,%s,%s,1,%s,%s,%s)",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.workitem_id,
         cmd.event_id, cmd.event_type, cmd.payload_digest),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.workitem_outbox "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest, dispatched) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE)",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.workitem_id,
         cmd.event_id, cmd.payload_digest),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.workitem_fences "
        "(tenant_id, company_id, environment_id, project_id, idempotency_key, mutation_kind, request_digest, fence_digest, workitem_id) "
        "VALUES (%s,%s,%s,%s,%s,'T1_PROTECTED_MUTATION',%s,%s,%s)",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.idempotency_key,
         cmd.request_digest, cmd.fence_digest, cmd.workitem_id),
    )
    cursor.execute(
        "INSERT INTO t03_a1_candidate.workitem_audit "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, tx_id, principal_id, iam_session_id, action, audit_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'WORKITEM_CREATED_HOLD',%s)",
        (s.tenant_id, s.company_id, s.environment_id, cmd.project_id, cmd.workitem_id,
         cmd.tx_id, cmd.requester_principal_id, cmd.iam_session_id, cmd.audit_digest),
    )
    return T03PersistReceipt(
        workitem_id=cmd.workitem_id,
        event_id=cmd.event_id,
        idempotency_key=cmd.idempotency_key,
        request_digest=cmd.request_digest,
        fence_digest=cmd.fence_digest,
        version=1,
        idempotent_replay=False,
    )


def build_t03_pipeline_persist_hook(
    connect: Any,
    *,
    command_builder: Any,
) -> Any:
    """Controlled D0 integration adapter between workitem_pipeline.pg_persist_hook and persist_workitem_atomic.

    Uses canonical postgres_transaction(connect, mapping=None) so any partial write error rolls back atomically.
    Never grants protected production COMMIT authority (remains HOLD).
    """
    from app.core.transaction.postgres_session import postgres_transaction

    if not callable(connect) or not callable(command_builder):
        raise T03StoreError("T03_PIPELINE_HOOK_ARGS_INVALID")

    def _hook(payload: dict[str, Any]) -> dict[str, Any]:
        cmd = command_builder(payload)
        with postgres_transaction(connect, mapping=None) as sess:
            receipt = persist_workitem_atomic(sess.cursor, cmd)
        return {
            "workitem_id": receipt.workitem_id,
            "tenant_id": cmd.scope.tenant_id,
            "company_id": cmd.scope.company_id,
            "environment_id": cmd.scope.environment_id,
            "project_ref": cmd.project_id,
            "event_id": receipt.event_id,
            "version": receipt.version,
            "idempotent_replay": receipt.idempotent_replay,
            "decision": receipt.decision,
            "dispatch_allowed": receipt.dispatch_allowed,
        }

    return _hook


def protected_persist_workitem(connect: Any, cmd: T03WorkItemPersistCommand) -> NoReturn:
    """T04 protected strict-expiry gate: always fail-closed before any DB connection or write."""
    require_strict_postgres_commit()
    raise PermissionError("T1_STRICT_COMMIT_TRANSPORT_UNIMPLEMENTED_HOLD")
