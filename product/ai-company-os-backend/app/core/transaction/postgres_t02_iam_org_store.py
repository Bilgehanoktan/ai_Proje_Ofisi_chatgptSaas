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
from app.core.transaction.postgres_product_rls import (
    PRODUCT_RLS_CATALOG,
    build_product_rls_ddl,
)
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
_HEX64_RE = re.compile(r"^[a-f0-9]{64}$")
_HEX128_RE = re.compile(r"^[a-f0-9]{128}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_VALID_ACTIONS = frozenset({"CREATE", "READ"})
_VALID_AGENT_ACTIONS = frozenset({"EXECUTE", "READ"})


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
    parent_unit_id TEXT NULL,
    department_name TEXT NOT NULL,
    team_name TEXT NOT NULL,
    unit_revision BIGINT NOT NULL DEFAULT 1 CHECK (unit_revision >= 1),
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'ARCHIVED', 'HOLD')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, unit_id),
    CHECK (parent_unit_id IS NULL OR parent_unit_id <> unit_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, parent_unit_id)
        REFERENCES t02_iam_org_candidate.org_units (tenant_id, company_id, environment_id, unit_id)
);

CREATE TABLE IF NOT EXISTS t02_iam_org_candidate.issuer_custody_keys (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    issuer_ref TEXT NOT NULL,
    key_id TEXT NOT NULL,
    public_key_hex TEXT NOT NULL,
    key_sha256 TEXT NOT NULL,
    custody_ref TEXT NOT NULL,
    key_epoch BIGINT NOT NULL DEFAULT 1 CHECK (key_epoch >= 1),
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'ROTATED', 'REVOKED', 'HOLD')),
    external_custody_ratified BOOLEAN NOT NULL DEFAULT FALSE CHECK (external_custody_ratified = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, issuer_ref, key_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, issuer_ref)
        REFERENCES t02_iam_org_candidate.issuer_roots (tenant_id, company_id, environment_id, issuer_ref)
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
""" + "\n" + build_product_rls_ddl(
    "t02_iam_org_candidate", PRODUCT_RLS_CATALOG["t02_iam_org_candidate"]
)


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
    parent_unit_id: str | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """E10-03: Register or advance ORG department/team unit with hierarchy cycle & CAS guards."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_ORG_SCOPE_INVALID")
    _req_token(unit_id, "T02_UNIT_ID_INVALID")
    _req_token(department_name, "T02_DEPARTMENT_INVALID")
    _req_token(team_name, "T02_TEAM_INVALID")
    if status not in ("ACTIVE", "ARCHIVED", "HOLD"):
        raise T02StoreError("T02_UNIT_STATUS_INVALID")
    if parent_unit_id is not None:
        _req_token(parent_unit_id, "T02_PARENT_UNIT_ID_INVALID")
        if parent_unit_id == unit_id:
            raise T02StoreError("T02_ORG_SELF_CYCLE_FORBIDDEN")
    if expected_revision is not None and (type(expected_revision) is not int or expected_revision < 1):
        raise T02StoreError("T02_EXPECTED_REVISION_INVALID")
    verify_t03_rls_context(cursor)
    if parent_unit_id is not None:
        # Lock parent row and walk ancestry to prevent cross-tenant or cyclic hierarchy.
        curr = parent_unit_id
        visited: set[str] = {unit_id}
        depth = 0
        while curr is not None:
            if curr in visited:
                raise T02StoreError("T02_ORG_HIERARCHY_CYCLE_FORBIDDEN")
            visited.add(curr)
            depth += 1
            if depth > 32:
                raise T02StoreError("T02_ORG_HIERARCHY_DEPTH_EXCEEDED")
            cursor.execute(
                "SELECT parent_unit_id, status FROM t02_iam_org_candidate.org_units "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND unit_id = %s "
                "FOR SHARE",
                (scope.tenant_id, scope.company_id, scope.environment_id, curr),
            )
            prow = cursor.fetchone()
            if prow is None:
                raise T02StoreError("T02_ORG_PARENT_NOT_FOUND")
            if curr == parent_unit_id and prow[1] != "ACTIVE":
                raise T02StoreError("T02_ORG_PARENT_NOT_ACTIVE")
            curr = prow[0]
    if expected_revision is not None:
        cursor.execute(
            "SELECT unit_revision FROM t02_iam_org_candidate.org_units "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND unit_id = %s "
            "FOR UPDATE",
            (scope.tenant_id, scope.company_id, scope.environment_id, unit_id),
        )
        existing = cursor.fetchone()
        if existing is None or int(existing[0]) != expected_revision:
            raise T03StoreConflictError("T02_ORG_UNIT_REVISION_MISMATCH")
        cursor.execute(
            "UPDATE t02_iam_org_candidate.org_units "
            "SET parent_unit_id = %s, department_name = %s, team_name = %s, status = %s, "
            "unit_revision = unit_revision + 1, updated_at = now() "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND unit_id = %s "
            "AND unit_revision = %s RETURNING unit_revision",
            (
                parent_unit_id,
                department_name,
                team_name,
                status,
                scope.tenant_id,
                scope.company_id,
                scope.environment_id,
                unit_id,
                expected_revision,
            ),
        )
        row = cursor.fetchone()
        if row is None:
            raise T03StoreConflictError("T02_ORG_UNIT_REVISION_MISMATCH")
    elif parent_unit_id is None:
        cursor.execute(
            "INSERT INTO t02_iam_org_candidate.org_units "
            "(tenant_id, company_id, environment_id, unit_id, department_name, team_name, unit_revision, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, 1, %s) "
            "ON CONFLICT (tenant_id, company_id, environment_id, unit_id) DO UPDATE "
            "SET department_name = EXCLUDED.department_name, team_name = EXCLUDED.team_name, "
            "status = EXCLUDED.status, unit_revision = t02_iam_org_candidate.org_units.unit_revision + 1, "
            "updated_at = now() "
            "RETURNING unit_revision",
            (
                scope.tenant_id,
                scope.company_id,
                scope.environment_id,
                unit_id,
                department_name,
                team_name,
                status,
            ),
        )
        row = cursor.fetchone()
    else:
        cursor.execute(
            "INSERT INTO t02_iam_org_candidate.org_units "
            "(tenant_id, company_id, environment_id, unit_id, parent_unit_id, department_name, team_name, unit_revision, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s) "
            "ON CONFLICT (tenant_id, company_id, environment_id, unit_id) DO UPDATE "
            "SET parent_unit_id = EXCLUDED.parent_unit_id, "
            "department_name = EXCLUDED.department_name, team_name = EXCLUDED.team_name, "
            "status = EXCLUDED.status, unit_revision = t02_iam_org_candidate.org_units.unit_revision + 1, "
            "updated_at = now() "
            "RETURNING unit_revision",
            (
                scope.tenant_id,
                scope.company_id,
                scope.environment_id,
                unit_id,
                parent_unit_id,
                department_name,
                team_name,
                status,
            ),
        )
        row = cursor.fetchone()
    return {
        "unit_id": unit_id,
        "parent_unit_id": parent_unit_id,
        "department_name": department_name,
        "team_name": team_name,
        "unit_revision": int(row[0]),
        "status": status,
    }


def list_org_hierarchy_current_revision(
    cursor: Any,
    *,
    scope: T03Scope,
    include_inactive: bool = False,
) -> dict[str, Any]:
    """E10-03 (MVP-02 / RT-048): Read authoritative current-revision ORG hierarchy and active memberships."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_ORG_SCOPE_INVALID")
    verify_t03_rls_context(cursor)
    if include_inactive:
        cursor.execute(
            "SELECT unit_id, parent_unit_id, department_name, team_name, unit_revision, status "
            "FROM t02_iam_org_candidate.org_units "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "ORDER BY unit_id ASC",
            (scope.tenant_id, scope.company_id, scope.environment_id),
        )
    else:
        cursor.execute(
            "SELECT unit_id, parent_unit_id, department_name, team_name, unit_revision, status "
            "FROM t02_iam_org_candidate.org_units "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND status = 'ACTIVE' "
            "ORDER BY unit_id ASC",
            (scope.tenant_id, scope.company_id, scope.environment_id),
        )
    units = [
        {
            "unit_id": r[0],
            "parent_unit_id": r[1],
            "department_name": r[2],
            "team_name": r[3],
            "unit_revision": int(r[4]),
            "status": r[5],
        }
        for r in cursor.fetchall()
    ]
    cursor.execute(
        "SELECT project_id, principal_id, unit_id, role_name, can_create_workitem, can_read_workitem, "
        "active, membership_revision, membership_digest "
        "FROM t02_iam_org_candidate.org_memberships "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND active = TRUE "
        "ORDER BY project_id ASC, principal_id ASC",
        (scope.tenant_id, scope.company_id, scope.environment_id),
    )
    memberships = [
        {
            "project_id": r[0],
            "principal_id": r[1],
            "unit_id": r[2],
            "role_name": r[3],
            "can_create_workitem": bool(r[4]),
            "can_read_workitem": bool(r[5]),
            "active": bool(r[6]),
            "membership_revision": int(r[7]),
            "membership_digest": r[8],
        }
        for r in cursor.fetchall()
    ]
    digest_payload = json.dumps(
        {"scope": [scope.tenant_id, scope.company_id, scope.environment_id], "units": units, "memberships": memberships},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "tenant_id": scope.tenant_id,
        "company_id": scope.company_id,
        "environment_id": scope.environment_id,
        "unit_count": len(units),
        "active_membership_count": len(memberships),
        "units": units,
        "memberships": memberships,
        "hierarchy_revision_digest": "sha256:" + hashlib.sha256(digest_payload).hexdigest(),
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


def _req_hex64(value: Any, code: str) -> str:
    if type(value) is not str or not _HEX64_RE.fullmatch(value):
        raise T02StoreError(code)
    return value


def _req_hex128(value: Any, code: str) -> str:
    if type(value) is not str or not _HEX128_RE.fullmatch(value):
        raise T02StoreError(code)
    return value


def issuer_session_assertion_payload(
    *,
    scope: T03Scope,
    issuer_ref: str,
    key_id: str,
    session_id: str,
    principal_id: str,
    principal_kind: str,
    issued_at_epoch: int,
    expires_at_epoch: int,
) -> bytes:
    """Canonical deterministic byte payload signed by an Ed25519 issuer custody key."""
    payload = [
        "aicos-t02-issuer-session-v1",
        scope.tenant_id,
        scope.company_id,
        scope.environment_id,
        issuer_ref,
        key_id,
        session_id,
        principal_id,
        principal_kind,
        int(issued_at_epoch),
        int(expires_at_epoch),
    ]
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def register_issuer_custody_key(
    cursor: Any,
    *,
    scope: T03Scope,
    issuer_ref: str,
    key_id: str,
    public_key_hex: str,
    custody_ref: str,
    key_epoch: int = 1,
) -> dict[str, Any]:
    """E01-01: Bind an Ed25519 public key to an active issuer_root (DEV isolated custody; external_custody_ratified=False)."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_CUSTODY_SCOPE_INVALID")
    _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
    _req_token(key_id, "T02_KEY_ID_INVALID")
    _req_hex64(public_key_hex, "T02_PUBLIC_KEY_HEX_INVALID")
    _req_token(custody_ref, "T02_CUSTODY_REF_INVALID")
    if type(key_epoch) is not int or key_epoch < 1:
        raise T02StoreError("T02_KEY_EPOCH_INVALID")

    key_sha256 = "sha256:" + hashlib.sha256(bytes.fromhex(public_key_hex)).hexdigest()
    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT root_digest, custody_ref, status FROM t02_iam_org_candidate.issuer_roots "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND issuer_ref = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref),
    )
    row = cursor.fetchone()
    if row is None or row[2] != "ACTIVE":
        raise T02StoreError("T02_ISSUER_ROOT_NOT_ACTIVE")
    if not compare_digest(str(row[0]), key_sha256) or str(row[1]) != custody_ref:
        raise T02StoreError("T02_ISSUER_ROOT_DIGEST_CUSTODY_MISMATCH")

    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.issuer_custody_keys "
        "(tenant_id, company_id, environment_id, issuer_ref, key_id, public_key_hex, "
        "key_sha256, custody_ref, key_epoch, status, external_custody_ratified) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ACTIVE', FALSE)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            issuer_ref, key_id, public_key_hex, key_sha256, custody_ref, key_epoch,
        ),
    )
    return {
        "issuer_ref": issuer_ref,
        "key_id": key_id,
        "key_sha256": key_sha256,
        "custody_ref": custody_ref,
        "key_epoch": key_epoch,
        "status": "ACTIVE",
        "external_custody_ratified": False,
    }


def rotate_issuer_custody_key_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    issuer_ref: str,
    expected_key_id: str,
    expected_key_epoch: int,
    new_key_id: str,
    new_public_key_hex: str,
    new_custody_ref: str,
) -> dict[str, Any]:
    """E01-01: CAS-protected atomic Ed25519 custody key rotation under FOR UPDATE lock."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_CUSTODY_SCOPE_INVALID")
    _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
    _req_token(expected_key_id, "T02_KEY_ID_INVALID")
    _req_token(new_key_id, "T02_NEW_KEY_ID_INVALID")
    _req_hex64(new_public_key_hex, "T02_PUBLIC_KEY_HEX_INVALID")
    _req_token(new_custody_ref, "T02_CUSTODY_REF_INVALID")
    if type(expected_key_epoch) is not int or expected_key_epoch < 1:
        raise T02StoreError("T02_KEY_EPOCH_INVALID")
    if new_key_id == expected_key_id:
        raise T02StoreError("T02_ROTATION_KEY_ID_UNCHANGED")

    new_sha = "sha256:" + hashlib.sha256(bytes.fromhex(new_public_key_hex)).hexdigest()
    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT status FROM t02_iam_org_candidate.issuer_roots "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND issuer_ref = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref),
    )
    irow = cursor.fetchone()
    if irow is None or irow[0] != "ACTIVE":
        raise T03StoreConflictError("T02_ISSUER_ROOT_NOT_ACTIVE")

    cursor.execute(
        "UPDATE t02_iam_org_candidate.issuer_custody_keys "
        "SET status = 'ROTATED', updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND issuer_ref = %s AND key_id = %s AND key_epoch = %s AND status = 'ACTIVE' "
        "RETURNING key_epoch",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref, expected_key_id, expected_key_epoch),
    )
    old_row = cursor.fetchone()
    if old_row is None:
        raise T03StoreConflictError("T02_CUSTODY_ROTATION_CAS_CONFLICT")

    next_epoch = expected_key_epoch + 1
    cursor.execute(
        "UPDATE t02_iam_org_candidate.issuer_roots "
        "SET root_digest = %s, custody_ref = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND issuer_ref = %s",
        (new_sha, new_custody_ref, scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref),
    )
    cursor.execute(
        "INSERT INTO t02_iam_org_candidate.issuer_custody_keys "
        "(tenant_id, company_id, environment_id, issuer_ref, key_id, public_key_hex, "
        "key_sha256, custody_ref, key_epoch, status, external_custody_ratified) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ACTIVE', FALSE)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            issuer_ref, new_key_id, new_public_key_hex, new_sha, new_custody_ref, next_epoch,
        ),
    )
    return {
        "issuer_ref": issuer_ref,
        "rotated_from_key_id": expected_key_id,
        "key_id": new_key_id,
        "key_sha256": new_sha,
        "custody_ref": new_custody_ref,
        "key_epoch": next_epoch,
        "external_custody_ratified": False,
    }


def revoke_issuer_root_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    issuer_ref: str,
) -> dict[str, Any]:
    """E01-01/E01-04: Atomically revoke issuer root and all its custody keys under FOR UPDATE lock."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_CUSTODY_SCOPE_INVALID")
    _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "UPDATE t02_iam_org_candidate.issuer_roots "
        "SET status = 'REVOKED' "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND issuer_ref = %s AND status = 'ACTIVE' "
        "RETURNING issuer_ref",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref),
    )
    if cursor.fetchone() is None:
        raise T03StoreConflictError("T02_ISSUER_REVOKE_CAS_CONFLICT")
    cursor.execute(
        "UPDATE t02_iam_org_candidate.issuer_custody_keys "
        "SET status = 'REVOKED', updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND issuer_ref = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref),
    )
    return {"issuer_ref": issuer_ref, "status": "REVOKED"}


def verify_signed_issuer_session_assertion(
    cursor: Any,
    *,
    scope: T03Scope,
    issuer_ref: str,
    key_id: str,
    session_id: str,
    principal_id: str,
    principal_kind: str,
    issued_at_epoch: int,
    expires_at_epoch: int,
    signature_hex: str,
) -> dict[str, Any]:
    """E01-01: Verify real Ed25519 signature of a server session assertion against FOR SHARE locked custody key."""
    try:
        if type(scope) is not T03Scope:
            raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
        _req_token(issuer_ref, "T02_ISSUER_REF_INVALID")
        _req_token(key_id, "T02_KEY_ID_INVALID")
        _req_token(session_id, "T02_SESSION_ID_INVALID")
        _req_token(principal_id, "T02_PRINCIPAL_ID_INVALID")
        if principal_kind not in ("HUMAN", "AGENT"):
            raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
        _req_epoch(issued_at_epoch, "T02_ISSUED_EPOCH_INVALID")
        _req_epoch(expires_at_epoch, "T02_EXPIRES_EPOCH_INVALID")
        _req_hex128(signature_hex, "T02_SIGNATURE_HEX_INVALID")
        verify_t03_rls_context(cursor)
    except T02AuthzDeniedError:
        raise
    except Exception:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED") from None

    cursor.execute(
        "SELECT i.root_digest, i.status, k.public_key_hex, k.key_sha256, k.key_epoch, k.status "
        "FROM t02_iam_org_candidate.issuer_roots i "
        "JOIN t02_iam_org_candidate.issuer_custody_keys k "
        "  ON k.tenant_id = i.tenant_id AND k.company_id = i.company_id "
        " AND k.environment_id = i.environment_id AND k.issuer_ref = i.issuer_ref "
        "WHERE i.tenant_id = %s AND i.company_id = %s AND i.environment_id = %s "
        "  AND i.issuer_ref = %s AND k.key_id = %s "
        "FOR SHARE OF i, k",
        (scope.tenant_id, scope.company_id, scope.environment_id, issuer_ref, key_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    root_digest, issuer_status, pub_hex, key_sha256, key_epoch, key_status = row
    if issuer_status != "ACTIVE" or key_status != "ACTIVE":
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if not isinstance(pub_hex, str) or not _HEX64_RE.fullmatch(pub_hex):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    computed_sha = "sha256:" + hashlib.sha256(bytes.fromhex(pub_hex)).hexdigest()
    if not compare_digest(str(root_digest), computed_sha) or not compare_digest(str(key_sha256), computed_sha):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    payload = issuer_session_assertion_payload(
        scope=scope,
        issuer_ref=issuer_ref,
        key_id=key_id,
        session_id=session_id,
        principal_id=principal_id,
        principal_kind=principal_kind,
        issued_at_epoch=issued_at_epoch,
        expires_at_epoch=expires_at_epoch,
    )
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex))
        pub.verify(bytes.fromhex(signature_hex), payload)
    except Exception:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED") from None

    return {
        "issuer_ref": issuer_ref,
        "key_id": key_id,
        "key_epoch": int(key_epoch),
        "key_sha256": computed_sha,
        "signature_verified": True,
        "external_custody_ratified": False,
    }


def revoke_project_membership_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    principal_id: str,
    expected_membership_revision: int,
) -> dict[str, Any]:
    """E01-05/E01-06/E10-03: CAS-protected atomic ORG project membership revocation under FOR UPDATE lock."""
    if type(scope) is not T03Scope:
        raise T02StoreError("T02_MEMBERSHIP_SCOPE_INVALID")
    _req_token(project_id, "T02_PROJECT_ID_INVALID")
    _req_token(principal_id, "T02_PRINCIPAL_ID_INVALID")
    if type(expected_membership_revision) is not int or expected_membership_revision < 1:
        raise T02StoreError("T02_EXPECTED_MEMBERSHIP_REVISION_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT m.unit_id, u.department_name, u.team_name, m.role_name, "
        "m.can_create_workitem, m.can_read_workitem, m.active, m.membership_revision "
        "FROM t02_iam_org_candidate.org_memberships m "
        "JOIN t02_iam_org_candidate.org_units u "
        "  ON u.tenant_id = m.tenant_id AND u.company_id = m.company_id "
        " AND u.environment_id = m.environment_id AND u.unit_id = m.unit_id "
        "WHERE m.tenant_id = %s AND m.company_id = %s AND m.environment_id = %s "
        "  AND m.project_id = %s AND m.principal_id = %s "
        "FOR UPDATE OF m",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, principal_id),
    )
    row = cursor.fetchone()
    if row is None or row[6] is not True or int(row[7]) != expected_membership_revision:
        raise T03StoreConflictError("T02_MEMBERSHIP_REVOKE_CAS_CONFLICT")
    unit_id, department_name, team_name, role_name, can_create, can_read, _active, cur_rev = row
    next_rev = int(cur_rev) + 1
    new_digest = compute_org_membership_digest(
        scope=scope,
        project_id=project_id,
        principal_id=principal_id,
        unit_id=unit_id,
        department_name=department_name,
        team_name=team_name,
        role_name=role_name,
        can_create_workitem=bool(can_create),
        can_read_workitem=bool(can_read),
        membership_revision=next_rev,
    )
    cursor.execute(
        "UPDATE t02_iam_org_candidate.org_memberships "
        "SET active = FALSE, membership_revision = %s, membership_digest = %s, updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND principal_id = %s AND membership_revision = %s AND active IS TRUE "
        "RETURNING membership_revision",
        (
            next_rev, new_digest,
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, principal_id, expected_membership_revision,
        ),
    )
    updated = cursor.fetchone()
    if updated is None:
        raise T03StoreConflictError("T02_MEMBERSHIP_REVOKE_CAS_CONFLICT")
    return {
        "project_id": project_id,
        "principal_id": principal_id,
        "active": False,
        "membership_revision": int(updated[0]),
        "org_membership_digest": new_digest,
    }


@dataclass(frozen=True)
class T02AuthorizedAgentContext:
    scope: T03Scope
    principal_id: str
    principal_kind: str
    agent_instance_id: str
    agent_def_id: str
    workstation_ref: str
    capability_digest: str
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
    spend_allowed: bool = field(default=False, init=False)


def authorize_agent_action_for_write(
    cursor: Any,
    *,
    scope: T03Scope,
    credential: str,
    project_id: str,
    expected_agent_instance_id: str,
    action: str,
    now_epoch: int,
    expected_issuer_ref: str,
) -> T02AuthorizedAgentContext:
    """E01-02/E01-05/E04-01: Atomic FOR SHARE authorization fence for AGENT runtime execution.

    Strictly requires principal_kind == 'AGENT', matching agent_instance_id, active
    issuer_root, non-revoked session, active ORG unit & membership, and registered
    ACTIVE agent_definition / non-retired agent_instance in the same unit.
    """
    if type(scope) is not T03Scope or type(action) is not str or action not in _VALID_AGENT_ACTIONS:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    if (
        type(project_id) is not str or not _SAFE_TOKEN_RE.fullmatch(project_id)
        or type(expected_agent_instance_id) is not str or not _SAFE_TOKEN_RE.fullmatch(expected_agent_instance_id)
        or type(expected_issuer_ref) is not str or not _SAFE_TOKEN_RE.fullmatch(expected_issuer_ref)
        or type(now_epoch) is not int or now_epoch < 0 or now_epoch >= 2**63
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    try:
        rls_ctx = verify_t03_rls_context(cursor)
        cred_sha = credential_digest(credential)
    except Exception:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED") from None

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
        session_id, stored_sha, principal_id, principal_kind, agent_instance_id,
        issuer_ref, issued_at_epoch, expires_at_epoch, authz_revision,
        revoked, root_digest, custody_ref, issuer_status,
    ) = sess_row
    if (
        not isinstance(stored_sha, str)
        or not compare_digest(cred_sha, stored_sha)
        or principal_kind != "AGENT"
        or agent_instance_id != expected_agent_instance_id
        or revoked is not False
        or issuer_status != "ACTIVE"
        or issuer_ref != expected_issuer_ref
        or not (int(issued_at_epoch) <= now_epoch < int(expires_at_epoch))
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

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
        unit_id, department_name, team_name, unit_status, role_name,
        can_create_workitem, can_read_workitem, active, membership_revision, membership_digest,
    ) = mem_row
    if unit_status != "ACTIVE" or active is not True or can_read_workitem is not True:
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

    cursor.execute(
        "SELECT ai.agent_def_id, ai.unit_id, ai.workstation_ref, ai.status, "
        "ad.role_name, ad.capability_digest, ad.status "
        "FROM domain_core_candidate.agent_instances ai "
        "JOIN domain_core_candidate.agent_definitions ad "
        "  ON ad.tenant_id = ai.tenant_id AND ad.company_id = ai.company_id "
        " AND ad.environment_id = ai.environment_id AND ad.agent_def_id = ai.agent_def_id "
        "WHERE ai.tenant_id = %s AND ai.company_id = %s AND ai.environment_id = %s "
        "  AND ai.agent_instance_id = %s "
        "FOR SHARE OF ai, ad",
        (scope.tenant_id, scope.company_id, scope.environment_id, expected_agent_instance_id),
    )
    ag_row = cursor.fetchone()
    if ag_row is None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    agent_def_id, ai_unit_id, workstation_ref, ai_status, def_role, cap_digest, def_status = ag_row
    if (
        ai_unit_id != unit_id
        or def_role != role_name
        or def_status != "ACTIVE"
        or ai_status not in ("IDLE", "ASSIGNED", "RUNNING")
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")

    return T02AuthorizedAgentContext(
        scope=scope,
        principal_id=principal_id,
        principal_kind=principal_kind,
        agent_instance_id=expected_agent_instance_id,
        agent_def_id=agent_def_id,
        workstation_ref=workstation_ref,
        capability_digest=cap_digest,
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


def verify_db_clock_session_before_commit(
    cursor: Any,
    *,
    scope: T03Scope,
    session_id: str,
    expected_authz_revision: int,
) -> dict[str, Any]:
    """E01-12/T04 (D0): Re-verify session expiry and revocation against PostgreSQL clock_timestamp() right before COMMIT.

    Eliminates Python wall-clock drift between authorization and COMMIT.
    Does NOT ratify protected production COMMIT (protected_authorize_and_persist_workitem stays HOLD).
    """
    if type(scope) is not T03Scope:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    _req_token(session_id, "T02_SESSION_ID_INVALID")
    if type(expected_authz_revision) is not int or expected_authz_revision < 1:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    cursor.execute(
        "SELECT FLOOR(EXTRACT(EPOCH FROM clock_timestamp()))::BIGINT, "
        "s.issued_at_epoch, s.expires_at_epoch, s.authz_revision, s.revoked, i.status "
        "FROM t02_iam_org_candidate.iam_sessions s "
        "JOIN t02_iam_org_candidate.issuer_roots i "
        "  ON i.tenant_id = s.tenant_id AND i.company_id = s.company_id "
        " AND i.environment_id = s.environment_id AND i.issuer_ref = s.issuer_ref "
        "WHERE s.tenant_id = %s AND s.company_id = %s AND s.environment_id = %s "
        "  AND s.session_id = %s FOR SHARE OF s, i",
        (scope.tenant_id, scope.company_id, scope.environment_id, session_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    db_now, issued_ep, expires_ep, authz_rev, revoked, issuer_status = row
    if (
        revoked is not False
        or issuer_status != "ACTIVE"
        or int(authz_rev) != expected_authz_revision
        or not (int(issued_ep) <= int(db_now) < int(expires_ep))
    ):
        raise T02AuthzDeniedError("T02_AUTHZ_DENIED")
    return {
        "db_clock_epoch": int(db_now),
        "session_id": session_id,
        "authz_revision": int(authz_rev),
        "protected_commit_ratified": False,
    }


def protected_authorize_and_persist_workitem(*_args: Any, **_kwargs: Any) -> NoReturn:
    """T02+T04 protected production COMMIT entry point remains fail-closed HOLD."""
    require_strict_postgres_commit()
    raise T03StoreError("T02_T04_PROTECTED_COMMIT_HOLD")
