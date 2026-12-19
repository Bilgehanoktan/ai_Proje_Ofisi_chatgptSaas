"""FastAPI HTTP router binding existing CEO WorkItem, T02 IAM/ORG, T03/T04, E01-E10, Model Gateway, Skill/Memory & QA/IV stores.

Isolated D0 / DEV PostgreSQL runtime only:
  - Requires AICOS_D0_RESEARCH_PG_DSN pointing to loopback (127.0.0.1 / ::1) or local Unix socket.
  - Enforces non-superuser direct-login RLS via verify_t03_rls_context on every operation.
  - P0-1: Server-controlled wall clock only (client-supplied now_epoch is rejected with 422).
  - P0-2: Reviewer identity derived exclusively from verified T02 server session (client reviewer_principal_id rejected with 422).
  - P0-3: Stage-specific role authorization for QA / IV / H01 verdicts (CREATE permission is NOT sufficient).
  - P0-4 & P0-5: Execution output and micro-USD cost are produced by server-side Model Gateway (sample_adapter + cost_estimator),
    never accepted from client payloads.
  - Preserves fail-closed HOLD boundaries: spend_allowed=False, dispatch_allowed=False,
    retrieval_allowed=False, release_allowed=False, protected_commit_ratified=False.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.api.ceo_workitem_service import ceo_get_workitem_same_id, ceo_post_workitem
from app.api.postgres_e05_e08_projection_qa_service import (
    read_authorized_ceo_office_projection,
    record_review_verdict,
    record_skill_memory_binding,
)
from app.core.runtime_preview import SYNTHETIC_ENV, SYNTHETIC_TENANT, Scope as LifecycleScope
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import (
    list_ready_tasks,
    register_dag_task,
    reserve_budget_and_admit_agent_run,
    settle_agent_run_terminal,
    transition_agent_run_running,
)
from app.core.transaction.postgres_e01_e02_e10_domain_store import (
    assert_scope_binding_not_revoked,
    consume_outbox_event_ordered,
    persist_workitem_result_with_terminal_anchor,
    revoke_scope_binding_atomic,
    verify_and_lock_scope_binding_for_write,
    verify_approved_plan_current,
)
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    authorize_agent_action_for_write,
    authorize_human_action_for_write,
    credential_digest,
    verify_db_clock_session_before_commit,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
    verify_t03_rls_context,
)
from app.engines.model_gateway.cost_estimator import CostProfile, cost_digest, estimate_cost
from app.engines.model_gateway.registry import AdapterPin
from app.engines.model_gateway.sample_adapter import sample_model

router = APIRouter(prefix="/api/v1/research", tags=["research-d0"])
_NO_STORE = {"Cache-Control": "no-store"}

_STAGE_ALLOWED_ROLES: dict[str, tuple[str, ...]] = {
    "QA": ("QA_REVIEWER",),
    "IV": ("IV_REVIEWER",),
    "H01": ("H01_OWNER", "CEO"),
}

_SCOPE_BINDING_REVOKE_ROLES: tuple[str, ...] = ("CEO", "H01_OWNER", "ORG_ADMIN")

_FORBIDDEN_EXECUTE_CLIENT_FIELDS = (
    "now_epoch",
    "estimated_micro_usd",
    "actual_micro_usd",
    "result_summary",
    "result_digest",
    "evidence_digest",
)


def _server_now_epoch() -> int:
    """P0-1: Authoritative server-side wall clock (never client-supplied)."""
    return int(time.time())


def _open_research_pg_conn(dsn_override: str | None = None) -> Any:
    """Open an isolated local/loopback PostgreSQL connection; fail closed if unconfigured or unsafe."""
    dsn = dsn_override if dsn_override is not None else os.environ.get("AICOS_D0_RESEARCH_PG_DSN", "").strip()
    if not dsn:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "RESEARCH_PG_NOT_CONFIGURED_HOLD"})
    try:
        import psycopg  # type: ignore
        from psycopg.conninfo import conninfo_to_dict  # type: ignore
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "PSYCOPG_UNAVAILABLE_HOLD"}) from exc

    info = conninfo_to_dict(dsn)
    host = info.get("host", "")
    if info.get("hostaddr") or info.get("service"):
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "RESEARCH_PG_UNSAFE_DSN_HOLD"})
    allowed_hosts = {"127.0.0.1", "::1"}
    if os.environ.get("AICOS_DOCKER_INTERNAL_PG") == "1":
        allowed_hosts.add("postgres")
    if host not in allowed_hosts and not host.startswith("/"):
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "RESEARCH_PG_LOCAL_ONLY_HOLD"})
    try:
        return psycopg.connect(dsn, autocommit=False, connect_timeout=3)
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"outcome": "HOLD", "reason": "RESEARCH_PG_CONNECT_HOLD"}) from exc


def _scope_from_dict(body: dict[str, Any]) -> T03Scope:
    try:
        return T03Scope(
            tenant_id=body["tenant_id"],
            company_id=body["company_id"],
            environment_id=body.get("environment_id", "d0"),
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail={"outcome": "REJECTED", "reason": f"INVALID_SCOPE:{exc}"}) from exc


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _invoke_model_gateway_d0(
    *,
    scope: T03Scope,
    workitem_id: str,
    task_id: str,
    run_id: str,
    agent_instance_id: str,
    principal_id: str,
    plan_revision: str,
    prompt_digest: str,
) -> dict[str, Any]:
    """P0-4 & P0-5: Execute existing Model Gateway (sample_adapter + cost_estimator) and compute server-measured cost/output.

    Preserves D0 fail-closed egress/spend boundaries: provider_called=False, spend_allowed=False, dispatch_allowed=False.
    """
    norm_plan_rev = (
        plan_revision
        if isinstance(plan_revision, str) and plan_revision.startswith("sha256:") and len(plan_revision) == 71
        else _sha256_json(["plan", plan_revision])
    )
    lc_scope = LifecycleScope(
        tenant_id=SYNTHETIC_TENANT,
        company_id="synthetic-company",
        environment_id=SYNTHETIC_ENV,
        plan_revision=norm_plan_rev,
        task_id=task_id,
        run_id=run_id if run_id.startswith("demo-") else f"demo-{run_id}",
        agent_instance_id=agent_instance_id if agent_instance_id.startswith("demo-") else f"demo-{agent_instance_id}",
        principal_id=principal_id if principal_id.startswith("demo-") else f"demo-{principal_id}",
    )
    primary_digest = hashlib.sha256(f"{scope.tenant_id}:demo-model:v1".encode("utf-8")).hexdigest()
    alt_digest = hashlib.sha256(f"{scope.tenant_id}:demo-fallback:v1".encode("utf-8")).hexdigest()
    primary = AdapterPin(
        scope=lc_scope,
        adapter_id="demo-model",
        revision="v1",
        adapter_digest=primary_digest,
        capabilities=("demo-tool",),
        effect_ceiling=(),
        enabled=False,
    )
    alternate = AdapterPin(
        scope=lc_scope,
        adapter_id="demo-fallback",
        revision="v1",
        adapter_digest=alt_digest,
        capabilities=("demo-tool",),
        effect_ceiling=(),
        enabled=False,
    )
    registry = (primary, alternate)
    gw_out = sample_model(primary, alternate, registry)
    if gw_out.output is None or gw_out.provider_called or gw_out.spend_allowed or gw_out.dispatch_allowed:
        raise T03StoreError(f"MODEL_GATEWAY_HOLD:{gw_out.reason}")

    # Deterministic server-side token measurement & existing CostProfile / estimate_cost calculation
    profile_hex = hashlib.sha256(f"{scope.tenant_id}:{workitem_id}:demo-model".encode("utf-8")).hexdigest()
    cost_profile = CostProfile(
        profile_digest=profile_hex,
        reference="d0-research-cost-v1",
        currency="USD",
        token_unit=100,
        input_minor=150,
        output_minor=200,
        fixed_minor=50,
    )
    c_digest = cost_digest(cost_profile)
    # Estimate upper bound for budget reservation before run, then measure actual output tokens after gateway call
    est_in_tokens = max(100, len(prompt_digest) * 2)
    est_out_tokens = 150
    est = estimate_cost(
        cost_profile, c_digest, profile_hex, "d0-research-cost-v1", "USD", est_in_tokens, est_out_tokens
    )
    if est.estimated_minor is None or est.spend_allowed:
        raise T03StoreError(f"MODEL_GATEWAY_COST_EST_HOLD:{est.reason}")

    actual_in_tokens = max(64, len(prompt_digest))
    actual_out_tokens = max(16, len(gw_out.output.encode("utf-8")))
    act = estimate_cost(
        cost_profile, c_digest, profile_hex, "d0-research-cost-v1", "USD", actual_in_tokens, actual_out_tokens
    )
    if act.estimated_minor is None or act.spend_allowed:
        raise T03StoreError(f"MODEL_GATEWAY_COST_ACT_HOLD:{act.reason}")

    estimated_micro_usd = int(est.estimated_minor)
    actual_micro_usd = min(int(act.estimated_minor), estimated_micro_usd)
    result_text = f"[{gw_out.reason}] {gw_out.output} (wi={workitem_id}, task={task_id})"
    return {
        "adapter_id": primary.adapter_id,
        "fallback_adapter_id": alternate.adapter_id,
        "gateway_reason": gw_out.reason,
        "output": result_text,
        "input_tokens": actual_in_tokens,
        "output_tokens": actual_out_tokens,
        "estimated_micro_usd": estimated_micro_usd,
        "actual_micro_usd": actual_micro_usd,
        "currency": cost_profile.currency,
        "cost_profile_digest": f"sha256:{c_digest}",
        "provider_called": gw_out.provider_called,
        "spend_allowed": gw_out.spend_allowed,
        "dispatch_allowed": gw_out.dispatch_allowed,
        "is_real_model_call": False,
        "is_synthetic_output": True,
        "real_provider_gate": "HOLD_NO_SPEND_AUTHORITY",
    }


@router.get("/session/context")
def get_research_session_context(
    request: Request,
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """P1-1: Resolve real server-verified T02 session, company, project memberships, and workitems (no client sample IDs)."""
    if "now_epoch" in request.query_params:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    now_epoch = _server_now_epoch()
    try:
        cred_sha = credential_digest(x_session_credential)
    except Exception:
        return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

    conn = _open_research_pg_conn()
    try:
        cur = conn.cursor()
        try:
            verify_t03_rls_context(cur)
            cur.execute(
                "SELECT s.tenant_id, s.company_id, s.environment_id, s.session_id, "
                "s.principal_id, s.principal_kind, s.issuer_ref, s.issued_at_epoch, "
                "s.expires_at_epoch, s.authz_revision, s.revoked, i.status "
                "FROM t02_iam_org_candidate.iam_sessions s "
                "JOIN t02_iam_org_candidate.issuer_roots i "
                "  ON i.tenant_id = s.tenant_id AND i.company_id = s.company_id "
                " AND i.environment_id = s.environment_id AND i.issuer_ref = s.issuer_ref "
                "WHERE s.credential_sha256 = %s",
                (cred_sha,),
            )
            row = cur.fetchone()
            if row is None:
                return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
            (
                tenant_id, company_id, environment_id, session_id,
                principal_id, principal_kind, issuer_ref, issued_at_epoch,
                expires_at_epoch, authz_revision, revoked, issuer_status,
            ) = row
            if (
                principal_kind != "HUMAN"
                or revoked is not False
                or issuer_status != "ACTIVE"
                or not (int(issued_at_epoch) <= now_epoch < int(expires_at_epoch))
            ):
                return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

            cur.execute(
                "SELECT 1 FROM t02_iam_org_candidate.iam_revocations "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND session_id = %s",
                (tenant_id, company_id, environment_id, session_id),
            )
            if cur.fetchone() is not None:
                return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

            cur.execute(
                "SELECT m.project_id, m.role_name, m.can_create_workitem, m.can_read_workitem, "
                "u.department_name, u.team_name "
                "FROM t02_iam_org_candidate.org_memberships m "
                "JOIN t02_iam_org_candidate.org_units u "
                "  ON u.tenant_id = m.tenant_id AND u.company_id = m.company_id "
                " AND u.environment_id = m.environment_id AND u.unit_id = m.unit_id "
                "WHERE m.tenant_id = %s AND m.company_id = %s AND m.environment_id = %s "
                "  AND m.principal_id = %s AND m.active = TRUE AND u.status = 'ACTIVE' "
                "ORDER BY m.project_id",
                (tenant_id, company_id, environment_id, principal_id),
            )
            memberships = [
                {
                    "project_id": r[0],
                    "role_name": r[1],
                    "can_create_workitem": bool(r[2]),
                    "can_read_workitem": bool(r[3]),
                    "department": r[4],
                    "team": r[5],
                }
                for r in cur.fetchall()
            ]
            project_ids = [m["project_id"] for m in memberships if m["can_read_workitem"]]
            workitems: list[dict[str, Any]] = []
            if project_ids:
                cur.execute(
                    "SELECT project_id, workitem_id, worktype_id, worktype_version, state "
                    "FROM t03_a1_candidate.workitem_heads "
                    "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                    "  AND project_id = ANY(%s) "
                    "ORDER BY workitem_id",
                    (tenant_id, company_id, environment_id, project_ids),
                )
                workitems = [
                    {
                        "project_id": r[0],
                        "workitem_id": r[1],
                        "worktype_id": r[2],
                        "worktype_version": r[3],
                        "state": r[4],
                    }
                    for r in cur.fetchall()
                ]
            conn.rollback()
            return JSONResponse(
                {
                    "outcome": "SESSION_CONTEXT_VERIFIED",
                    "decision": "HOLD",
                    "server_now_epoch": now_epoch,
                    "tenant_id": tenant_id,
                    "company_id": company_id,
                    "environment_id": environment_id,
                    "issuer_ref": issuer_ref,
                    "session_id": session_id,
                    "principal_id": principal_id,
                    "authz_revision": f"authz-v{int(authz_revision)}",
                    "memberships": memberships,
                    "workitems": workitems,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        finally:
            cur.close()
    finally:
        conn.close()


@router.post("/workitems")
def create_research_workitem(
    body: dict[str, Any],
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E01/E02/E06/T02/T03/T05: Authorize HUMAN session with server clock, verify plan & binding, persist WorkItem."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    if "binding_revision_sha256" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_BINDING_PIN_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    scope = _scope_from_dict(body)
    now_epoch = _server_now_epoch()
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    if not expected_issuer_ref:
        return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

    conn = _open_research_pg_conn()
    try:
        if getattr(conn, "autocommit", None) is not False:
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        cur = conn.cursor()
        try:
            auth_ctx = authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=str(body.get("project_id", "")),
                action="CREATE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            # Required plan validation is part of the same transaction as T03 persistence.
            verify_approved_plan_current(
                cur,
                scope=scope,
                project_id=body.get("project_id"),
                plan_ref=body.get("plan_ref"),
                plan_revision=body.get("plan_revision"),
                lock_for_write=True,
            )
            # Required server-owned ScopeBinding lock (FOR SHARE) + revocation check in same transaction.
            verify_and_lock_scope_binding_for_write(
                cur,
                scope=scope,
                project_id=body.get("project_id"),
                worktype_id=body.get("worktype_id", "RESEARCH"),
                worktype_version=body.get("worktype_version"),
                binding_revision=body.get("binding_revision"),
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        except T03StoreConflictError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
        except T03StoreError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
        finally:
            cur.close()
        # Keep the T02 and approved-plan locks until CEO/T03 completes this transaction.
        # Closing a cursor does not release PostgreSQL transaction locks.

        try:
            cmd = T03WorkItemPersistCommand(
                scope=scope,
                project_id=body["project_id"],
                workitem_id=body["workitem_id"],
                project_revision_no=int(body["project_revision_no"]),
                project_revision_ref=body["project_revision_ref"],
                worktype_id=body.get("worktype_id", "RESEARCH"),
                worktype_version=body["worktype_version"],
                binding_revision=body["binding_revision"],
                publish_ref=body["publish_ref"],
                entitlement_ref=body["entitlement_ref"],
                issuer_ref=auth_ctx.issuer_ref,
                authz_revision=auth_ctx.authz_revision,
                policy_epoch=int(body.get("policy_epoch", 1)),
                witness_epoch=int(body.get("witness_epoch", 1)),
                plan_ref=body["plan_ref"],
                plan_revision=body["plan_revision"],
                workowner_ref=body["workowner_ref"],
                creation_anchor=body.get("creation_anchor") or _sha256_json(["anchor", body["workitem_id"], body["plan_revision"]]),
                request_digest=body.get("request_digest") or _sha256_json(["req", body["workitem_id"], body["idempotency_key"]]),
                idempotency_key=body["idempotency_key"],
                requester_principal_id=auth_ctx.principal_id,
                iam_session_id=auth_ctx.session_id,
                org_membership_digest=auth_ctx.org_membership_digest,
                event_id=body["event_id"],
                event_type=body.get("event_type", "WORKITEM_CREATED_HOLD"),
                payload_digest=body.get("payload_digest") or _sha256_json(body.get("research_prompt", "")),
                fence_digest=body.get("fence_digest") or _sha256_json(["fence", auth_ctx.session_id, auth_ctx.authz_revision]),
                tx_id=body["tx_id"],
                audit_digest=body.get("audit_digest") or _sha256_json(["audit", body["tx_id"], body["workitem_id"]]),
            )
        except Exception as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": f"T03_CMD_INVALID:{exc}"}, status_code=422, headers=_NO_STORE)

        # Refresh server time after validation; this is D0, not strict COMMIT expiry.
        now_epoch = _server_now_epoch()
        resp = ceo_post_workitem(
            conn,
            scope=scope,
            credential=x_session_credential,
            now_epoch=now_epoch,
            expected_issuer_ref=expected_issuer_ref,
            command=cmd,
        )
        return JSONResponse(
            {
                "outcome": resp.outcome,
                "reason": resp.reason,
                "server_now_epoch": now_epoch,
                "workitem_id": resp.workitem_id,
                "event_id": resp.event_id,
                "version": resp.version,
                "project_revision_no": resp.project_revision_no,
                "idempotent_replay": resp.idempotent_replay,
                "committed": resp.committed,
                "decision": resp.decision,
                "dispatch_allowed": resp.dispatch_allowed,
                "protected_commit_ratified": resp.protected_commit_ratified,
            },
            status_code=resp.status_code,
            headers=_NO_STORE,
        )
    finally:
        conn.close()


@router.get("/workitems/{workitem_id}")
def get_research_workitem(
    workitem_id: str,
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """T05 (E06-04/E06-11): Authorized same-ID WorkItem readback with server clock."""
    if "now_epoch" in request.query_params:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    ts = _server_now_epoch()
    conn = _open_research_pg_conn()
    try:
        resp = ceo_get_workitem_same_id(
            conn,
            scope=scope,
            credential=x_session_credential,
            now_epoch=ts,
            expected_issuer_ref=expected_issuer_ref,
            project_id=project_id,
            workitem_id=workitem_id,
        )
        return JSONResponse(
            {
                "outcome": resp.outcome,
                "reason": resp.reason,
                "server_now_epoch": ts,
                "workitem_id": resp.workitem_id,
                "project_id": resp.project_id,
                "project_revision_no": resp.project_revision_no,
                "current_project_revision_no": resp.current_project_revision_no,
                "freshness": resp.freshness,
                "worktype_id": resp.worktype_id,
                "worktype_version": resp.worktype_version,
                "binding_revision": resp.binding_revision,
                "requester_principal_id": resp.requester_principal_id,
                "latest_event_id": resp.latest_event_id,
                "outbox_dispatched": resp.outbox_dispatched,
                "decision": resp.decision,
                "dispatch_allowed": resp.dispatch_allowed,
            },
            status_code=resp.status_code,
            headers=_NO_STORE,
        )
    finally:
        conn.close()


@router.post("/workitems/{workitem_id}/execute")
def execute_research_workitem_d0(
    workitem_id: str,
    body: dict[str, Any],
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E02-13 + E03 + E04 + E05 + E09 + E02-14: Server-measured Model Gateway execution & durable result anchor.

    P0-1: Server clock only.
    P0-4 & P0-5: Result output and micro-USD cost come exclusively from Model Gateway (sample_adapter + cost_estimator);
    client-supplied cost or result fields are rejected with 422.
    """
    for forbidden in _FORBIDDEN_EXECUTE_CLIENT_FIELDS:
        if forbidden in body:
            reason = "CLIENT_CLOCK_FORBIDDEN" if forbidden == "now_epoch" else f"CLIENT_RUNTIME_FIELD_FORBIDDEN:{forbidden}"
            return JSONResponse({"outcome": "REJECTED", "reason": reason}, status_code=422, headers=_NO_STORE)

    scope = _scope_from_dict(body)
    now_epoch = _server_now_epoch()
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    conn = _open_research_pg_conn()
    try:
        cur = conn.cursor()
        try:
            auth_ctx = authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=project_id,
                action="CREATE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )

            # Read stored payload_digest and plan_revision from DB for server-side Model Gateway measurement
            cur.execute(
                "SELECT e.payload_digest, w.plan_revision "
                "FROM t03_a1_candidate.workitem_events e "
                "JOIN t03_a1_candidate.workitem_heads w "
                "  ON w.tenant_id = e.tenant_id AND w.company_id = e.company_id "
                " AND w.environment_id = e.environment_id AND w.project_id = e.project_id "
                " AND w.workitem_id = e.workitem_id "
                "WHERE e.tenant_id = %s AND e.company_id = %s AND e.environment_id = %s "
                "  AND e.project_id = %s AND e.workitem_id = %s AND e.event_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, str(body["event_id"])),
            )
            ev_row = cur.fetchone()
            if ev_row is None:
                raise T03StoreError("WORKITEM_EVENT_NOT_FOUND")
            stored_payload_digest = str(ev_row[0])
            stored_plan_revision = str(ev_row[1])

            ob = consume_outbox_event_ordered(
                cur,
                scope=scope,
                consumer_id=str(body.get("consumer_id", "research-orchestrator")),
                workitem_id=workitem_id,
                event_id=str(body["event_id"]),
                event_seq=int(body.get("event_seq", 1)),
            )

            task_id = str(body.get("task_id", "research-task-1"))
            run_id = str(body.get("run_id", f"run-{workitem_id}-1"))
            lease_token = str(body.get("lease_token", f"lease-{run_id}"))
            agent_instance_id = str(body.get("agent_instance_id", "inst-1"))

            # P0-4 & P0-5: Invoke existing Model Gateway & cost estimator on the server
            gw = _invoke_model_gateway_d0(
                scope=scope,
                workitem_id=workitem_id,
                task_id=task_id,
                run_id=run_id,
                agent_instance_id=agent_instance_id,
                principal_id=auth_ctx.principal_id,
                plan_revision=stored_plan_revision,
                prompt_digest=stored_payload_digest,
            )
            model_profile_ref = gw["adapter_id"]
            est_cost = int(gw["estimated_micro_usd"])
            actual_cost = int(gw["actual_micro_usd"])
            provenance_digest = _sha256_json(
                ["prov", workitem_id, task_id, model_profile_ref, gw["cost_profile_digest"], stored_payload_digest]
            )

            register_dag_task(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                task_id=task_id,
                predecessor_task_id=body.get("predecessor_task_id"),
                required_role=str(body.get("required_role", "researcher")),
                estimated_micro_usd=est_cost,
            )
            ready = list_ready_tasks(cur, scope=scope, workitem_id=workitem_id)
            adm = reserve_budget_and_admit_agent_run(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                task_id=task_id,
                run_id=run_id,
                agent_instance_id=str(body.get("agent_instance_id", "inst-1")),
                lease_token=lease_token,
                model_profile_ref=model_profile_ref,
                provenance_digest=provenance_digest,
            )
            running = transition_agent_run_running(
                cur, scope=scope, run_id=run_id, lease_token=lease_token, expected_fence_epoch=1,
            )
            sm = record_skill_memory_binding(
                cur,
                scope=scope,
                workitem_id=workitem_id,
                run_id=run_id,
                skill_ref=str(body.get("skill_ref", "skill-research-synthesis")),
                policy_digest=_sha256_json(["skill-pol", workitem_id, model_profile_ref]),
                memory_snapshot_digest=_sha256_json(["mem-snap", workitem_id, stored_payload_digest]),
            )
            settled = settle_agent_run_terminal(
                cur,
                scope=scope,
                run_id=run_id,
                lease_token=lease_token,
                terminal_state="COMPLETED",
                actual_micro_usd=actual_cost,
                expected_fence_epoch=1,
            )

            result_digest = _sha256_json(["result", workitem_id, run_id, gw["output"], gw["cost_profile_digest"]])
            evidence_digest = _sha256_json(["evidence", workitem_id, run_id, provenance_digest, actual_cost])
            result_rec = persist_workitem_result_with_terminal_anchor(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                result_id=str(body.get("result_id", f"res-{workitem_id}-1")),
                result_digest=result_digest,
                evidence_digest=evidence_digest,
            )
            conn.commit()
            return JSONResponse(
                {
                    "outcome": "EXECUTED_D0_PENDING_QA",
                    "decision": "HOLD",
                    "server_now_epoch": now_epoch,
                    "spend_allowed": False,
                    "dispatch_allowed": False,
                    "retrieval_allowed": False,
                    "release_allowed": False,
                    "model_gateway": gw,
                    "outbox": ob,
                    "ready_tasks_before": ready,
                    "admission": adm,
                    "running": running,
                    "skill_memory": sm,
                    "settlement": settled,
                    "result": result_rec,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        except T03StoreConflictError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
        except T03StoreError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.post("/workitems/{workitem_id}/execute/agent")
def execute_research_workitem_agent_authorized(
    workitem_id: str,
    body: dict[str, Any],
    x_agent_session_credential: str = Header(..., alias="X-Agent-Session-Credential"),
) -> JSONResponse:
    """E01-02/E01-05/E01-10/E03/E04/E09: Authorized AGENT-session runtime execution in one DB-clock-fenced D0 transaction.

    Enforces:
      - Strict AGENT session (principal_kind='AGENT', matching registered ACTIVE agent_instance & ORG membership)
      - FOR SHARE lock on approved_plans and server-owned worktype_scope_bindings (rejecting revoked bindings/stale plans)
      - Server-measured Model Gateway (sample_adapter + cost_estimator; spend_allowed=False, is_real_model_call=False)
      - PostgreSQL clock_timestamp() pre-commit session/issuer verification immediately before COMMIT
    """
    for forbidden in _FORBIDDEN_EXECUTE_CLIENT_FIELDS:
        if forbidden in body:
            reason = "CLIENT_CLOCK_FORBIDDEN" if forbidden == "now_epoch" else f"CLIENT_RUNTIME_FIELD_FORBIDDEN:{forbidden}"
            return JSONResponse({"outcome": "REJECTED", "reason": reason}, status_code=422, headers=_NO_STORE)
    if "binding_revision_sha256" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_BINDING_PIN_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    scope = _scope_from_dict(body)
    now_epoch = _server_now_epoch()
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    agent_instance_id = str(body.get("agent_instance_id", ""))
    if not expected_issuer_ref or not agent_instance_id:
        return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

    conn = _open_research_pg_conn()
    try:
        if getattr(conn, "autocommit", None) is not False:
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        cur = conn.cursor()
        try:
            agent_ctx = authorize_agent_action_for_write(
                cur,
                scope=scope,
                credential=x_agent_session_credential,
                project_id=project_id,
                expected_agent_instance_id=agent_instance_id,
                action="EXECUTE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )

            cur.execute(
                "SELECT e.payload_digest, w.plan_ref, w.plan_revision, w.worktype_id, "
                "w.worktype_version, w.binding_revision "
                "FROM t03_a1_candidate.workitem_events e "
                "JOIN t03_a1_candidate.workitem_heads w "
                "  ON w.tenant_id = e.tenant_id AND w.company_id = e.company_id "
                " AND w.environment_id = e.environment_id AND w.project_id = e.project_id "
                " AND w.workitem_id = e.workitem_id "
                "WHERE e.tenant_id = %s AND e.company_id = %s AND e.environment_id = %s "
                "  AND e.project_id = %s AND e.workitem_id = %s AND e.event_id = %s",
                (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, str(body["event_id"])),
            )
            ev_row = cur.fetchone()
            if ev_row is None:
                raise T03StoreError("WORKITEM_EVENT_NOT_FOUND")
            stored_payload_digest, stored_plan_ref, stored_plan_revision, wt_id, wt_ver, bind_rev = ev_row

            # Lock approved plan & server-owned ScopeBinding in the same transaction
            verify_approved_plan_current(
                cur,
                scope=scope,
                project_id=project_id,
                plan_ref=str(stored_plan_ref),
                plan_revision=str(stored_plan_revision),
                lock_for_write=True,
            )
            verify_and_lock_scope_binding_for_write(
                cur,
                scope=scope,
                project_id=project_id,
                worktype_id=str(wt_id),
                worktype_version=str(wt_ver),
                binding_revision=str(bind_rev),
            )

            ob = consume_outbox_event_ordered(
                cur,
                scope=scope,
                consumer_id=str(body.get("consumer_id", "research-orchestrator")),
                workitem_id=workitem_id,
                event_id=str(body["event_id"]),
                event_seq=int(body.get("event_seq", 1)),
            )

            task_id = str(body.get("task_id", "research-task-1"))
            run_id = str(body.get("run_id", f"run-{workitem_id}-1"))
            lease_token = str(body.get("lease_token", f"lease-{run_id}"))

            gw = _invoke_model_gateway_d0(
                scope=scope,
                workitem_id=workitem_id,
                task_id=task_id,
                run_id=run_id,
                agent_instance_id=agent_ctx.agent_instance_id,
                principal_id=agent_ctx.principal_id,
                plan_revision=str(stored_plan_revision),
                prompt_digest=str(stored_payload_digest),
            )
            model_profile_ref = gw["adapter_id"]
            est_cost = int(gw["estimated_micro_usd"])
            actual_cost = int(gw["actual_micro_usd"])
            provenance_digest = _sha256_json(
                [
                    "prov",
                    workitem_id,
                    task_id,
                    agent_ctx.agent_instance_id,
                    agent_ctx.agent_def_id,
                    model_profile_ref,
                    gw["cost_profile_digest"],
                    str(stored_payload_digest),
                ]
            )

            register_dag_task(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                task_id=task_id,
                predecessor_task_id=body.get("predecessor_task_id"),
                required_role=agent_ctx.role_name,
                estimated_micro_usd=est_cost,
            )
            ready = list_ready_tasks(cur, scope=scope, workitem_id=workitem_id)
            adm = reserve_budget_and_admit_agent_run(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                task_id=task_id,
                run_id=run_id,
                agent_instance_id=agent_ctx.agent_instance_id,
                lease_token=lease_token,
                model_profile_ref=model_profile_ref,
                provenance_digest=provenance_digest,
            )
            running = transition_agent_run_running(
                cur, scope=scope, run_id=run_id, lease_token=lease_token, expected_fence_epoch=1,
            )
            sm = record_skill_memory_binding(
                cur,
                scope=scope,
                workitem_id=workitem_id,
                run_id=run_id,
                skill_ref=str(body.get("skill_ref", "skill-research-synthesis")),
                policy_digest=_sha256_json(["skill-pol", workitem_id, model_profile_ref]),
                memory_snapshot_digest=_sha256_json(["mem-snap", workitem_id, str(stored_payload_digest)]),
            )
            settled = settle_agent_run_terminal(
                cur,
                scope=scope,
                run_id=run_id,
                lease_token=lease_token,
                terminal_state="COMPLETED",
                actual_micro_usd=actual_cost,
                expected_fence_epoch=1,
            )

            result_digest = _sha256_json(["result", workitem_id, run_id, gw["output"], gw["cost_profile_digest"]])
            evidence_digest = _sha256_json(["evidence", workitem_id, run_id, provenance_digest, actual_cost])
            result_rec = persist_workitem_result_with_terminal_anchor(
                cur,
                scope=scope,
                project_id=project_id,
                workitem_id=workitem_id,
                result_id=str(body.get("result_id", f"res-{workitem_id}-1")),
                result_digest=result_digest,
                evidence_digest=evidence_digest,
            )
            db_clock = verify_db_clock_session_before_commit(
                cur,
                scope=scope,
                session_id=agent_ctx.session_id,
                expected_authz_revision=int(agent_ctx.authz_revision.removeprefix("authz-v")),
            )
            conn.commit()
            return JSONResponse(
                {
                    "outcome": "AGENT_EXECUTED_D0_PENDING_QA",
                    "decision": "HOLD",
                    "server_now_epoch": now_epoch,
                    "db_clock_epoch": db_clock["db_clock_epoch"],
                    "agent_session_id": agent_ctx.session_id,
                    "agent_principal_id": agent_ctx.principal_id,
                    "agent_instance_id": agent_ctx.agent_instance_id,
                    "agent_def_id": agent_ctx.agent_def_id,
                    "workstation_ref": agent_ctx.workstation_ref,
                    "spend_allowed": False,
                    "dispatch_allowed": False,
                    "retrieval_allowed": False,
                    "release_allowed": False,
                    "protected_commit_ratified": False,
                    "model_gateway": gw,
                    "outbox": ob,
                    "ready_tasks_before": ready,
                    "admission": adm,
                    "running": running,
                    "skill_memory": sm,
                    "settlement": settled,
                    "result": result_rec,
                },
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        except T03StoreConflictError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
        except T03StoreError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.post("/workitems/{workitem_id}/verdicts")
def post_research_verdict(
    workitem_id: str,
    body: dict[str, Any],
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E08: Record QA / IV / H01 verdict enforcing server clock, session-bound reviewer identity, and stage-specific role authz."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    if "reviewer_principal_id" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_REVIEWER_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    review_stage = str(body.get("review_stage", ""))
    allowed_roles = _STAGE_ALLOWED_ROLES.get(review_stage)
    if allowed_roles is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "E08_INVALID_REVIEW_STAGE"}, status_code=422, headers=_NO_STORE)

    scope = _scope_from_dict(body)
    now_epoch = _server_now_epoch()
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    conn = _open_research_pg_conn()
    try:
        cur = conn.cursor()
        try:
            # P0-3: Verify active T02 session & project membership (READ), then enforce stage-specific reviewer role
            auth_ctx = authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=project_id,
                action="READ",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            if auth_ctx.role_name not in allowed_roles:
                conn.rollback()
                return JSONResponse(
                    {
                        "outcome": "DENIED",
                        "reason": "T02_STAGE_AUTHZ_DENIED",
                        "review_stage": review_stage,
                        "role_name": auth_ctx.role_name,
                    },
                    status_code=403,
                    headers=_NO_STORE,
                )

            # P0-2: Reviewer identity is bound exclusively to the verified T02 session principal_id
            verdict_rec = record_review_verdict(
                cur,
                scope=scope,
                workitem_id=workitem_id,
                result_id=str(body["result_id"]),
                review_stage=review_stage,
                reviewer_principal_id=auth_ctx.principal_id,
                verdict=str(body["verdict"]),
                provenance_digest=_sha256_json(
                    ["verdict", workitem_id, review_stage, auth_ctx.principal_id, auth_ctx.session_id, body["verdict"]]
                ),
            )
            conn.commit()
            return JSONResponse(
                {**verdict_rec, "server_now_epoch": now_epoch, "reviewer_role": auth_ctx.role_name},
                status_code=201,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        except T03StoreConflictError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
        except T03StoreError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.post("/scope-bindings/revoke")
def revoke_research_scope_binding(
    body: dict[str, Any],
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E01-10: Revoke server-owned ScopeBinding atomically using verified server session identity."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    if "revoked_by" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_REVOKER_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    if "binding_revision_sha256" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_BINDING_PIN_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    scope = _scope_from_dict(body)
    now_epoch = _server_now_epoch()
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    if not expected_issuer_ref:
        return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

    conn = _open_research_pg_conn()
    try:
        if getattr(conn, "autocommit", None) is not False:
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        cur = conn.cursor()
        try:
            auth_ctx = authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=project_id,
                action="CREATE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            if auth_ctx.role_name not in _SCOPE_BINDING_REVOKE_ROLES:
                conn.rollback()
                return JSONResponse(
                    {"outcome": "DENIED", "reason": "T02_STAGE_AUTHZ_DENIED", "role_name": auth_ctx.role_name},
                    status_code=403,
                    headers=_NO_STORE,
                )
            revoked = revoke_scope_binding_atomic(
                cur,
                scope=scope,
                project_id=project_id,
                worktype_id=body.get("worktype_id", "RESEARCH"),
                worktype_version=body.get("worktype_version"),
                binding_revision=body.get("binding_revision"),
                revoked_by=auth_ctx.principal_id,
                reason_code=body.get("reason_code"),
            )
            conn.commit()
            return JSONResponse(
                {**revoked, "outcome": "SCOPE_BINDING_REVOKED", "server_now_epoch": now_epoch, "decision": "HOLD"},
                status_code=200,
                headers=_NO_STORE,
            )
        except T02AuthzDeniedError:
            conn.rollback()
            return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
        except T03StoreConflictError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
        except T03StoreError as exc:
            conn.rollback()
            return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
        finally:
            cur.close()
    finally:
        conn.close()


@router.get("/workitems/{workitem_id}/projection")
def get_research_ceo_office_projection(
    workitem_id: str,
    request: Request,
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E06/E07: Authorized same-ID 9-section CEO/Office projection readback with server clock."""
    if "now_epoch" in request.query_params:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)

    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    ts = _server_now_epoch()
    conn = _open_research_pg_conn()
    try:
        proj = read_authorized_ceo_office_projection(
            conn,
            scope=scope,
            credential=x_session_credential,
            now_epoch=ts,
            expected_issuer_ref=expected_issuer_ref,
            project_id=project_id,
            workitem_id=workitem_id,
        )
        return JSONResponse(proj, status_code=int(proj.get("status_code", 500)), headers=_NO_STORE)
    finally:
        conn.close()
