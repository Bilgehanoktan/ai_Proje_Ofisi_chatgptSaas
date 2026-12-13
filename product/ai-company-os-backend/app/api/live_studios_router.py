"""Live PostgreSQL 16 RLS HTTP router for the 5 blocked Studio & Memory consumers:
  - E05-10: GET /api/v1/studios/memory (Memory / Knowledge metadata, provenance & freshness; retrieval_allowed=False)
  - E07-10: GET /api/v1/studios/projects (Real PG Project/WorkItem & approved plan; PLAN_REVISION_MISMATCH check)
  - E07-12: GET /api/v1/studios/organization (Authoritative PG ORG units, memberships & hierarchy)
  - E07-13: GET /api/v1/studios/agents (Real PG AgentDefinitions, AgentInstances, runs & memberships)
  - E07-16: GET /api/v1/studios/finance (Authoritative PG budget ledger: limit/reserved/settled/released/UNKNOWN)

Zero-conflict read-only consumer over existing T02/T03/E01-E10 tables; does not modify ChatGPT E10-03/06 or Codex E09-05/06 stores.
Enforces P0-1 server clock only (rejects client now_epoch with 422 CLIENT_CLOCK_FORBIDDEN).
"""
from __future__ import annotations

import os
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    authorize_human_action_for_write,
)
from app.core.transaction.postgres_t03_workitem_store import T03Scope

router = APIRouter(prefix="/api/v1/studios", tags=["live-studios-d0"])
_NO_STORE = {"Cache-Control": "no-store"}


def _server_now_epoch() -> int:
    return int(time.time())


def _open_pg_conn() -> Any:
    dsn = os.environ.get("AICOS_D0_RESEARCH_PG_DSN", "").strip()
    if not dsn:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "STUDIOS_PG_NOT_CONFIGURED_HOLD"})
    try:
        import psycopg  # type: ignore
        from psycopg.conninfo import conninfo_to_dict  # type: ignore
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "PSYCOPG_UNAVAILABLE_HOLD"}) from exc
    info = conninfo_to_dict(dsn)
    host = info.get("host", "")
    if info.get("hostaddr") or info.get("service"):
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "STUDIOS_PG_UNSAFE_DSN_HOLD"})
    if host not in ("127.0.0.1", "::1") and not host.startswith("/"):
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "STUDIOS_PG_LOCAL_ONLY_HOLD"})
    try:
        return psycopg.connect(dsn, autocommit=False, connect_timeout=3)
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "STUDIOS_PG_CONNECT_HOLD"}) from exc


def _reject_client_clock(request: Request) -> JSONResponse | None:
    if "now_epoch" in request.query_params:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    return None


@router.get("/memory")
def get_live_memory_studio(
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    workitem_id: str | None = Query(None),
    expected_provenance_digest: str | None = Query(None),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E05-10: Authorized Memory/Knowledge metadata, snapshot revision, provenance & freshness (retrieval_allowed=False)."""
    bad = _reject_client_clock(request)
    if bad is not None:
        return bad
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    now_epoch = _server_now_epoch()
    conn = _open_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth = authorize_human_action_for_write(
                cur, scope=scope, credential=x_session_credential,
                project_id=project_id, action="READ", now_epoch=now_epoch, expected_issuer_ref=expected_issuer_ref,
            )
            if workitem_id:
                cur.execute(
                    "SELECT workitem_id, run_id, skill_ref, policy_digest, memory_snapshot_digest, retrieval_allowed "
                    "FROM qa_skill_candidate.skill_memory_bindings "
                    "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
                    "ORDER BY run_id",
                    (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
                )
            else:
                cur.execute(
                    "SELECT b.workitem_id, b.run_id, b.skill_ref, b.policy_digest, b.memory_snapshot_digest, b.retrieval_allowed "
                    "FROM qa_skill_candidate.skill_memory_bindings b "
                    "JOIN t03_a1_candidate.workitem_heads w "
                    "  ON w.tenant_id = b.tenant_id AND w.company_id = b.company_id "
                    " AND w.environment_id = b.environment_id AND w.workitem_id = b.workitem_id "
                    "WHERE b.tenant_id = %s AND b.company_id = %s AND b.environment_id = %s AND w.project_id = %s "
                    "ORDER BY b.workitem_id, b.run_id",
                    (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
                )
            bindings = [
                {
                    "workitem_id": r[0],
                    "run_id": r[1],
                    "skill_ref": r[2],
                    "policy_digest": r[3],
                    "memory_snapshot_digest": r[4],
                    "retrieval_allowed": False,
                }
                for r in cur.fetchall()
            ]
            if expected_provenance_digest is not None:
                if not expected_provenance_digest.startswith("sha256:") or not any(
                    b["memory_snapshot_digest"] == expected_provenance_digest for b in bindings
                ):
                    conn.rollback()
                    return JSONResponse(
                        {
                            "outcome": "CONFLICT",
                            "reason": "PROVENANCE_DIGEST_MISMATCH",
                            "expected_provenance_digest": expected_provenance_digest,
                            "freshness": "TAMPERED_OR_STALE_PROVENANCE",
                            "retrieval_allowed": False,
                        },
                        status_code=409,
                        headers=_NO_STORE,
                    )
            conn.rollback()
            return JSONResponse(
                {
                    "outcome": "LIVE_MEMORY_METADATA_HOLD",
                    "decision": "HOLD",
                    "source_kind": "LIVE_POSTGRES_D0",
                    "server_now_epoch": now_epoch,
                    "principal_id": auth.principal_id,
                    "project_id": project_id,
                    "freshness": "CURRENT" if bindings else "UNKNOWN",
                    "retrieval_allowed": False,
                    "bindings": bindings,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.get("/projects")
def get_live_project_studio(
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    expected_plan_revision: str | None = Query(None),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E07-10: Real PG Project/WorkItem & approved plan source; explicit PLAN_REVISION_MISMATCH check (never mixes historical fixture)."""
    bad = _reject_client_clock(request)
    if bad is not None:
        return bad
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    now_epoch = _server_now_epoch()
    conn = _open_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth = authorize_human_action_for_write(
                cur, scope=scope, credential=x_session_credential,
                project_id=project_id, action="READ", now_epoch=now_epoch, expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT plan_ref, plan_revision, dag_digest, approved_by, status "
                "FROM domain_core_candidate.approved_plans "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
                "ORDER BY plan_ref",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            plans = [
                {"plan_ref": r[0], "plan_revision": r[1], "dag_digest": r[2], "approved_by": r[3], "status": r[4]}
                for r in cur.fetchall()
            ]
            active_plans = [p for p in plans if p["status"] == "APPROVED"]
            if expected_plan_revision is not None:
                if not any(p["plan_revision"] == expected_plan_revision for p in active_plans):
                    conn.rollback()
                    return JSONResponse(
                        {
                            "outcome": "CONFLICT",
                            "reason": "PLAN_REVISION_MISMATCH",
                            "expected_plan_revision": expected_plan_revision,
                            "active_plan_revisions": [p["plan_revision"] for p in active_plans],
                            "freshness": "STALE_REVISION",
                        },
                        status_code=409,
                        headers=_NO_STORE,
                    )
            cur.execute(
                "SELECT workitem_id, worktype_id, worktype_version, plan_ref, plan_revision, state, version "
                "FROM t03_a1_candidate.workitem_heads "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
                "ORDER BY workitem_id",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            workitems = [
                {
                    "workitem_id": r[0], "worktype_id": r[1], "worktype_version": r[2],
                    "plan_ref": r[3], "plan_revision": r[4], "state": r[5], "version": int(r[6]),
                }
                for r in cur.fetchall()
            ]
            conn.rollback()
            return JSONResponse(
                {
                    "outcome": "LIVE_PROJECT_STUDIO_HOLD",
                    "decision": "HOLD",
                    "source_kind": "LIVE_POSTGRES_D0",
                    "historical_fixture_mixed": False,
                    "server_now_epoch": now_epoch,
                    "principal_id": auth.principal_id,
                    "project_id": project_id,
                    "freshness": "CURRENT" if active_plans else "UNKNOWN",
                    "approved_plans": active_plans,
                    "workitems": workitems,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.get("/organization")
def get_live_organization_studio(
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    expected_membership_revision: int | None = Query(None),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E07-12: Authoritative PG Organization Studio (fixes 503 ORG readback with live RLS-scoped units, roles & memberships)."""
    bad = _reject_client_clock(request)
    if bad is not None:
        return bad
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    now_epoch = _server_now_epoch()
    conn = _open_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth = authorize_human_action_for_write(
                cur, scope=scope, credential=x_session_credential,
                project_id=project_id, action="READ", now_epoch=now_epoch, expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT company_name, owner_principal_id, status, version "
                "FROM domain_core_candidate.companies "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id),
            )
            comp = cur.fetchone()
            cur.execute(
                "SELECT unit_id, department_name, team_name, status "
                "FROM t02_iam_org_candidate.org_units "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s ORDER BY unit_id",
                (scope.tenant_id, scope.company_id, scope.environment_id),
            )
            units = [{"unit_id": r[0], "department": r[1], "team": r[2], "status": r[3]} for r in cur.fetchall()]
            cur.execute(
                "SELECT principal_id, unit_id, role_name, can_create_workitem, can_read_workitem, active, membership_revision "
                "FROM t02_iam_org_candidate.org_memberships "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s ORDER BY principal_id",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            memberships = [
                {
                    "principal_id": r[0], "unit_id": r[1], "role_name": r[2],
                    "can_create_workitem": bool(r[3]), "can_read_workitem": bool(r[4]),
                    "active": bool(r[5]), "membership_revision": int(r[6]),
                }
                for r in cur.fetchall()
            ]
            if expected_membership_revision is not None and auth.membership_revision != expected_membership_revision:
                conn.rollback()
                return JSONResponse(
                    {
                        "outcome": "CONFLICT",
                        "reason": "ORG_MEMBERSHIP_REVISION_MISMATCH",
                        "expected_membership_revision": expected_membership_revision,
                        "current_membership_revision": auth.membership_revision,
                        "freshness": "STALE_REVISION",
                    },
                    status_code=409,
                    headers=_NO_STORE,
                )
            conn.rollback()
            return JSONResponse(
                {
                    "outcome": "LIVE_ORG_STUDIO_HOLD",
                    "decision": "HOLD",
                    "source_kind": "LIVE_POSTGRES_D0",
                    "server_now_epoch": now_epoch,
                    "principal_id": auth.principal_id,
                    "project_id": project_id,
                    "org_revision": auth.membership_revision,
                    "company": {"name": comp[0], "owner_principal_id": comp[1], "status": comp[2], "version": int(comp[3])} if comp else None,
                    "units": units,
                    "memberships": memberships,
                    "freshness": "CURRENT",
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.get("/agents")
def get_live_agent_studio(
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E07-13: Real PG AgentInstance, role, capability_digest, workstation & runtime runs (never static templates)."""
    bad = _reject_client_clock(request)
    if bad is not None:
        return bad
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    now_epoch = _server_now_epoch()
    conn = _open_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth = authorize_human_action_for_write(
                cur, scope=scope, credential=x_session_credential,
                project_id=project_id, action="READ", now_epoch=now_epoch, expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT i.agent_instance_id, i.agent_def_id, d.role_name, d.capability_digest, i.unit_id, i.workstation_ref, i.status "
                "FROM domain_core_candidate.agent_instances i "
                "JOIN domain_core_candidate.agent_definitions d "
                "  ON d.tenant_id = i.tenant_id AND d.company_id = i.company_id "
                " AND d.environment_id = i.environment_id AND d.agent_def_id = i.agent_def_id "
                "WHERE i.tenant_id = %s AND i.company_id = %s AND i.environment_id = %s ORDER BY i.agent_instance_id",
                (scope.tenant_id, scope.company_id, scope.environment_id),
            )
            instances = [
                {
                    "agent_instance_id": r[0], "agent_def_id": r[1], "role_name": r[2],
                    "capability_digest": r[3], "unit_id": r[4], "workstation_ref": r[5], "status": r[6],
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                "SELECT run_id, workitem_id, task_id, agent_instance_id, model_profile_ref, state "
                "FROM execution_candidate.agent_runs "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s ORDER BY run_id",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            runs = [
                {
                    "run_id": r[0], "workitem_id": r[1], "task_id": r[2],
                    "agent_instance_id": r[3], "model_profile_ref": r[4], "state": r[5],
                }
                for r in cur.fetchall()
            ]
            conn.rollback()
            return JSONResponse(
                {
                    "outcome": "LIVE_AGENT_STUDIO_HOLD",
                    "decision": "HOLD",
                    "source_kind": "LIVE_POSTGRES_D0",
                    "static_template": False,
                    "server_now_epoch": now_epoch,
                    "principal_id": auth.principal_id,
                    "project_id": project_id,
                    "agent_instances": instances,
                    "runtime_runs": runs,
                    "freshness": "CURRENT" if instances else "UNKNOWN",
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.get("/finance")
def get_live_finance_studio(
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E07-16: Authoritative PG budget ledger (limit/reserved/settled/released/UNKNOWN & freshness; spend_allowed=False)."""
    bad = _reject_client_clock(request)
    if bad is not None:
        return bad
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    now_epoch = _server_now_epoch()
    conn = _open_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth = authorize_human_action_for_write(
                cur, scope=scope, credential=x_session_credential,
                project_id=project_id, action="READ", now_epoch=now_epoch, expected_issuer_ref=expected_issuer_ref,
            )
            cur.execute(
                "SELECT limit_micro_usd, reserved_micro_usd, settled_micro_usd, active_runs, max_concurrent_runs "
                "FROM execution_candidate.budget_ledgers "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            row = cur.fetchone()
            cur.execute(
                "SELECT COALESCE(SUM(reserved_micro_usd), 0), COALESCE(SUM(settled_micro_usd), 0) "
                "FROM execution_candidate.agent_runs "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
                "  AND state IN ('COMPLETED', 'FAILED', 'CANCELLED')",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
            )
            term_res, term_set = cur.fetchone()
            conn.rollback()
            if row is None:
                return JSONResponse(
                    {
                        "outcome": "LIVE_FINANCE_UNKNOWN_HOLD",
                        "decision": "HOLD",
                        "source_kind": "LIVE_POSTGRES_D0",
                        "server_now_epoch": now_epoch,
                        "principal_id": auth.principal_id,
                        "project_id": project_id,
                        "freshness": "UNKNOWN",
                        "ledger": None,
                        "spend_allowed": False,
                        "charge_allowed": False,
                    },
                    status_code=200,
                    headers=_NO_STORE,
                )
            limit_u, res_u, set_u, active_r, max_r = (int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]))
            released_u = max(0, int(term_res) - int(term_set))
            avail_u = max(0, limit_u - res_u - set_u)
            return JSONResponse(
                {
                    "outcome": "LIVE_FINANCE_STUDIO_HOLD",
                    "decision": "HOLD",
                    "source_kind": "LIVE_POSTGRES_D0",
                    "server_now_epoch": now_epoch,
                    "principal_id": auth.principal_id,
                    "project_id": project_id,
                    "freshness": "CURRENT",
                    "ledger": {
                        "limit_micro_usd": limit_u,
                        "reserved_micro_usd": res_u,
                        "settled_micro_usd": set_u,
                        "released_micro_usd": released_u,
                        "available_micro_usd": avail_u,
                        "active_runs": active_r,
                        "max_concurrent_runs": max_r,
                        "currency": "USD",
                    },
                    "spend_allowed": False,
                    "charge_allowed": False,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()
