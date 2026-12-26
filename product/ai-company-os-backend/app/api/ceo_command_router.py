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

import json
import os
import pathlib
import sys
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.multi_floor_office_router import get_world_service
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.ceo_command_engine import CeoCommandService
from app.engines.model_gateway.local_adapters import (
    LocalModelGatewayRouter,
    MockModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

router = APIRouter(prefix="/api/v1/ceo", tags=["ceo-command-center"])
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


@router.get("/summary")
def ceo_summary() -> JSONResponse:
    return JSONResponse(get_ceo_service().get_ceo_summary(), status_code=200, headers=_NO_STORE)


@router.get("/catalog/agents")
def ceo_catalog_agents(
    q: str = Query(default="", max_length=200),
    department: str = Query(default="", max_length=64),
    tier: str = Query(default="", max_length=32),
    status: str = Query(default="ALL", max_length=32),
    page: int = Query(default=1, ge=1, le=100),
    page_size: int = Query(default=24, ge=1, le=100),
) -> JSONResponse:
    data = get_ceo_service().query_catalog(
        query=q,
        department_slug=department,
        tier=tier,
        status_filter=status,
        page=page,
        page_size=page_size,
    )
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.post("/catalog/recommend")
def ceo_recommend_specialists(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = str(body.get("directive", "")).strip()
    limit = int(body.get("limit", 6))
    return JSONResponse(get_ceo_service().recommend_team(directive=directive, limit=limit), status_code=200, headers=_NO_STORE)


@router.post("/catalog/agents/{catalog_id}/hire")
def ceo_hire_agent(catalog_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    target_floor_id = str(body.get("target_floor_id", "floor-1")).strip() or "floor-1"
    approver = str(body.get("approver_principal_id", "human-ceo-h01")).strip()
    reason = str(body.get("reason", "ceo_dec22a_admission")).strip() or "ceo_dec22a_admission"
    try:
        res = get_ceo_service().hire_catalog_agent(
            catalog_id=catalog_id,
            target_floor_id=target_floor_id,
            approver_principal_id=approver,
            reason=reason,
        )
        return JSONResponse(res, status_code=200 if res.get("already_active") else 201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/catalog/hire-department-leads")
def ceo_hire_department_leads(body: dict[str, Any] | None = None) -> JSONResponse:
    payload = body if isinstance(body, dict) else {}
    approver = str(payload.get("approver_principal_id", "human-ceo-h01")).strip()
    reason = str(payload.get("reason", "ceo_dec22a_18_department_leads")).strip() or "ceo_dec22a_18_department_leads"
    try:
        res = get_ceo_service().hire_department_leads(
            approver_principal_id=approver,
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
def ceo_list_directives(limit: int = Query(default=12, ge=1, le=50)) -> JSONResponse:
    return JSONResponse(get_ceo_service().list_directives(limit=limit), status_code=200, headers=_NO_STORE)


@router.get("/directives/stream")
def ceo_stream_directives(
    after_seq: int = Query(default=0, ge=0),
    once: bool = Query(default=True),
) -> StreamingResponse:
    """Server-Sent Events (SSE) stream for live multi-floor wave & critic events."""
    svc = get_ceo_service()

    def _event_gen():
        events = svc.get_live_events(after_seq=after_seq, limit=40)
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
def ceo_simulate_directive(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = str(body.get("directive", "")).strip()
    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    mode = str(body.get("mode", "ollama")).lower().strip()
    max_tokens = int(body.get("max_output_tokens_per_stage", 192))
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)
    try:
        res = get_ceo_service().simulate_directive(
            directive=directive,
            blueprint=blueprint,
            max_output_tokens_per_stage=max_tokens,
            mode=mode,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/directives/dispatch")
def ceo_dispatch_directive(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    directive = body.get("directive", "")
    if type(directive) is not str or not directive.strip() or len(directive) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_CEO_DIRECTIVE"}, status_code=422, headers=_NO_STORE)

    priority = str(body.get("priority", "STRATEGIC")).upper().strip()
    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    mode = str(body.get("mode", "ollama")).lower().strip()
    if mode not in ("ollama", "mock"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_OR_MOCK"}, status_code=422, headers=_NO_STORE)
    model_name = str(body.get("model_name", "qwen2.5-coder:3b" if mode == "ollama" else "mock-v1")).strip()
    quota = int(body.get("concurrent_run_quota", 3))
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)
    attachments = body.get("attachments")
    if attachments is not None and not isinstance(attachments, list):
        return JSONResponse({"outcome": "REJECTED", "reason": "DOC_ATTACHMENTS_INVALID"}, status_code=422, headers=_NO_STORE)

    try:
        adapter = _resolve_ollama_adapter() if mode == "ollama" else MockModelAdapter()
        gateway = LocalModelGatewayRouter(primary=adapter)
        res = get_ceo_service().dispatch_ceo_directive(
            directive=directive.strip(),
            priority=priority,
            blueprint=blueprint,
            router=gateway,
            model_name=model_name,
            concurrent_run_quota=quota,
            max_output_tokens_per_stage=max_tokens,
            attachments=attachments,
        )
        _sync_operations_meter(res.get("workflow_run", {}).get("stages", []))
        _sync_archive_on_dispatch(res)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/directives/{directive_id}/revise")
def ceo_revise_directive(directive_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    revision_note = body.get("revision_note", "")
    if type(revision_note) is not str or len(revision_note.strip()) < 3 or len(revision_note) > 1000:
        return JSONResponse({"outcome": "REJECTED", "reason": "CEO_REVISION_NOTE_REQUIRED"}, status_code=422, headers=_NO_STORE)
    mode = str(body.get("mode", "ollama")).lower().strip()
    if mode not in ("ollama", "mock"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_OR_MOCK"}, status_code=422, headers=_NO_STORE)
    model_name = str(body.get("model_name", "qwen2.5-coder:3b" if mode == "ollama" else "mock-v1")).strip()
    blueprint_raw = body.get("blueprint")
    blueprint = str(blueprint_raw).strip() if isinstance(blueprint_raw, str) and blueprint_raw.strip() else None
    quota = int(body.get("concurrent_run_quota", 3))
    max_tokens = int(body.get("max_output_tokens_per_stage", 160))
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)

    try:
        adapter = _resolve_ollama_adapter() if mode == "ollama" else MockModelAdapter()
        gateway = LocalModelGatewayRouter(primary=adapter)
        res = get_ceo_service().revise_directive(
            directive_id=directive_id,
            revision_note=revision_note.strip(),
            router=gateway,
            model_name=model_name,
            blueprint=blueprint,
            concurrent_run_quota=quota,
            max_output_tokens_per_stage=max_tokens,
        )
        _sync_operations_meter(res.get("workflow_run", {}).get("stages", []))
        _sync_archive_on_dispatch(res)
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.get("/decisions")
def ceo_list_decisions(status: str = Query(default="ALL", max_length=32)) -> JSONResponse:
    return JSONResponse(get_ceo_service().list_decisions(status_filter=status), status_code=200, headers=_NO_STORE)


@router.post("/decisions/{decision_id}/resolve")
def ceo_resolve_decision(decision_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    chosen_option = body.get("chosen_option")
    expected_revision = body.get("expected_revision")
    ceo_principal_id = str(body.get("ceo_principal_id", "human-ceo-h01")).strip()
    rationale = body.get("rationale", "")
    if type(chosen_option) is not str or type(expected_revision) is not int or type(rationale) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "DECISION_RESOLVE_FIELDS_INVALID"}, status_code=422, headers=_NO_STORE)
    try:
        res = get_ceo_service().resolve_decision(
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
