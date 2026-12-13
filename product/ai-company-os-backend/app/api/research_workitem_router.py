"""FastAPI HTTP router binding existing CEO WorkItem, T02 IAM/ORG, T03/T04, E01-E10, Model/Skill/Memory & QA/IV stores.

Isolated D0 / DEV PostgreSQL runtime only:
  - Requires AICOS_D0_RESEARCH_PG_DSN pointing to loopback (127.0.0.1 / ::1) or local Unix socket.
  - Enforces non-superuser direct-login RLS via verify_t03_rls_context on every operation.
  - Preserves fail-closed HOLD boundaries: spend_allowed=False, dispatch_allowed=False,
    retrieval_allowed=False, release_allowed=False, protected_commit_ratified=False.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import JSONResponse

from app.api.ceo_workitem_service import ceo_get_workitem_same_id, ceo_post_workitem
from app.api.postgres_e05_e08_projection_qa_service import (
    read_authorized_ceo_office_projection,
    record_review_verdict,
    record_skill_memory_binding,
)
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
    verify_approved_plan_current,
)
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    authorize_human_action_for_write,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
)

router = APIRouter(prefix="/api/v1/research", tags=["research-d0"])
_NO_STORE = {"Cache-Control": "no-store"}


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
    if host not in ("127.0.0.1", "::1") and not host.startswith("/"):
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


@router.post("/workitems")
def create_research_workitem(
    body: dict[str, Any],
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E01/E02/E06/T02/T03/T05: Authorize HUMAN session, verify current plan & binding, persist WorkItem atomically."""
    scope = _scope_from_dict(body)
    now_epoch = int(body.get("now_epoch", int(time.time())))
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    if not expected_issuer_ref:
        return JSONResponse({"outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)

    conn = _open_research_pg_conn()
    try:
        # Pre-check approved plan currency and ScopeBinding non-revocation under RLS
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
            if body.get("plan_ref") and body.get("plan_revision"):
                verify_approved_plan_current(
                    cur,
                    scope=scope,
                    project_id=str(body["project_id"]),
                    plan_ref=str(body["plan_ref"]),
                    plan_revision=str(body["plan_revision"]),
                )
            if body.get("binding_revision_sha256"):
                assert_scope_binding_not_revoked(
                    cur,
                    scope=scope,
                    project_id=str(body["project_id"]),
                    binding_revision=str(body["binding_revision_sha256"]),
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
        conn.rollback()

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
            return JSONResponse({"outcome": "REJECTED", "reason": f"T03_CMD_INVALID:{exc}"}, status_code=422, headers=_NO_STORE)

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
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    now_epoch: int | None = Query(None),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """T05 (E06-04/E06-11): Authorized same-ID WorkItem readback with freshness check."""
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    ts = int(now_epoch) if now_epoch is not None else int(time.time())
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
    """E02-13 + E03 + E04 + E05 + E09 + E02-14: Authorized isolated D0 RESEARCH execution & durable result anchor.

    No external paid LLM call is performed (spend_allowed=False, dispatch_allowed=False, retrieval_allowed=False, release_allowed=False).
    """
    scope = _scope_from_dict(body)
    now_epoch = int(body.get("now_epoch", int(time.time())))
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    conn = _open_research_pg_conn()
    try:
        cur = conn.cursor()
        try:
            authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=project_id,
                action="CREATE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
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
            est_cost = int(body.get("estimated_micro_usd", 500))
            actual_cost = int(body.get("actual_micro_usd", 350))
            run_id = str(body.get("run_id", f"run-{workitem_id}-1"))
            lease_token = str(body.get("lease_token", f"lease-{run_id}"))
            model_profile_ref = str(body.get("model_profile_ref", "research-d0-pinned"))
            provenance_digest = str(body.get("provenance_digest") or _sha256_json(["prov", workitem_id, task_id, model_profile_ref]))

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
                policy_digest=str(body.get("policy_digest") or _sha256_json(["skill-pol", workitem_id])),
                memory_snapshot_digest=str(body.get("memory_snapshot_digest") or _sha256_json(["mem-snap", workitem_id])),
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

            result_summary = str(body.get("result_summary", f"D0 RESEARCH synthesis artifact for {workitem_id}"))
            result_digest = str(body.get("result_digest") or _sha256_json(["result", workitem_id, run_id, result_summary]))
            evidence_digest = str(body.get("evidence_digest") or _sha256_json(["evidence", workitem_id, run_id, provenance_digest]))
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
                    "spend_allowed": False,
                    "dispatch_allowed": False,
                    "retrieval_allowed": False,
                    "release_allowed": False,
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
    """E08: Record QA / IV / H01 verdict enforcing stage ordering and separation of duties."""
    scope = _scope_from_dict(body)
    now_epoch = int(body.get("now_epoch", int(time.time())))
    expected_issuer_ref = str(body.get("expected_issuer_ref", ""))
    project_id = str(body.get("project_id", ""))
    conn = _open_research_pg_conn()
    try:
        cur = conn.cursor()
        try:
            authorize_human_action_for_write(
                cur,
                scope=scope,
                credential=x_session_credential,
                project_id=project_id,
                action="CREATE",
                now_epoch=now_epoch,
                expected_issuer_ref=expected_issuer_ref,
            )
            verdict_rec = record_review_verdict(
                cur,
                scope=scope,
                workitem_id=workitem_id,
                result_id=str(body["result_id"]),
                review_stage=str(body["review_stage"]),
                reviewer_principal_id=str(body["reviewer_principal_id"]),
                verdict=str(body["verdict"]),
                provenance_digest=str(body.get("provenance_digest") or _sha256_json(["verdict", workitem_id, body["review_stage"], body["verdict"]])),
            )
            conn.commit()
            return JSONResponse(verdict_rec, status_code=201, headers=_NO_STORE)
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
    tenant_id: str = Query(...),
    company_id: str = Query(...),
    environment_id: str = Query("d0"),
    project_id: str = Query(...),
    expected_issuer_ref: str = Query(...),
    now_epoch: int | None = Query(None),
    x_session_credential: str = Header(..., alias="X-Session-Credential"),
) -> JSONResponse:
    """E06/E07: Authorized same-ID 9-section CEO/Office projection readback."""
    scope = T03Scope(tenant_id=tenant_id, company_id=company_id, environment_id=environment_id)
    ts = int(now_epoch) if now_epoch is not None else int(time.time())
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
