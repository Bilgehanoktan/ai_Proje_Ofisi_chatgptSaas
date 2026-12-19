"""E01 (07..11), E02 (06..14), and E10 (01, 02, 04, 05, 07) PostgreSQL domain store.

Provides isolated DEV server-side persistence under ENABLE+FORCE RLS for:
  - E10-01/02/04/05/07: Tenants/Companies/Environments, AgentDefinitions/Instances, Tenant Entitlements
  - E01-07..11: Project/WorkOwner authority, Approved Plans, Release Records, ScopeBinding revocation
  - E02-06..14: 6-role atomic witness, outbox consumer dedup/order, durable Result/Evidence & terminal anchor
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any

from app.core.transaction.postgres_product_rls import (
    PRODUCT_RLS_CATALOG,
    build_product_rls_ddl,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

_SHA256_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


E01_E02_E10_DOMAIN_DDL = """
CREATE SCHEMA IF NOT EXISTS domain_core_candidate;

CREATE TABLE IF NOT EXISTS domain_core_candidate.companies (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    company_name TEXT NOT NULL,
    owner_principal_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'SUSPENDED', 'HOLD')),
    version BIGINT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.tenant_entitlements (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    entitlement_ref TEXT NOT NULL,
    worktype_id TEXT NOT NULL,
    worktype_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED', 'HOLD')),
    revision BIGINT NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, entitlement_ref)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.agent_definitions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    agent_def_id TEXT NOT NULL,
    role_name TEXT NOT NULL,
    capability_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'RETIRED', 'HOLD')),
    PRIMARY KEY (tenant_id, company_id, environment_id, agent_def_id)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.agent_instances (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    agent_instance_id TEXT NOT NULL,
    agent_def_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    workstation_ref TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('IDLE', 'ASSIGNED', 'RUNNING', 'HOLD', 'RETIRED')),
    PRIMARY KEY (tenant_id, company_id, environment_id, agent_instance_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, agent_def_id)
        REFERENCES domain_core_candidate.agent_definitions (tenant_id, company_id, environment_id, agent_def_id)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.approved_plans (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    plan_ref TEXT NOT NULL,
    plan_revision TEXT NOT NULL,
    dag_digest TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'SUPERSEDED', 'HOLD')),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, plan_ref, plan_revision)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.worktype_release_records (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    worktype_id TEXT NOT NULL,
    worktype_version TEXT NOT NULL,
    release_digest TEXT NOT NULL,
    owner_principal_id TEXT NOT NULL,
    release_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (release_allowed = FALSE),
    status TEXT NOT NULL CHECK (status IN ('CANDIDATE_HOLD', 'REVOKED')),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, worktype_id, worktype_version)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.scope_binding_revocations (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    binding_revision TEXT NOT NULL,
    revoked_by TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, binding_revision)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.outbox_consumptions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    consumer_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    event_seq BIGINT NOT NULL CHECK (event_seq >= 1),
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, consumer_id, event_id)
);

CREATE TABLE IF NOT EXISTS domain_core_candidate.workitem_results (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    result_id TEXT NOT NULL,
    result_digest TEXT NOT NULL,
    evidence_digest TEXT NOT NULL,
    terminal_anchor TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('PENDING_QA', 'QA_PASS', 'QA_FAIL', 'IV_HOLD', 'RELEASE_HOLD')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, workitem_id, result_id)
);
""" + "\n" + build_product_rls_ddl(
    "domain_core_candidate", PRODUCT_RLS_CATALOG["domain_core_candidate"]
)


def _req_tok(val: Any, code: str) -> str:
    if type(val) is not str or not _TOKEN_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def _req_sha(val: Any, code: str) -> str:
    if type(val) is not str or not _SHA256_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def register_company(
    cursor: Any,
    *,
    scope: T03Scope,
    company_name: str,
    owner_principal_id: str,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E10-01/E10-02: Server-authoritative tenant/company/environment persistence."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E10_SCOPE_INVALID")
    if type(company_name) is not str or not company_name.strip():
        raise T03StoreError("E10_COMPANY_NAME_INVALID")
    _req_tok(owner_principal_id, "E10_OWNER_INVALID")
    if status not in ("ACTIVE", "SUSPENDED", "HOLD"):
        raise T03StoreError("E10_COMPANY_STATUS_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO domain_core_candidate.companies "
        "(tenant_id, company_id, environment_id, company_name, owner_principal_id, status, version) "
        "VALUES (%s, %s, %s, %s, %s, %s, 1)",
        (scope.tenant_id, scope.company_id, scope.environment_id, company_name.strip(), owner_principal_id, status),
    )
    return {"company_id": scope.company_id, "company_name": company_name.strip(), "status": status, "version": 1}


def upsert_tenant_entitlement(
    cursor: Any,
    *,
    scope: T03Scope,
    entitlement_ref: str,
    worktype_id: str,
    worktype_version: str,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E10-05: Tenant entitlement activation / revocation."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E10_SCOPE_INVALID")
    _req_tok(entitlement_ref, "E10_ENTITLEMENT_REF_INVALID")
    _req_tok(worktype_id, "E10_WORKTYPE_ID_INVALID")
    _req_tok(worktype_version, "E10_WORKTYPE_VERSION_INVALID")
    if status not in ("ACTIVE", "REVOKED", "HOLD"):
        raise T03StoreError("E10_ENTITLEMENT_STATUS_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO domain_core_candidate.tenant_entitlements "
        "(tenant_id, company_id, environment_id, entitlement_ref, worktype_id, worktype_version, status, revision) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, 1) "
        "ON CONFLICT (tenant_id, company_id, environment_id, entitlement_ref) DO UPDATE "
        "SET status = EXCLUDED.status, revision = domain_core_candidate.tenant_entitlements.revision + 1, "
        "updated_at = now() RETURNING revision",
        (scope.tenant_id, scope.company_id, scope.environment_id, entitlement_ref, worktype_id, worktype_version, status),
    )
    rev = int(cursor.fetchone()[0])
    return {"entitlement_ref": entitlement_ref, "status": status, "revision": rev}


def register_agent_definition_and_instance(
    cursor: Any,
    *,
    scope: T03Scope,
    agent_def_id: str,
    role_name: str,
    capability_digest: str,
    agent_instance_id: str,
    unit_id: str,
    workstation_ref: str,
) -> dict[str, Any]:
    """E10-04/E04-01/E07-07: Register AgentDefinition and workstation-bound AgentInstance."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E10_SCOPE_INVALID")
    _req_tok(agent_def_id, "E10_AGENT_DEF_INVALID")
    _req_tok(role_name, "E10_ROLE_INVALID")
    _req_sha(capability_digest, "E10_CAPABILITY_DIGEST_INVALID")
    _req_tok(agent_instance_id, "E10_AGENT_INSTANCE_INVALID")
    _req_tok(unit_id, "E10_UNIT_ID_INVALID")
    _req_tok(workstation_ref, "E10_WORKSTATION_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO domain_core_candidate.agent_definitions "
        "(tenant_id, company_id, environment_id, agent_def_id, role_name, capability_digest, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'ACTIVE') "
        "ON CONFLICT (tenant_id, company_id, environment_id, agent_def_id) DO NOTHING",
        (scope.tenant_id, scope.company_id, scope.environment_id, agent_def_id, role_name, capability_digest),
    )
    cursor.execute(
        "INSERT INTO domain_core_candidate.agent_instances "
        "(tenant_id, company_id, environment_id, agent_instance_id, agent_def_id, unit_id, workstation_ref, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, 'IDLE')",
        (scope.tenant_id, scope.company_id, scope.environment_id, agent_instance_id, agent_def_id, unit_id, workstation_ref),
    )
    return {"agent_def_id": agent_def_id, "agent_instance_id": agent_instance_id, "workstation_ref": workstation_ref, "status": "IDLE"}


def register_approved_plan(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    plan_ref: str,
    plan_revision: str,
    dag_digest: str,
    approved_by: str,
) -> dict[str, Any]:
    """E01-08: Persist immutable approved plan revision (superseding prior APPROVED revisions)."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_tok(plan_ref, "E01_PLAN_REF_INVALID")
    _req_sha(plan_revision, "E01_PLAN_REVISION_INVALID")
    _req_sha(dag_digest, "E01_DAG_DIGEST_INVALID")
    _req_tok(approved_by, "E01_APPROVED_BY_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "UPDATE domain_core_candidate.approved_plans "
        "SET status = 'SUPERSEDED' "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND plan_ref = %s AND status = 'APPROVED' AND plan_revision <> %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, plan_ref, plan_revision),
    )
    cursor.execute(
        "INSERT INTO domain_core_candidate.approved_plans "
        "(tenant_id, company_id, environment_id, project_id, plan_ref, plan_revision, dag_digest, approved_by, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'APPROVED')",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, plan_ref, plan_revision, dag_digest, approved_by),
    )
    return {"project_id": project_id, "plan_ref": plan_ref, "plan_revision": plan_revision, "status": "APPROVED"}


def verify_approved_plan_current(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    plan_ref: str,
    plan_revision: str,
    lock_for_write: bool = False,
) -> dict[str, Any]:
    """E01-08: Verify plan revision is currently APPROVED (reject stale/SUPERSEDED revisions)."""
    if type(lock_for_write) is not bool:
        raise T03StoreError("E01_PLAN_LOCK_MODE_INVALID")
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_tok(plan_ref, "E01_PLAN_REF_INVALID")
    _req_sha(plan_revision, "E01_PLAN_REVISION_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT status, dag_digest FROM domain_core_candidate.approved_plans "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND plan_ref = %s AND plan_revision = %s"
        + (" FOR SHARE" if lock_for_write else ""),
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, plan_ref, plan_revision),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E01_APPROVED_PLAN_NOT_FOUND")
    if row[0] != "APPROVED":
        raise T03StoreConflictError(f"E01_APPROVED_PLAN_STALE:{row[0]}")
    return {"project_id": project_id, "plan_ref": plan_ref, "plan_revision": plan_revision, "dag_digest": row[1], "status": "APPROVED"}


def register_worktype_release_record(
    cursor: Any,
    *,
    scope: T03Scope,
    worktype_id: str,
    worktype_version: str,
    release_digest: str,
    owner_principal_id: str,
) -> dict[str, Any]:
    """E01-09: Persist exact-version WorkType release candidate record (release_allowed=False HOLD)."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(worktype_id, "E01_WORKTYPE_ID_INVALID")
    _req_tok(worktype_version, "E01_WORKTYPE_VERSION_INVALID")
    _req_sha(release_digest, "E01_RELEASE_DIGEST_INVALID")
    _req_tok(owner_principal_id, "E01_OWNER_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO domain_core_candidate.worktype_release_records "
        "(tenant_id, company_id, environment_id, worktype_id, worktype_version, "
        "release_digest, owner_principal_id, release_allowed, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE, 'CANDIDATE_HOLD')",
        (scope.tenant_id, scope.company_id, scope.environment_id, worktype_id, worktype_version, release_digest, owner_principal_id),
    )
    return {
        "worktype_id": worktype_id,
        "worktype_version": worktype_version,
        "release_digest": release_digest,
        "release_allowed": False,
        "status": "CANDIDATE_HOLD",
    }


def revoke_scope_binding_atomic(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    worktype_id: str,
    worktype_version: str,
    binding_revision: str,
    revoked_by: str,
    reason_code: str,
) -> dict[str, Any]:
    """E01-10: Atomically lock server-owned ScopeBinding (FOR UPDATE), deactivate it, and record revocation.

    Eliminates negative-row concurrency races by locking the authoritative
    t03_a1_candidate.worktype_scope_bindings row before inserting the revocation
    ledger entry keyed by the server-owned binding_digest.
    """
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_tok(worktype_id, "E01_WORKTYPE_ID_INVALID")
    _req_tok(worktype_version, "E01_WORKTYPE_VERSION_INVALID")
    _req_tok(binding_revision, "E01_BINDING_REVISION_INVALID")
    _req_tok(revoked_by, "E01_REVOKED_BY_INVALID")
    _req_tok(reason_code, "E01_REASON_CODE_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT binding_digest, active FROM t03_a1_candidate.worktype_scope_bindings "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND worktype_id = %s AND worktype_version = %s "
        "  AND binding_revision = %s FOR UPDATE",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, worktype_id, worktype_version, binding_revision,
        ),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E01_SCOPE_BINDING_NOT_FOUND")
    server_binding_digest, is_active = row
    _req_sha(server_binding_digest, "E01_BINDING_DIGEST_INVALID")
    if is_active is not True:
        raise T03StoreConflictError("E01_SCOPE_BINDING_ALREADY_REVOKED")

    cursor.execute(
        "UPDATE t03_a1_candidate.worktype_scope_bindings "
        "SET active = FALSE "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND worktype_id = %s AND worktype_version = %s "
        "  AND binding_revision = %s AND active IS TRUE",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, worktype_id, worktype_version, binding_revision,
        ),
    )
    cursor.execute(
        "INSERT INTO domain_core_candidate.scope_binding_revocations "
        "(tenant_id, company_id, environment_id, project_id, binding_revision, revoked_by, reason_code) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, project_id, binding_revision) DO NOTHING",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, server_binding_digest, revoked_by, reason_code,
        ),
    )
    return {
        "project_id": project_id,
        "worktype_id": worktype_id,
        "worktype_version": worktype_version,
        "binding_revision": binding_revision,
        "binding_digest": server_binding_digest,
        "revoked_by": revoked_by,
        "reason_code": reason_code,
        "revoked": True,
    }


def verify_and_lock_scope_binding_for_write(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    worktype_id: str,
    worktype_version: str,
    binding_revision: str,
) -> dict[str, Any]:
    """E01-10: Lock server-owned ScopeBinding (FOR SHARE) and fail closed if inactive or revoked.

    Derives the canonical binding_digest exclusively from the locked server row
    (never from a client-supplied hash), serializing against concurrent
    revoke_scope_binding_atomic (FOR UPDATE) within the same PostgreSQL transaction.
    """
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_tok(worktype_id, "E01_WORKTYPE_ID_INVALID")
    _req_tok(worktype_version, "E01_WORKTYPE_VERSION_INVALID")
    _req_tok(binding_revision, "E01_BINDING_REVISION_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT binding_digest, active, publish_ref, entitlement_ref "
        "FROM t03_a1_candidate.worktype_scope_bindings "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND worktype_id = %s AND worktype_version = %s "
        "  AND binding_revision = %s FOR SHARE",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, worktype_id, worktype_version, binding_revision,
        ),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E01_SCOPE_BINDING_NOT_FOUND")
    server_binding_digest, is_active, publish_ref, entitlement_ref = row
    _req_sha(server_binding_digest, "E01_BINDING_DIGEST_INVALID")

    cursor.execute(
        "SELECT reason_code FROM domain_core_candidate.scope_binding_revocations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND binding_revision = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, server_binding_digest),
    )
    rev_row = cursor.fetchone()
    if rev_row is not None:
        raise T03StoreConflictError(f"E01_SCOPE_BINDING_REVOKED:{rev_row[0]}")
    if is_active is not True:
        raise T03StoreConflictError("E01_SCOPE_BINDING_REVOKED:INACTIVE")

    return {
        "project_id": project_id,
        "worktype_id": worktype_id,
        "worktype_version": worktype_version,
        "binding_revision": binding_revision,
        "binding_digest": server_binding_digest,
        "publish_ref": publish_ref,
        "entitlement_ref": entitlement_ref,
        "active": True,
    }


def revoke_scope_binding(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    binding_revision: str,
    revoked_by: str,
    reason_code: str,
) -> dict[str, Any]:
    """E01-10: Persist durable ScopeBinding revocation for fail-closed enforcement."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_sha(binding_revision, "E01_BINDING_REVISION_INVALID")
    _req_tok(revoked_by, "E01_REVOKED_BY_INVALID")
    _req_tok(reason_code, "E01_REASON_CODE_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO domain_core_candidate.scope_binding_revocations "
        "(tenant_id, company_id, environment_id, project_id, binding_revision, revoked_by, reason_code) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, project_id, binding_revision) DO NOTHING",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, binding_revision, revoked_by, reason_code),
    )
    return {"project_id": project_id, "binding_revision": binding_revision, "revoked": True, "reason_code": reason_code}


def assert_scope_binding_not_revoked(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    binding_revision: str,
) -> bool:
    """E01-10: Raise conflict if ScopeBinding revision has been revoked."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E01_SCOPE_INVALID")
    _req_tok(project_id, "E01_PROJECT_ID_INVALID")
    _req_sha(binding_revision, "E01_BINDING_REVISION_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT reason_code FROM domain_core_candidate.scope_binding_revocations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND binding_revision = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, binding_revision),
    )
    row = cursor.fetchone()
    if row is not None:
        raise T03StoreConflictError(f"E01_SCOPE_BINDING_REVOKED:{row[0]}")
    return True


def consume_outbox_event_ordered(
    cursor: Any,
    *,
    scope: T03Scope,
    consumer_id: str,
    workitem_id: str,
    event_id: str,
    event_seq: int,
) -> dict[str, Any]:
    """E02-13: Durable idempotent outbox consumer enforcing monotonic per-WorkItem ordering."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E02_SCOPE_INVALID")
    _req_tok(consumer_id, "E02_CONSUMER_ID_INVALID")
    _req_tok(workitem_id, "E02_WORKITEM_ID_INVALID")
    _req_tok(event_id, "E02_EVENT_ID_INVALID")
    if type(event_seq) is not int or event_seq < 1:
        raise T03StoreError("E02_EVENT_SEQ_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT workitem_id, event_seq FROM domain_core_candidate.outbox_consumptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND consumer_id = %s AND event_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, consumer_id, event_id),
    )
    existing = cursor.fetchone()
    if existing is not None:
        if existing[0] != workitem_id or int(existing[1]) != event_seq:
            raise T03StoreConflictError("E02_OUTBOX_IDEMPOTENCY_MISMATCH")
        return {"consumer_id": consumer_id, "event_id": event_id, "event_seq": int(existing[1]), "deduplicated": True}

    cursor.execute(
        "SELECT COALESCE(MAX(event_seq), 0) FROM domain_core_candidate.outbox_consumptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND consumer_id = %s AND workitem_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, consumer_id, workitem_id),
    )
    last_seq = int(cursor.fetchone()[0])
    if event_seq != last_seq + 1:
        raise T03StoreConflictError(f"E02_OUTBOX_ORDER_GAP:expected={last_seq + 1}:got={event_seq}")

    cursor.execute(
        "INSERT INTO domain_core_candidate.outbox_consumptions "
        "(tenant_id, company_id, environment_id, consumer_id, event_id, workitem_id, event_seq) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, consumer_id, event_id, workitem_id, event_seq),
    )
    return {"consumer_id": consumer_id, "event_id": event_id, "event_seq": event_seq, "deduplicated": False}


def persist_workitem_result_with_terminal_anchor(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    workitem_id: str,
    result_id: str,
    result_digest: str,
    evidence_digest: str,
) -> dict[str, Any]:
    """E02-14: Persist durable Result/Evidence with deterministic terminal anchor (idempotent replay / conflict)."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E02_SCOPE_INVALID")
    _req_tok(project_id, "E02_PROJECT_ID_INVALID")
    _req_tok(workitem_id, "E02_WORKITEM_ID_INVALID")
    _req_tok(result_id, "E02_RESULT_ID_INVALID")
    _req_sha(result_digest, "E02_RESULT_DIGEST_INVALID")
    _req_sha(evidence_digest, "E02_EVIDENCE_DIGEST_INVALID")
    verify_t03_rls_context(cursor)

    anchor_payload = json.dumps(
        ["aicos-e02-14-terminal-v1", scope.tenant_id, scope.company_id, scope.environment_id,
         project_id, workitem_id, result_id, result_digest, evidence_digest],
        separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")
    terminal_anchor = "sha256:" + hashlib.sha256(anchor_payload).hexdigest()

    cursor.execute(
        "SELECT project_id, result_digest, evidence_digest, terminal_anchor, state "
        "FROM domain_core_candidate.workitem_results "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND workitem_id = %s AND result_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, result_id),
    )
    existing = cursor.fetchone()
    if existing is not None:
        if (
            existing[0] != project_id
            or existing[1] != result_digest
            or existing[2] != evidence_digest
            or existing[3] != terminal_anchor
        ):
            raise T03StoreConflictError("E02_RESULT_ANCHOR_CONFLICT")
        return {
            "workitem_id": workitem_id,
            "result_id": result_id,
            "terminal_anchor": existing[3],
            "state": existing[4],
            "idempotent_replay": True,
            "release_allowed": False,
        }

    cursor.execute(
        "INSERT INTO domain_core_candidate.workitem_results "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, result_id, "
        "result_digest, evidence_digest, terminal_anchor, state) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING_QA')",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, workitem_id, result_id, result_digest, evidence_digest, terminal_anchor,
        ),
    )
    return {
        "workitem_id": workitem_id,
        "result_id": result_id,
        "terminal_anchor": terminal_anchor,
        "state": "PENDING_QA",
        "idempotent_replay": False,
        "release_allowed": False,
    }
