"""T02 (E01-01..06, E01-12, E10-03, E10-06) PostgreSQL physical IAM & ORG store.

Implements isolated DEV server-side persistence and atomic write-fencing for:
  - E01-01: Server-owned issuer / root / custody registry
  - E01-02: Strict HUMAN vs AGENT principal_kind separation (agent_instance_id IS NULL for HUMAN)
  - E01-03: Persistent session expiry & CAS revocation history
  - E01-04 / E01-12: Atomic revocation/write fence (FOR SHARE lock on session + issuer + org rows)
  - E01-05 / E01-06 / E10-03: Current ORG department/team/role & project membership permissions
  - E10-06: Direct-login non-superuser ENABLE+FORCE RLS + uniform existence-leak denial
  - T02->T03/T04: Single-transaction authorize_and_persist_workitem_atomic + fail-closed protected entry
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from hmac import compare_digest
import json
import re
from typing import Any, NoReturn

from app.core.iam_session import credential_digest
from app.core.transaction.postgres_session import require_strict_postgres_commit
from app.core.transaction.postgres_t03_workitem_store import (
    T03PersistReceipt,
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
    persist_workitem_atomic,
    verify_t03_rls_context,
)

_SHA256_PREFIX_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_VALID_ACTIONS = frozenset({"CREATE", "READ"})


T02_IAM_ORG_CANDIDATE_DDL = """
CREATE SCHEMA IF NOT EXISTS t02_iam_org_candidate;

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.issuer_roots (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    issuer_ref TEXT NOT NULL,
    root_digest TEXT NOT NULL,
    custody_ref TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED', 'HOLD')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, issuer_ref)
);

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.iam_sessions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    credential_sha256 TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    principal_kind TEXT NOT NULL CHECK (principal_kind IN ('HUMAN', 'AGENT')),
    agent_instance_id TEXT NULL,
    issuer_ref TEXT NOT NULL,
    issued_at_epoch BIGINT NOT NULL CHECK (issued_at_epoch >= 0),
    expires_at_epoch BIGINT NOT NULL CHECK (expires_at_epoch > issued_at_epoch),
    authz_revision BIGINT NOT NULL DEFAULT 1 CHECK (authz_revision >= 1),
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, session_id),
    UNIQUE (tenant_id, company_id, environment_id, credential_sha256),
    CHECK (
        (principal_kind = 'HUMAN' AND agent_instance_id IS NULL)
        OR (principal_kind = 'AGENT' AND agent_instance_id IS NOT NULL)
    ),
    FOREIGN KEY (tenant_id, company_id, environment_id, issuer_ref)
        REFERENCES t02_iam_org_candidate.issuer_roots (tenant_id, company_id, environment_id, issuer_ref)
);

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.iam_revocations (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    revocation_seq BIGINT NOT NULL CHECK (revocation_seq >= 2),
    session_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    revoked_at_epoch BIGINT NOT NULL CHECK (revoked_at_epoch >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, session_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, session_id)
        REFERENCES t02_iam_org_candidate.iam_sessions (tenant_id, company_id, environment_id, session_id)
);

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.org_units (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    department_name TEXT NOT NULL,
    team_name TEXT NOT NULL,
    unit_revision BIGINT NOT NULL DEFAULT 1 CHECK (unit_revision >= 1),
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'ARCHIVED', 'HOLD')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, unit_id)
);

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.org_memberships (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    role_name TEXT NOT NULL,
    can_create_workitem BOOLEAN NOT NULL DEFAULT FALSE,
    can_read_workitem BOOLEAN NOT NULL DEFAULT FALSE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    membership_revision BIGINT NOT NULL DEFAULT 1 CHECK (membership_revision >= 1),
    membership_digest TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, principal_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, unit_id)
        REFERENCES t02_iam_org_candidate.org_units (tenant_id, company_id, environment_id, unit_id)
);
"""


class T02StoreError(ValueError):
    """Fail-closed validation error for T02 IAM/ORG persistence."""


class T02AuthzDeniedError(PermissionError):
    """Uniform fail-closed denial preventing cross-tenant/project existence leaks (E10-06)."""

    def __init__(self, code: str = "T02_AUTHZ_DENIED") -> None:
        super().__init__(code)
        self.code = code


def _req_token(value: Any, code: str) -> str:
    if type(value) is not str or not _SAFE_TOKEN_RE.fullmatch(value):
        raise T02StoreError(code)
    return value


def _req_sha256(value: Any, code: str) -> str:
    if type(value) is not str or not _SHA256_PREFIX_RE.fullmatch(value):
        raise T02StoreError(code)
    return value


def _req_epoch(value: Any, code: str) -> int:
    if type(value) is not int or value < 0 or value >= 2**63:
        raise T02StoreError(code)
    return value


def compute_org_membership_digest(
    *,
    scope: T03Scope,
    project_id: str,
    principal_id: str,
    unit_id: str,
    department_name: str,
    team_name: str,
    role_name: str,
    can_create_workitem: bool,
    can_read_workitem: bool,
    membership_revision: int,
) -> str:
    """Deterministic SHA-256 digest binding current ORG department/team/role/permissions."""
    payload = [
        "aicos-t02-org-membership-v1",
        scope.tenant_id,
        scope.company_id,
        scope.environment_id,
        project_id,
        principal_id,
        unit_id,
        department_name,
        team_name,
        role_name,
        bool(can_create_workitem),
        bool(can_read_workitem),
        int(membership_revision),
    ]
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class T02AuthorizedContext:
    scope: T03Scope
    principal_id: str
    principal_kind: str
    session_id: str
    issuer_ref: str
    root_digest: str
    custody_ref: str
    authz_revision: str
    project_id: str
    unit_id: str
    department_name: str
    team_name: str
    role_name: str
    membership_revision: int
    org_membership_digest: str
    action: str
    rls_user: str
    decision: str = field(default="HOLD", init=False)
    grant_allowed: bool = field(default=False, init=False)
    dispatch_allowed: bool = field(default=False, init=False)
    protected_commit_ratified: bool = field(default=False, init=False)


def register_issuer_root(
    cursor: Any,
    *,
    scope: T03Scope,
    issuer_ref: str,
    root_digest: str,
    custody_ref: str,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E01-01: Register server-owned issuer/root/custody anchor under RLS."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_ISSUER_SCOPE_INVALID")
    _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
    _req_sha256(root_digest, "T02_ROOT_DIGEST_INVALID")
    _req_token(custody_ref, "T02_CUSTODY_REF_INVALID")
    if status not in ("ACTIVE", "REVOKED", "HOLD"):
        raise T02StoreError("T02_ISSUER_STATUS_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.issuer_roots "
        "(tenant_id, company_id, environment_id, issuer_ref, root_digest, custody_ref, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref, root_digest, custody_ref, status),
    )
    return {
        "issuer_ref": issuer_ref,
        "root_digest": root_digest,
        "custody_ref": custody_ref,
        "status": status,
    }


def issue_server_session(
    cursor: Any,
    *,
    scope: T03Scope,
    session_id: str,
    credential: str,
    principal_id: str,
    principal_kind: str,
    agent_instance_id: str | None,
    issuer_ref: str,
    issued_at_epoch: int,
    expires_at_epoch: int,
) -> dict[str, Any]:
    """E01-02/E01-03: Persist server-issued HUMAN or AGENT session (hash-only credential)."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_SESSION_SCOPE_INVALID")
    _req_token(session_id, "T02_SESSION_ID_INVALID")
    _req_token(principal_id, "T02_PRINCIPAL_ID_INVALID")
    _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
    if principal_kind not in ("HUMAN", "AGENT"):
        raise T02StoreError("T02_PRINCIPAL_KIND_INVALID")
    if principal_kind == "HUMAN" and agent_instance_id is not None:
        raise T02StoreError("T02_HUMAN_AGENT_INSTANCE_FORBIDDEN")
    if principal_kind == "AGENT":
        _req_token(agent_instance_id, "T02_AGENT_INSTANCE_REQUIRED")
    _req_epoch(issued_at_epoch, "T02_ISSUED_EPOCH_INVALID")
    _req_epoch(expires_at_epoch, "T02_EXPIRES_EPOCH_INVALID")
    if expires_at_epoch <= issued_at_epoch:
        raise T02StoreError("T02_SESSION_TTL_INVALID")

    cred_sha = credential_digest(credential)
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.iam_sessions "
        "(tenant_id, company_id, environment_id, session_id, credential_sha256, "
        "principal_id, principal_kind, agent_instance_id, issuer_ref, "
        "issued_at_epoch, expires_at_epoch, authz_revision, revoked) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, FALSE)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            session_id, cred_sha, principal_id, principal_kind, agent_instance_id,
            issuer_ref, issued_at_epoch, expires_at_epoch,
        ),
    )
    return {
        "session_id": session_id,
        "principal_id": principal_id,
        "principal_kind": principal_kind,
        "issuer_ref": issuer_ref,
        "authz_revision": 1,
        "revoked": False,
    }


def revoke_session_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    session_id: str,
    expected_authz_revision: int,
    reason: str,
    revoked_at_epoch: int,
) -> dict[str, Any]:
    """E01-03/E01-04/E01-12: CAS-protected atomic session revocation with FOR UPDATE lock."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_REVOKE_SCOPE_INVALID")
    _req_token(session_id, "T02_SESSION_ID_INVALID")
    if type(expected_authz_revision) is not int or expected_authz_revision < 1:
        raise T02StoreError("T02_EXPECTED_AUTHZ_REVISION_INVALID")
    if type(reason) is not str or not reason.strip():
        raise T02StoreError("T02_REVOKE_REASON_INVALID")
    _req_epoch(revoked_at_epoch, "T02_REVOKED_EPOCH_INVALID")

    verify_t03_rls_context(cursor)
    cursor.execute(
        "UPDATE t02_iam_org_candidate.iam_sessions "
        "SET revoked = TRUE, authz_revision = authz_revision + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "AND session_id = %s AND authz_revision = %s AND revoked = FALSE "
        "RETURNING authz_revision",
        (scope.tenant_id, scope.company_id, scope.environment_id, session_id, expected_authz_revision),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreConflictError("T02_SESSION_REVOKE_CAS_CONFLICT")
    new_rev = int(row[0])
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.iam_revocations "
        "(tenant_id, company_id, environment_id, revocation_seq, session_id, reason, revoked_at_epoch) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, new_rev, session_id, reason.strip(), revoked_at_epoch),
    )
    return {"session_id": session_id, "revoked": True, "authz_revision": new_rev}


def upsert_org_unit(
    cursor: Any,
    *,
    scope: T03Scope,
    unit_id: str,
    department_name: str,
    team_name: str,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E10-03: Register or advance ORG department/team unit."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_ORG_SCOPE_INVALID")
    _req_token(unit_id, "T02_UNIT_ID_INVALID")
    _req_token(department_name, "T02_DEPARTMENT_INVALID")
    _req_token(team_name, "T02_TEAM_INVALID")
    if status not in ("ACTIVE", "ARCHIVED", "HOLD"):
        raise T02StoreError("T02_UNIT_STATUS_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.org_units "
        "(tenant_id, company_id, environment_id, unit_id, department_name, team_name, unit_revision, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 1, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, unit_id) DO UPDATE "
        "SET department_name = EXCLUDED.department_name, team_name = EXCLUDED.team_name, "
        "status = EXCLUDED.status, unit_revision = t02_iam_org_candidate.org_units.unit_revision + 1, "
        "updated_at = now() "
        "RETURNING unit_revision",
        (scope.tenant_id, scope.company_id, scope.environment_id, unit_id, department_name, team_name, status),
    )
    row = cursor.fetchone()
    return {
        "unit_id": unit_id,
        "department_name": department_name,
        "team_name": team_name,
        "unit_revision": int(row[0]),
        "status": status,
    }


def grant_project_membership(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    principal_id: str,
    unit_id: str,
    role_name: str,
    can_create_workitem: bool,
    can_read_workitem: bool,
    active: bool = True,
) -> dict[str, Any]:
    """E01-05/E01-06/E10-03: Bind current project membership, role, and create/read permissions."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_MEMBERSHIP_SCOPE_INVALID")
    _req_token(project_id, "T02_PROJECT_ID_INVALID")
    _req_token(principal_id, "T02_PRINCIPAL_ID_INVALID")
    _req_token(unit_id, "T02_UNIT_ID_INVALID")
    _req_token(role_name, "T02_ROLE_NAME_INVALID")
    if type(can_create_workitem) is not bool or type(can_read_workitem) is not bool or type(active) is not bool:
        raise T02StoreError("T02_PERMISSION_BOOL_REQUIRED")

    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT department_name, team_name, status FROM t02_iam_org_candidate.org_units "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND unit_id = %s FOR SHARE",
        (scope.tenant_id, scope.company_id, scope.environment_id, unit_id),
    )
    unit_row = cursor.fetchone()
    if unit_row is None or unit_row[2] != "ACTIVE":
        raise T02StoreError("T02_ORG_UNIT_NOT_ACTIVE")
    department_name, team_name = unit_row[0], unit_row[1]

    cursor.execute(
        "SELECT membership_revision FROM t02_iam_org_candidate.org_memberships "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "AND project_id = %s AND principal_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, principal_id),
    )
    existing = cursor.fetchone()
    next_rev = 1 if existing is None else int(existing[0]) + 1
    digest = compute_org_membership_digest(
        scope=scope,
        project_id=project_id,
        principal_id=principal_id,
        unit_id=unit_id,
        department_name=department_name,
        team_name=team_name,
        role_name=role_name,
        can_create_workitem=can_create_workitem,
        can_read_workitem=can_read_workitem,
        membership_revision=next_rev,
    )
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.org_memberships "
        "(tenant_id, company_id, environment_id, project_id, principal_id, unit_id, "
        "role_name, can_create_workitem, can_read_workitem, active, membership_revision, membership_digest) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, project_id, principal_id) DO UPDATE "
        "SET unit_id = EXCLUDED.unit_id, role_name = EXCLUDED.role_name, "
        "can_create_workitem = EXCLUDED.can_create_workitem, can_read_workitem = EXCLUDED.can_read_workitem, "
        "active = EXCLUDED.active, membership_revision = EXCLUDED.membership_revision, "
        "membership_digest = EXCLUDED.membership_digest, updated_at = now() "
        "WHERE t02_iam_org_candidate.org_memberships.membership_revision = EXCLUDED.membership_revision - 1 "
        "RETURNING membership_revision",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, principal_id, unit_id, role_name,
            can_create_workitem, can_read_workitem, active, next_rev, digest,
        ),
    )
    written = cursor.fetchone()
    if written is None:
        raise T03StoreConflictError("T02_MEMBERSHIP_REVISION_CAS_CONFLICT")
    if type(written[0]) is not int or written[0] != next_rev:
        raise T02StoreError("T02_MEMBERSHIP_REVISION_READBACK_INVALID")
    return {
        "project_id": project_id,
        "principal_id": principal_id,
        "unit_id": unit_id,
        "department_name": department_name,
        "team_name": team_name,
        "role_name": role_name,
        "can_create_workitem": can_create_workitem,
        "can_read_workitem": can_read_workitem,
        "active": active,
        "membership_revision": next_rev,
        "org_membership_digest": digest,
    }


def authorize_human_action_for_write(
    cursor: Any,
    *,
    scope: T03Scope,
    credential: str,
    project_id: str,
    action: str,
    now_epoch: int,
    expected_issuer_ref: str,
) -> T02AuthorizedContext:
    """E01-01..06, E01-12, E10-03, E10-06: Atomic FOR SHARE authorization fence.

    Always raises uniform T02AuthzDeniedError("T02_AUTHZ_DENIED") on any failure
    so cross-tenant, cross-project, missing-project, expired, or revoked probes
    cannot distinguish resource existence.
    """
    if type(scope) is not T03Scope or type(action) is not str or action not in _VALID_ACTIONS:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if type(project_id) is not str or not _SAFE_TOKEN_RE.fullmatch(project_id):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if type(expected_issuer_ref) is not str or not _SAFE_TOKEN_RE.fullmatch(expected_issuer_ref):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if type(now_epoch) is not int or now_epoch < 0 or now_epoch >= 2**63:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    try:
        rls_ctx = verify_t03_rls_context(cursor)
        cred_sha = credential_digest(credential)
    except Exception:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED") from None

    # Lock issuer_roots, iam_sessions, org_memberships, and org_units with FOR SHARE
    # so concurrent revocation or membership deactivation cannot race past commit.
    cursor.execute(
        "SELECT s.session_id, s.credential_sha256, s.principal_id, s.principal_kind, "
        "s.agent_instance_id, s.issuer_ref, s.issued_at_epoch, s.expires_at_epoch, "
        "s.authz_revision, s.revoked, i.root_digest, i.custody_ref, i.status "
        "FROM t02_iam_org_candidate.iam_sessions s "
        "JOIN t02_iam_org_candidate.issuer_roots i "
        "  ON i.tenant_id = s.tenant_id AND i.company_id = s.company_id "
        " AND i.environment_id = s.environment_id AND i.issuer_ref = s.issuer_ref "
        "WHERE s.tenant_id = %s AND s.company_id = %s AND s.environment_id = %s "
        "  AND s.credential_sha256 = %s "
        "FOR SHARE OF s, i",
        (scope.tenant_id, scope.company_id, scope.environment_id, cred_sha),
    )
    sess_row = cursor.fetchone()
    if sess_row is None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    (
        session_id,
        stored_sha,
        principal_id,
        principal_kind,
        agent_instance_id,
        issuer_ref,
        issued_at_epoch,
        expires_at_epoch,
        authz_revision,
        revoked,
        root_digest,
        custody_ref,
        issuer_status,
    ) = sess_row

    if (
        not isinstance(stored_sha, str)
        or not compare_digest(cred_sha, stored_sha)
        or principal_kind != "HUMAN"
        or agent_instance_id is not None
        or revoked is not False
        or issuer_status != "ACTIVE"
        or issuer_ref != expected_issuer_ref
        or not (int(issued_at_epoch) <= now_epoch < int(expires_at_epoch))
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    # Confirm no revocation ledger record exists for this session.
    cursor.execute(
        "SELECT 1 FROM t02_iam_org_candidate.iam_revocations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND session_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, session_id),
    )
    if cursor.fetchone() is not None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    cursor.execute(
        "SELECT m.unit_id, u.department_name, u.team_name, u.status, "
        "m.role_name, m.can_create_workitem, m.can_read_workitem, "
        "m.active, m.membership_revision, m.membership_digest "
        "FROM t02_iam_org_candidate.org_memberships m "
        "JOIN t02_iam_org_candidate.org_units u "
        "  ON u.tenant_id = m.tenant_id AND u.company_id = m.company_id "
        " AND u.environment_id = m.environment_id AND u.unit_id = m.unit_id "
        "WHERE m.tenant_id = %s AND m.company_id = %s AND m.environment_id = %s "
        "  AND m.project_id = %s AND m.principal_id = %s "
        "FOR SHARE OF m, u",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, principal_id),
    )
    mem_row = cursor.fetchone()
    if mem_row is None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    (
        unit_id,
        department_name,
        team_name,
        unit_status,
        role_name,
        can_create_workitem,
        can_read_workitem,
        active,
        membership_revision,
        membership_digest,
    ) = mem_row

    if unit_status != "ACTIVE" or active is not True:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if action == "CREATE" and can_create_workitem is not True:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if action == "READ" and can_read_workitem is not True:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    expected_digest = compute_org_membership_digest(
        scope=scope,
        project_id=project_id,
        principal_id=principal_id,
        unit_id=unit_id,
        department_name=department_name,
        team_name=team_name,
        role_name=role_name,
        can_create_workitem=can_create_workitem,
        can_read_workitem=can_read_workitem,
        membership_revision=int(membership_revision),
    )
    if not isinstance(membership_digest, str) or not compare_digest(expected_digest, membership_digest):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    return T02AuthorizedContext(
        scope=scope,
        principal_id=principal_id,
        principal_kind=principal_kind,
        session_id=session_id,
        issuer_ref=issuer_ref,
        root_digest=root_digest,
        custody_ref=custody_ref,
        authz_revision=f"authz-v{int(authz_revision)}",
        project_id=project_id,
        unit_id=unit_id,
        department_name=department_name,
        team_name=team_name,
        role_name=role_name,
        membership_revision=int(membership_revision),
        org_membership_digest=membership_digest,
        action=action,
        rls_user=rls_ctx["current_user"],
    )


def authorize_and_persist_workitem_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    credential: str,
    now_epoch: int,
    expected_issuer_ref: str,
    command: T03WorkItemPersistCommand,
) -> tuple[T02AuthorizedContext, T03PersistReceipt]:
    """Single-transaction T02 atomic authz/revocation fence + T03 5-table WorkItem persist."""
    if type(command) is not T03WorkItemPersistCommand or command.scope != scope:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    auth_ctx = authorize_human_action_for_write(
        cursor,
        scope=scope,
        credential=credential,
        project_id=command.project_id,
        action="CREATE",
        now_epoch=now_epoch,
        expected_issuer_ref=expected_issuer_ref,
    )
    if (
        command.requester_principal_id != auth_ctx.principal_id
        or command.iam_session_id != auth_ctx.session_id
        or command.issuer_ref != auth_ctx.issuer_ref
        or command.authz_revision != auth_ctx.authz_revision
        or command.org_membership_digest != auth_ctx.org_membership_digest
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    receipt = persist_workitem_atomic(cursor, command)
    return auth_ctx, receipt


def protected_authorize_and_persist_workitem(*_args: Any, **_kwargs: Any) -> NoReturn:
    """T02+T04 protected production COMMIT entry point remains fail-closed HOLD."""
    require_strict_postgres_commit()
    raise T03StoreError("T02_T04_PROTECTED_COMMIT_HOLD")
