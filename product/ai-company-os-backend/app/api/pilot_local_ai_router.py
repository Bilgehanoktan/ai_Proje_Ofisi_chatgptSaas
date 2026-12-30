"""Faz 11: Live Local AI Pilot & Virtual Office State Bridge Router.

Provides:
  - POST /api/v1/pilot/run: Execute 3-agent local AI workflow (researcher -> analyst -> reporter + QA)
    via loopback Ollama (real local model) or explicit mock mode (never misrepresented as real).
  - GET /api/v1/pilot/tasks: Read back executed pilot tasks, tokens, cost & QA verdicts.
  - GET /api/v1/pilot/office-state: Read live virtual-office agent state bound to real task runs.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.local_ai_workflow import run_multi_agent_local_ai_workflow
from app.engines.model_gateway.cmux_adapter import (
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

router = APIRouter(prefix="/api/v1/pilot", tags=["pilot-local-ai"])
_NO_STORE = {"Cache-Control": "no-store"}

_LOCK = threading.Lock()
_PILOT_TASKS: list[dict[str, Any]] = []
_PILOT_EVENTS: list[dict[str, Any]] = []
_AGENT_OFFICE_STATE: dict[str, dict[str, Any]] = {
    "agent-researcher-1": {"agent_instance_id": "agent-researcher-1", "role": "researcher", "desk": "DESK-RES-01", "state": "IDLE", "last_workitem_id": None, "last_tokens": 0, "last_latency_ms": 0},
    "agent-analyst-1": {"agent_instance_id": "agent-analyst-1", "role": "analyst", "desk": "DESK-ANA-01", "state": "IDLE", "last_workitem_id": None, "last_tokens": 0, "last_latency_ms": 0},
    "agent-reporter-1": {"agent_instance_id": "agent-reporter-1", "role": "reporter", "desk": "DESK-REP-01", "state": "IDLE", "last_workitem_id": None, "last_tokens": 0, "last_latency_ms": 0},
}


def _resolve_ollama_adapter() -> OllamaLocalAdapter:
    raw_url = os.environ.get("AICOS_OLLAMA_URL", "http://127.0.0.1:11434").strip()
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if os.environ.get("AICOS_DOCKER_INTERNAL_OLLAMA") == "1" and host == "host.docker.internal" and parsed.scheme in ("http", "https"):
        adapter = object.__new__(OllamaLocalAdapter)
        adapter.base_url = raw_url.rstrip("/")
        adapter.micro_usd_per_token = 1
        return adapter
    return OllamaLocalAdapter(base_url=raw_url)


@router.get("/cmux-status")
def get_pilot_cmux_status() -> JSONResponse:
    return JSONResponse(cmux_runtime_status(), status_code=200, headers=_NO_STORE)


@router.post("/run")
def run_pilot_task(body: dict[str, Any]) -> JSONResponse:
    return _execute(body)


@router.post("/guide")
def guided_task(body: dict[str, Any]):
    from app.api.pilot_guide import guide
    return guide(body, _execute)


def _execute(body, specialists=None, progress=None):
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    user_request = body.get("user_request", "")
    if type(user_request) is not str or not user_request.strip() or len(user_request) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_USER_REQUEST"}, status_code=422, headers=_NO_STORE)

    raw_mode = str(body.get("mode", "ollama")).lower().strip()
    mode = normalize_execution_mode(raw_mode)
    if mode is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_CMUX_OR_MOCK"}, status_code=422, headers=_NO_STORE)

    requested_model = body.get("model_name")
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    if not 16 <= max_tokens <= 512:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)
    budget = int(body.get("total_budget_micro_usd", 20000))
    if not 100 <= budget <= 500000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BUDGET"}, status_code=422, headers=_NO_STORE)
    context_hint = body.get("context_hint")
    if context_hint is not None and not isinstance(context_hint, str):
        context_hint = None

    try:
        gateway, mode, model_name = resolve_execution_gateway(
            mode,
            model_name=requested_model,
            ollama_factory=_resolve_ollama_adapter,
        )
        wi_id = f"wi-pilot-{int(time.time() * 1000)}"
        result = run_multi_agent_local_ai_workflow(
            tenant_id=str(body.get("tenant_id", "pilot-local")),
            project_id=str(body.get("project_id", "proj-pilot")),
            workitem_id=wi_id,
            user_request=user_request.strip(),
            router=gateway,
            model_name=model_name,
            qa_reviewer_id="qa-independent-pilot",
            total_budget_micro_usd=budget,
            max_output_tokens_per_stage=max_tokens,
            timeout_seconds=110.0 if mode.startswith("cmux") else 90.0,
            specialists=specialists,
            progress=progress,
            context_hint=context_hint,
        )
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)

    summary = {
        "workitem_id": result["workitem_id"],
        "user_request": user_request.strip(),
        "mode": mode,
        "model_name": model_name,
        "all_real_local_model": result["all_real_local_model"],
        "any_mock_used": result["any_mock_used"],
        "total_tokens": result["total_tokens"],
        "total_estimated_cost_micro_usd": result["total_estimated_cost_micro_usd"],
        "qa_verdict": result["qa_verdict"],
        "final_report": result["final_report"],
        "stages": result["stages"],
        "spend_allowed": False,
        "external_egress": False,
    }
    with _LOCK:
        _PILOT_TASKS.append(summary)
        for st in result["stages"]:
            aid = st["agent_instance_id"]
            if aid in _AGENT_OFFICE_STATE:
                _AGENT_OFFICE_STATE[aid] = {
                    **_AGENT_OFFICE_STATE[aid],
                    "state": "COMPLETED",
                    "last_workitem_id": result["workitem_id"],
                    "last_tokens": st["input_tokens"] + st["output_tokens"],
                    "last_latency_ms": st["latency_ms"],
                    "is_real_local_model": st["is_real_local_model"],
                }
            _PILOT_EVENTS.append({
                "seq": len(_PILOT_EVENTS) + 1,
                "event_type": "AGENT_STAGE_COMPLETED",
                "workitem_id": result["workitem_id"],
                "agent_instance_id": aid,
                "role": st["role"],
                "state": "COMPLETED",
                "tokens": st["input_tokens"] + st["output_tokens"],
                "latency_ms": st["latency_ms"],
                "is_real_local_model": st["is_real_local_model"],
            })

    return JSONResponse(summary, status_code=200, headers=_NO_STORE)


@router.get("/tasks")
def list_pilot_tasks() -> JSONResponse:
    with _LOCK:
        items = list(_PILOT_TASKS[-25:])
    return JSONResponse(
        {
            "count": len(items),
            "tasks": items,
            "spend_allowed": False,
            "external_egress": False,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/office-state")
def get_pilot_office_state() -> JSONResponse:
    with _LOCK:
        agents = list(_AGENT_OFFICE_STATE.values())
        task_count = len(_PILOT_TASKS)
        last_task = _PILOT_TASKS[-1] if _PILOT_TASKS else None
    return JSONResponse(
        {
            "schema_version": "pilot.office.state.v1",
            "completed_workitems": task_count,
            "last_workitem_id": last_task["workitem_id"] if last_task else None,
            "last_qa_verdict": last_task["qa_verdict"]["verdict"] if last_task else None,
            "agents": agents,
            "spend_allowed": False,
            "external_egress": False,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/events/stream")
def stream_pilot_office_events(max_events: int = 10) -> StreamingResponse:
    """Alan 03: Server-Sent Events (SSE) snapshot stream for live Virtual Office agent transitions."""
    import json

    limit = max(1, min(int(max_events), 50))

    def _gen():
        with _LOCK:
            agents = list(_AGENT_OFFICE_STATE.values())
            recent = list(_PILOT_EVENTS[-limit:])
            completed = len(_PILOT_TASKS)
        snapshot = {
            "event_type": "OFFICE_SNAPSHOT",
            "completed_workitems": completed,
            "agents": agents,
        }
        yield f"event: office_snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
        for ev in recent:
            yield f"event: agent_transition\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
