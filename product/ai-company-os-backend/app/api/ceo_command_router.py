"""CEO Executive Command, 267-Agent Catalog & CEO-03 Decision Box FastAPI Router.

Exposes:
  - GET  /api/v1/ceo/summary
  - GET  /api/v1/ceo/catalog/agents
  - POST /api/v1/ceo/catalog/recommend
  - POST /api/v1/ceo/catalog/agents/{catalog_id}/hire
  - POST /api/v1/ceo/directives/dispatch
  - GET  /api/v1/ceo/decisions
  - POST /api/v1/ceo/decisions/{decision_id}/resolve
"""
from __future__ import annotations

from dataclasses import asdict
import json
import os
import pathlib
import sys
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.company_session import Session, transactional
from app.engines.skill_engine.local_tool_executor import CanonicalToolGateway, ToolSandboxError

from app.api.multi_floor_office_router import get_world_service
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.ceo_command_engine import CeoCommandService
from app.engines.model_gateway.cmux_adapter import (
    REAL_EXECUTION_MODES,
    cmux_runtime_status,
    normalize_execution_mode,
    resolve_execution_gateway,
)
from app.engines.model_gateway.local_adapters import (
    LocalModelGatewayRouter,
    MockModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

from app.api.team_queue_router import router as team_queue_router
from app.api.factory_router import router as factory_router

router = APIRouter(prefix="/api/v1/ceo", tags=["ceo-command-center"])
router.include_router(team_queue_router)
router.include_router(factory_router)
_NO_STORE = {"Cache-Control": "no-store"}

def _default_hired_state_path() -> str | None:
    override = os.environ.get("AICOS_HIRED_AGENTS_STATE_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else val
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return str(repo_root / ".local-runtime" / "hired_agents_state.json")


_CEO_SERVICE = CeoCommandService(world=get_world_service(), state_file_path=_default_hired_state_path())


def get_ceo_service() -> CeoCommandService:
    global _CEO_SERVICE
    if _CEO_SERVICE.world is not get_world_service():
        _CEO_SERVICE = CeoCommandService(world=get_world_service(), state_file_path=_default_hired_state_path())
    return _CEO_SERVICE


def reset_ceo_service_for_tests() -> CeoCommandService:
    global _CEO_SERVICE
    _CEO_SERVICE = CeoCommandService(world=get_world_service(), state_file_path=None)
    return _CEO_SERVICE


def _resolve_ollama_adapter() -> OllamaLocalAdapter:
    raw_url = os.environ.get("AICOS_OLLAMA_URL", "http://127.0.0.1:11434").strip()
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if (
        os.environ.get("AICOS_DOCKER_INTERNAL_OLLAMA") == "1"
        and host == "host.docker.internal"
        and parsed.scheme in ("http", "https")
    ):
        adapter = object.__new__(OllamaLocalAdapter)
        adapter.base_url = raw_url.rstrip("/")
        adapter.micro_usd_per_token = 1
        return adapter
    return OllamaLocalAdapter(base_url=raw_url)


def _err(exc: MultiFloorEngineError) -> JSONResponse:
    return JSONResponse(
        {"outcome": exc.decision, "reason": exc.code, "spend_allowed": False, "external_egress": False},
        status_code=exc.status_code,
        headers=_NO_STORE,
    )


@router.get("/knowledge")
def knowledge(session: Session, q: str = Query(min_length=2, max_length=120)) -> JSONResponse:
    if not session.memory_departments:
        raise HTTPException(403, "MEMORY_RETRIEVAL_HOLD")
    world = session.ceo.world
    store = world.get_knowledge_store()
    hits = store.search_entries(tenant_id=world.tenant_id,
        allowed_departments=session.memory_departments, query=q, retrieval_authorized=True)
    items = [h for h in hits if h["project_id"] == world.project_id][:30]
    return JSONResponse({"items":items}, headers=_NO_STORE)


@router.post("/operations/{action}")
@transactional
def control(session: Session, action: str, body: dict[str, Any]) -> JSONResponse:
    reason = body.get("reason")
    if type(reason) is not str or not 3 <= len(reason.strip()) <= 400:
        raise HTTPException(422, "REASON_REQUIRED")
    if action == "plan":
        if session.ceo.operations_halted:
            raise HTTPException(423, "OPERATIONS_HALTED")
        plan = session.ceo.build_company_operation_plan(
            ceo_goal=reason, projects=[{"project_id":session.ceo.world.project_id,
                                       "objective":reason,"budget_micro_usd":session.max_budget}])
        return JSONResponse(plan,headers=_NO_STORE)
    if action not in {"halt","resume"}:
        raise HTTPException(404, "UNKNOWN_ACTION")
    operation = session.ceo.halt_operations if action=="halt" else session.ceo.resume_operations
    result = operation(ceo_principal_id=session.principal, reason=reason)
    session.ceo.world._write_audit(entity_type="PROJECT", entity_id=session.ceo.world.project_id,
        action=action.upper(), actor_principal_id=session.principal, reason=reason)
    return JSONResponse(result, headers=_NO_STORE)


@router.get("/services")
def services(session: Session, request: Request) -> JSONResponse:
    from datetime import datetime, timezone
    from app.engines.billing.commercial_billing_gate import UsageMeteringLedger, StripeBillingHoldStub
    policy = request.app.state.company_policy
    world = session.ceo.world
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    ledger = UsageMeteringLedger()
    ledger.assign_plan(tenant_id=world.tenant_id, plan_id=policy.plan_id)
    missing_dates = 0
    for run in world.workflow_runs:
        if "completed_at_epoch" not in run:
            missing_dates += 1
            continue
        if datetime.fromtimestamp(run["completed_at_epoch"], timezone.utc).strftime("%Y-%m")==period:
            ledger.record_usage(tenant_id=world.tenant_id, tokens=run["total_tokens"],
                                cost_micro_usd=run["total_estimated_cost_micro_usd"])
    summary = ledger.get_tenant_summary(tenant_id=world.tenant_id,billing_period=period)
    payment = StripeBillingHoldStub().prepare_payment_intent(summary["invoice_draft"])
    gateway = policy.external_gateway
    providers = [] if gateway is None else [
        dict(provider=name, quota=gateway.provider_quotas[name], spent=gateway.provider_spent[name],
             connected=gateway.oauth.is_connected(tenant_id=world.tenant_id,provider=name))
        for name in sorted(gateway.enabled_cloud_providers)]
    metrics = getattr(request.app.state, "company_metrics", None)
    return JSONResponse(dict(period=period,scope="project",plan_id=summary["plan_id"],
        usage=summary["usage"], undated_runs=missing_dates, payment_status=payment["status"],
        charging_allowed=False, providers=providers, event_count=len(metrics.events) if metrics else None,
        alert_count=len(metrics.alerts) if metrics else None), headers=_NO_STORE)


@router.get("/history")
def history(session: Session) -> JSONResponse:
    ceo = session.ceo
    history = ceo.get_directive_history()
    history.update(dags=ceo.world.reload_dag_runs(), workers=list(ceo.world.worker_pool.values()),
                   operations_halted=ceo.operations_halted, plans=ceo.operation_plans,
                   consumed_seq=ceo.world.outbox_consumer_offsets.get("office-ui", 0),
                   usage={"tokens":sum(r["total_tokens"] for r in ceo.world.workflow_runs),
                          "completed":len(ceo.world.workflow_runs)})
    return JSONResponse(history, headers=_NO_STORE)


@router.get("/cmux-status")
def ceo_cmux_status() -> JSONResponse:
    return JSONResponse(cmux_runtime_status(), status_code=200, headers=_NO_STORE)


@router.get("/summary")
def ceo_summary(session: Session) -> JSONResponse:
    summary = {**session.ceo.get_ceo_summary(), "dispatch_limits": session.dispatch_limits}
    return JSONResponse(summary, status_code=200, headers=_NO_STORE)


@router.get("/catalog/agents")
def ceo_catalog_agents(
    session: Session,
    q: str = Query(default="", max_length=200),
    department: str = Query(default="", max_length=64),
    tier: str = Query(default="", max_length=32),
    status: str = Query(default="ALL", max_length=32),
    page: int = Query(default=1, ge=1, le=100),
    page_size: int = Query(default=24, ge=1, le=100),
) -> JSONResponse:
    data = session.ceo.query_catalog(
        query=q,
        department_slug=department,
        tier=tier,
        status_filter=status,
        page=page,
        page_size=page_size,
    )
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.post("/catalog/recommend")
@transactional
def ceo_recommend_specialists(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = str(body.get("directive", "")).strip()
    limit = int(body.get("limit", 6))
    return JSONResponse(session.ceo.recommend_team(directive=directive, limit=limit), status_code=200, headers=_NO_STORE)


@router.post("/catalog/agents/{catalog_id}/hire")
@transactional
def ceo_hire_agent(session: Session, catalog_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    target_floor_id = str(body.get("target_floor_id", "floor-1")).strip() or "floor-1"
    if body.get("approver_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "APPROVER_MISMATCH")
    approver = session.principal
    reason = str(body.get("reason", "ceo_dec22a_admission")).strip() or "ceo_dec22a_admission"
    try:
        res = session.ceo.hire_catalog_agent(
            catalog_id=catalog_id,
            target_floor_id=target_floor_id,
            approver_principal_id=approver,
            reason=reason,
        )
        return JSONResponse(res, status_code=200 if res.get("already_active") else 201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/catalog/hire-department-leads")
@transactional
def ceo_hire_department_leads(session: Session, body: dict[str, Any] | None = None) -> JSONResponse:
    payload = body if isinstance(body, dict) else {}
    if payload.get("approver_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "APPROVER_MISMATCH")
    reason = str(payload.get("reason", "ceo_dec22a_18_department_leads")).strip() or "ceo_dec22a_18_department_leads"
    try:
        res = session.ceo.hire_department_leads(
            approver_principal_id=session.principal,
            reason=reason,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/catalog/hire-all")
@transactional
def ceo_hire_all_catalog(session: Session, body: dict[str, Any] | None = None) -> JSONResponse:
    payload = body if isinstance(body, dict) else {}
    if payload.get("approver_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "APPROVER_MISMATCH")
    reason = str(payload.get("reason", "ceo_dec22a_activate_all_267")).strip() or "ceo_dec22a_activate_all_267"
    try:
        res = session.ceo.hire_all_catalog_agents(
            approver_principal_id=session.principal,
            reason=reason,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


def _sync_operations_meter(stages: list[dict[str, Any]]) -> None:
    try:
        from app.api.ceo_operations_router import record_workflow_usage

        record_workflow_usage(stages)
    except Exception:
        pass


def _sync_archive_on_dispatch(res: dict[str, Any]) -> None:
    try:
        from app.api.ceo_operations_router import archive_directive_report

        rec = res.get("directive_record", {})
        art_id = str(rec.get("revision_of_directive_id") or rec.get("directive_id") or "")
        archive_directive_report(
            artifact_id=art_id,
            title=str(rec.get("directive", "CEO Direktifi")),
            content=str(rec.get("final_report", "")),
            created_by=str(rec.get("model_name", "agent-orchestrator-0")),
        )
    except Exception:
        pass


def _sync_archive_on_approve(decision: dict[str, Any], approver_principal_id: str) -> None:
    try:
        if decision.get("status") != "APPROVED_H01":
            return
        art_id = str(decision.get("artifact_id") or decision.get("directive_id") or "")
        if not art_id:
            return
        from app.api.ceo_operations_router import approve_archived_report

        approve_archived_report(artifact_id=art_id, approver_principal_id=approver_principal_id)
    except Exception:
        pass


@router.get("/directives")
def ceo_list_directives(session: Session, limit: int = Query(default=12, ge=1, le=50)) -> JSONResponse:
    return JSONResponse(session.ceo.list_directives(limit=limit), status_code=200, headers=_NO_STORE)


@router.get("/directives/stream")
def ceo_stream_directives(
    session: Session,
    after_seq: int = Query(default=0, ge=0),
    once: bool = Query(default=True),
) -> StreamingResponse:
    """Server-Sent Events (SSE) stream for live multi-floor wave & critic events."""
    events = session.ceo.get_live_events(after_seq=after_seq, limit=40)
    if not events and after_seq == 0 and session.ceo.directives:
        events = [
            {
                "seq": idx + 1,
                "event_type": "directive_completed",
                "ts_epoch": int(d.get("created_at_epoch", 0) or 0),
                "payload": {
                    "directive_id": d.get("directive_id"),
                    "decision_id": d.get("decision_id"),
                    "total_tokens": d.get("total_tokens", 0),
                    "h01_approval_required": True,
                },
            }
            for idx, d in enumerate(session.ceo.directives[-20:])
        ]

    def _event_gen():
        if not events:
            hb = {"seq": after_seq, "event_type": "heartbeat", "payload": {"status": "LIVE_READY"}}
            yield f"id: {after_seq}\nevent: heartbeat\ndata: {json.dumps(hb, ensure_ascii=False)}\n\n"
        else:
            for ev in events:
                yield (
                    f"id: {ev['seq']}\n"
                    f"event: {ev['event_type']}\n"
                    f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                )
        if not once:
            yield "event: stream_end\ndata: {\"status\": \"snapshot_complete\"}\n\n"

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/directives/simulate")
def ceo_simulate_directive(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = str(body.get("directive", "")).strip()
    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    mode = str(body.get("mode", "ollama")).lower().strip()
    max_tokens = int(body.get("max_output_tokens_per_stage", 192))
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.simulate_directive(
            directive=directive,
            blueprint=blueprint,
            max_output_tokens_per_stage=max_tokens,
            mode=mode,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/directives/dispatch")
@transactional
def ceo_dispatch_directive(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = body.get("directive", "")
    if type(directive) is not str or not directive.strip() or len(directive) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_CEO_DIRECTIVE"}, status_code=422, headers=_NO_STORE)

    priority = str(body.get("priority", "STRATEGIC")).upper().strip()
    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    mode = normalize_execution_mode(str(body.get("mode", "ollama")).lower().strip())
    if mode is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_CMUX_OR_MOCK"}, status_code=422, headers=_NO_STORE)
    requested_model = body.get("model_name")
    quota = int(body.get("concurrent_run_quota", 3))
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    session.check_limits(quota, max_tokens)
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    if type(budget) is not int or not 100 <= budget <= min(500000, session.max_budget):
        raise HTTPException(403, "BUDGET_LIMIT")
    parent = None
    if "revision_of" in body:
        link = body["revision_of"]
        if type(link) is not str or mode not in REAL_EXECUTION_MODES:
            raise HTTPException(422, "INVALID_REVISION")
        parent = session.ceo.decisions.get(link)
        original = next((item for item in session.ceo.directives
                         if item.get("decision_id")==link), None)
        if (not parent or not original or parent["status"]!="REVISION_REQUESTED"
                or parent.get("replacement_id")):
            raise HTTPException(409, "REVISION_NOT_PENDING")
        expected = original["directive"] + " [REWORK: " + (parent.get("rationale") or "") + "]"
        if directive != expected or blueprint != original.get("blueprint") or priority != original.get("priority"):
            raise HTTPException(409, "REVISION_CONTENT_MISMATCH")
    if session.hold:
        return JSONResponse({"outcome": "HOLD", "workitem_id": session.workitem_id,
                             "spend_allowed": False}, status_code=202, headers=_NO_STORE)
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)
    attachments = body.get("attachments")
    if attachments is not None and not isinstance(attachments, list):
        return JSONResponse({"outcome": "REJECTED", "reason": "DOC_ATTACHMENTS_INVALID"}, status_code=422, headers=_NO_STORE)

    try:
        gateway, mode, model_name = resolve_execution_gateway(
            mode,
            model_name=requested_model,
            ollama_factory=_resolve_ollama_adapter,
        )
        res = session.ceo.dispatch_ceo_directive(
            directive=directive.strip(),
            priority=priority,
            total_budget_micro_usd=budget,
            blueprint=blueprint,
            router=gateway,
            model_name=model_name,
            workitem_id=session.workitem_id,
            concurrent_run_quota=quota,
            max_output_tokens_per_stage=max_tokens,
            agent_budget_limit_micro_usd=session.max_agent_budget,
            task_budget_limit_micro_usd=session.max_task_budget,
            attachments=attachments,
        )
        if parent is not None:
            replacement = res["decision_box_item"]["decision_id"]
            if replacement == link:
                raise HTTPException(409, "REVISION_ID_CONFLICT")
            parent["replacement_id"] = replacement
            session.ceo.decisions[replacement]["revision_of"] = link
            res["decision_box_item"]["revision_of"] = link
            res["reworked_from_decision_id"] = link
        if session.report_skills:
            world = session.ceo.world
            report = res["workflow_run"]
            agent_id = "agent-orchestrator-0"
            agent = world.agents[agent_id]
            try:
                stats = CanonicalToolGateway().invoke_with_grant(
                    tenant_id=world.tenant_id, agent_id=agent_id,
                    grant_active=agent.get("grant_active") is True,
                    dec22a_admitted=agent.get("dec22a_admitted") is True,
                    allowed_skills=session.report_skills, tool_name="text_stats",
                    args={"text":report["final_report"]})
            except ToolSandboxError:
                raise HTTPException(403, "REPORT_TOOL_DENIED") from None
            res["report_statistics"] = stats["output"]
            world._write_audit(entity_type="WORKITEM", entity_id=report["workitem_id"],
                               action="REPORT_TOOL", actor_principal_id=agent_id,
                               reason="text_stats", details=stats["audit"])
        _sync_operations_meter(res.get("workflow_run", {}).get("stages", []))
        _sync_archive_on_dispatch(res)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        session.rejected = True
        return _err(exc)


@router.post("/directives/{directive_id}/revise")
@transactional
def ceo_revise_directive(session: Session, directive_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    revision_note = body.get("revision_note", "")
    if type(revision_note) is not str or len(revision_note.strip()) < 3 or len(revision_note) > 1000:
        return JSONResponse({"outcome": "REJECTED", "reason": "CEO_REVISION_NOTE_REQUIRED"}, status_code=422, headers=_NO_STORE)
    mode = normalize_execution_mode(str(body.get("mode", "ollama")).lower().strip())
    if mode is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_CMUX_OR_MOCK"}, status_code=422, headers=_NO_STORE)
    requested_model = body.get("model_name")
    blueprint_raw = body.get("blueprint")
    blueprint = str(blueprint_raw).strip() if isinstance(blueprint_raw, str) and blueprint_raw.strip() else None
    quota = int(body.get("concurrent_run_quota", min(3, session.max_parallel)))
    max_tokens = int(body.get("max_output_tokens_per_stage", min(160, session.max_stage_tokens)))
    session.check_limits(quota, max_tokens)
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    if type(budget) is not int or not 100 <= budget <= min(500000, session.max_budget):
        raise HTTPException(403, "BUDGET_LIMIT")
    if session.hold:
        return JSONResponse(
            {"outcome": "HOLD", "workitem_id": session.workitem_id, "spend_allowed": False},
            status_code=202,
            headers=_NO_STORE,
        )
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)

    try:
        gateway, mode, model_name = resolve_execution_gateway(
            mode,
            model_name=requested_model,
            ollama_factory=_resolve_ollama_adapter,
        )
        res = session.ceo.revise_directive(
            directive_id=directive_id,
            revision_note=revision_note.strip(),
            router=gateway,
            model_name=model_name,
            blueprint=blueprint,
            total_budget_micro_usd=budget,
            workitem_id=session.workitem_id,
            concurrent_run_quota=quota,
            max_output_tokens_per_stage=max_tokens,
            agent_budget_limit_micro_usd=session.max_agent_budget,
            task_budget_limit_micro_usd=session.max_task_budget,
        )
        _sync_operations_meter(res.get("workflow_run", {}).get("stages", []))
        _sync_archive_on_dispatch(res)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        session.rejected = True
        return _err(exc)


@router.get("/decisions")
def ceo_list_decisions(session: Session, status: str = Query(default="ALL", max_length=32)) -> JSONResponse:
    return JSONResponse(session.ceo.list_decisions(status_filter=status), status_code=200, headers=_NO_STORE)


@router.post("/decisions/{decision_id}/resolve")
@transactional
def ceo_resolve_decision(session: Session, decision_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    chosen_option = body.get("chosen_option")
    expected_revision = body.get("expected_revision")
    if body.get("ceo_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "PRINCIPAL_MISMATCH")
    ceo_principal_id = session.principal
    rationale = body.get("rationale", "")
    if type(chosen_option) is not str or type(expected_revision) is not int or type(rationale) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "DECISION_RESOLVE_FIELDS_INVALID"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.resolve_decision(
            decision_id=decision_id,
            chosen_option=chosen_option.strip(),
            expected_revision=expected_revision,
            ceo_principal_id=ceo_principal_id,
            rationale=rationale,
        )
        _sync_archive_on_approve(res.get("decision", {}), ceo_principal_id)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


# ------------------------------------------------------------------
# Faz A (Stages 2-5 & 8): AI CEO Autonomy Policy, Auto-Plan & Execution
# ------------------------------------------------------------------
def _load_session_playbooks_for_ai_ceo(session: Session) -> list[dict[str, Any]]:
    try:
        from app.api.ceo_operations_router import _load_playbooks, _session_tenant_id

        tid = _session_tenant_id(session)
        return _load_playbooks(session).list_playbooks(tenant_id=tid)
    except Exception:
        return []


@router.get("/ai-ceo/policy")
def ceo_get_ai_ceo_policy(session: Session) -> JSONResponse:
    return JSONResponse(
        {"source": "live_backend", **session.ceo.get_ai_ceo_policy_view()},
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/ai-ceo/policy")
@transactional
def ceo_update_ai_ceo_policy(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    if body.get("actor_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "PRINCIPAL_MISMATCH")
    reset_defaults = body.get("reset_defaults", False) is True
    toggles = body.get("toggles")
    if not reset_defaults and not isinstance(toggles, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "TOGGLES_DICT_OR_RESET_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        updated = session.ceo.update_ai_ceo_policy(
            actor_principal_id=session.principal,
            updates=toggles if isinstance(toggles, dict) else None,
            reset_defaults=reset_defaults,
        )
        return JSONResponse({"outcome": "POLICY_UPDATED", **updated}, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        session.rejected = True
        return _err(exc)


@router.post("/ai-ceo/plan")
def ceo_plan_goal_as_ai_ceo(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    goal = body.get("goal", "")
    if type(goal) is not str or len(goal.strip()) < 3 or len(goal.strip()) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "AI_CEO_GOAL_REQUIRED"}, status_code=422, headers=_NO_STORE)
    limits = session.dispatch_limits
    skills = session.report_skills or frozenset({"skill_analysis", "skill_report"})
    playbooks = _load_session_playbooks_for_ai_ceo(session)
    try:
        plan = session.ceo.plan_goal_as_ai_ceo(
            goal=goal.strip(), routing=body.get("routing"),
            max_parallel=limits["max_parallel"],
            max_stage_tokens=limits["max_stage_tokens"],
            available_playbooks=playbooks,
            allowed_skills=skills,
        )
        return JSONResponse({"outcome": "PLANNED", **plan}, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/ai-ceo/execute")
@transactional
def ceo_execute_goal_as_ai_ceo(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    goal = body.get("goal", "")
    if type(goal) is not str or len(goal.strip()) < 3 or len(goal.strip()) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "AI_CEO_GOAL_REQUIRED"}, status_code=422, headers=_NO_STORE)

    raw_mode = str(body.get("mode", "auto_local")).lower().strip()
    mode = normalize_execution_mode(raw_mode)
    if mode is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_AUTO_LOCAL_OLLAMA_CMUX_OR_MOCK"}, status_code=422, headers=_NO_STORE)

    limits = session.dispatch_limits
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    if type(budget) is not int or not 100 <= budget <= min(500000, session.max_budget):
        raise HTTPException(403, "BUDGET_LIMIT")
    if session.hold:
        return JSONResponse(
            {"outcome": "HOLD", "workitem_id": session.workitem_id, "spend_allowed": False},
            status_code=202,
            headers=_NO_STORE,
        )
    attachments = body.get("attachments")
    if attachments is not None and not isinstance(attachments, list):
        return JSONResponse({"outcome": "REJECTED", "reason": "DOC_ATTACHMENTS_INVALID"}, status_code=422, headers=_NO_STORE)

    try:
        from app.engines.model_gateway.local_adapters import DynamicLocalTieredAdapter

        if mode == "mock":
            gateway = LocalModelGatewayRouter(primary=DynamicLocalTieredAdapter(delegate=MockModelAdapter()))
            model_name = "mock:auto-3b-7b"
        else:
            gateway, mode, model_name = resolve_execution_gateway(
                mode,
                model_name=body.get("model_name"),
                ollama_factory=_resolve_ollama_adapter,
            )

        skills = session.report_skills or frozenset({"skill_analysis", "skill_report"})
        playbooks = _load_session_playbooks_for_ai_ceo(session)
        res = session.ceo.execute_goal_as_ai_ceo(
            goal=goal.strip(), routing=body.get("routing"),
            router=gateway,
            model_name=model_name,
            workitem_id=session.workitem_id,
            max_parallel=limits["max_parallel"],
            max_stage_tokens=limits["max_stage_tokens"],
            total_budget_micro_usd=budget,
            agent_budget_limit_micro_usd=session.max_agent_budget,
            task_budget_limit_micro_usd=session.max_task_budget,
            available_playbooks=playbooks,
            allowed_skills=skills,
            attachments=attachments,
        )
        if session.report_skills:
            world = session.ceo.world
            report = res["workflow_run"]
            agent_id = "agent-orchestrator-0"
            agent = world.agents[agent_id]
            try:
                stats = CanonicalToolGateway().invoke_with_grant(
                    tenant_id=world.tenant_id,
                    agent_id=agent_id,
                    grant_active=agent.get("grant_active") is True,
                    dec22a_admitted=agent.get("dec22a_admitted") is True,
                    allowed_skills=session.report_skills,
                    tool_name="text_stats",
                    args={"text": report["final_report"]},
                )
            except ToolSandboxError:
                raise HTTPException(403, "REPORT_TOOL_DENIED") from None
            res["report_statistics"] = stats["output"]
            world._write_audit(
                entity_type="WORKITEM",
                entity_id=report["workitem_id"],
                action="REPORT_TOOL",
                actor_principal_id=agent_id,
                reason="text_stats",
                details=stats["audit"],
            )
        _sync_operations_meter(res.get("workflow_run", {}).get("stages", []))
        _sync_archive_on_dispatch(res)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        session.rejected = True
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        session.rejected = True
        return _err(exc)


# ------------------------------------------------------------------
# Faz B (Stages 6 & 7): Proactive AI CEO Operations & Unified H01 Queue
# ------------------------------------------------------------------
def _build_unified_queue_for_session(session: Session) -> dict[str, Any]:
    from app.api.ceo_operations_router import _build_state_payload
    from app.core.orchestrator.ai_ceo_autonomy import build_unified_h01_approval_queue

    ops_payload = _build_state_payload(session)
    decisions_list = session.ceo.list_decisions(status_filter="ALL").get("items", [])
    return build_unified_h01_approval_queue(
        decisions=decisions_list,
        advisor_proposals=ops_payload.get("advisor_proposals") or [],
        comms_drafts=(ops_payload.get("comms_drafts") or {}).get("items") or [],
        authority_guard=ops_payload.get("authority_guard"),
    )


@router.get("/ai-ceo/approval-queue")
def ceo_get_unified_h01_approval_queue(session: Session) -> JSONResponse:
    queue = _build_unified_queue_for_session(session)
    return JSONResponse({"source": "live_backend", **queue}, status_code=200, headers=_NO_STORE)


@router.get("/ai-ceo/briefing")
def ceo_get_ai_ceo_briefing(session: Session) -> JSONResponse:
    from app.core.orchestrator.ai_ceo_autonomy import PROACTIVE_TRIGGER_SPECS

    queue = _build_unified_queue_for_session(session)
    briefing = session.ceo.get_ai_ceo_executive_briefing(
        pending_queue_count_override=int(queue.get("pending_count", 0))
    )
    return JSONResponse(
        {
            "source": "live_backend",
            "briefing": briefing,
            "pending_queue_preview": [i for i in queue.get("items", []) if i.get("is_pending")][:5],
            "proactive_triggers": [asdict(t) for t in PROACTIVE_TRIGGER_SPECS],
            "operations_halted": session.ceo.operations_halted,
            "halt_reason": session.ceo.halt_reason,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/ai-ceo/proactive/trigger")
@transactional
def ceo_trigger_proactive_ai_ceo_event(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    trigger_id = body.get("trigger_id", "")
    if type(trigger_id) is not str or not trigger_id.strip():
        return JSONResponse({"outcome": "REJECTED", "reason": "PROACTIVE_TRIGGER_ID_REQUIRED"}, status_code=422, headers=_NO_STORE)
    ctx = body.get("context")
    if ctx is not None and not isinstance(ctx, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "PROACTIVE_CONTEXT_INVALID"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.trigger_proactive_ai_ceo_event(
            trigger_id=trigger_id.strip(),
            context=ctx,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        session.rejected = True
        return _err(exc)
