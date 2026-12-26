"""DEC-28B & R05 Multi-Floor Virtual Office & Multi-Agent System FastAPI Router.

Exposes:
  - GET  /api/v1/office/world/overview
  - GET  /api/v1/office/floors/{floor_id}/snapshot
  - GET  /api/v1/office/events
  - GET  /api/v1/office/search
  - POST /api/v1/office/floors
  - POST /api/v1/office/floors/{floor_id}/transition
  - POST /api/v1/office/departments
  - POST /api/v1/office/agents
  - POST /api/v1/office/placements/move
  - POST /api/v1/office/route
  - POST /api/v1/office/multi-agent/execute
  - GET  /api/v1/office/multi-agent/runs

All routes enforce:
  - Fail-closed server-side visibility scope (no client-supplied grant escalation — B-AT-26/33/36).
  - Honest local AI provenance (`spend_allowed=False`, `external_egress=False`).
  - `Cache-Control: no-store` on all responses.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.multi_agent_system import MultiFloorWorldService
from app.engines.model_gateway.local_adapters import (
    LocalModelGatewayRouter,
    MockModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

router = APIRouter(prefix="/api/v1/office", tags=["multi-floor-office"])
_NO_STORE = {"Cache-Control": "no-store"}

_WORLD_SERVICE = MultiFloorWorldService()


def get_world_service() -> MultiFloorWorldService:
    return _WORLD_SERVICE


def reset_world_service_for_tests() -> MultiFloorWorldService:
    global _WORLD_SERVICE
    _WORLD_SERVICE = MultiFloorWorldService()
    return _WORLD_SERVICE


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


def _resolve_visibility_scopes(request: Request) -> frozenset[str]:
    """B-08.4 & B-AT-33: Never allow blind client header escalation; default PUBLIC only."""
    configured_token = os.environ.get("AICOS_RESTRICTED_AUDITOR_TOKEN", "").strip()
    if configured_token and request.headers.get("X-AIOS-Auditor-Token", "") == configured_token:
        return frozenset({"PUBLIC", "RESTRICTED"})
    return frozenset({"PUBLIC"})


def _err(exc: MultiFloorEngineError) -> JSONResponse:
    return JSONResponse(
        {
            "outcome": exc.decision,
            "reason": exc.code,
            "spend_allowed": False,
            "external_egress": False,
        },
        status_code=exc.status_code,
        headers=_NO_STORE,
    )


@router.get("/world/overview")
def world_overview(request: Request) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    return JSONResponse(_WORLD_SERVICE.get_world_overview(allowed_scopes=scopes), status_code=200, headers=_NO_STORE)


@router.get("/floors/{floor_id}/snapshot")
def floor_snapshot(floor_id: str, request: Request) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    try:
        data = _WORLD_SERVICE.get_floor_snapshot(floor_id=floor_id, allowed_scopes=scopes)
        return JSONResponse(data, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.get("/events")
def office_events(
    request: Request,
    since_seq: int = Query(default=0, ge=0),
    floor_id: str | None = Query(default=None),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = _WORLD_SERVICE.get_outbox_events(since_seq=since_seq, floor_id=floor_id, allowed_scopes=scopes)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.get("/search")
def office_search(
    request: Request,
    q: str = Query(default="", max_length=200),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = _WORLD_SERVICE.search(query=q, allowed_scopes=scopes)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.post("/floors")
def create_floor(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    floor_id = body.get("floor_id")
    name = body.get("name", "")
    template_id = body.get("template_id")
    actor = str(body.get("actor_principal_id", "human-editor")).strip() or "human-editor"
    if type(floor_id) is not str or not floor_id.strip() or type(template_id) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "FLOOR_ID_AND_TEMPLATE_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = _WORLD_SERVICE.create_floor(
            floor_id=floor_id.strip(),
            name=str(name),
            template_id=template_id.strip(),
            actor_principal_id=actor,
        )
        return JSONResponse(res, status_code=201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/floors/{floor_id}/transition")
def transition_floor(floor_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    target_state = body.get("target_state")
    base_revision = body.get("base_revision")
    actor = str(body.get("actor_principal_id", "human-editor")).strip() or "human-editor"
    approver = body.get("approver_principal_id")
    has_val = bool(body.get("has_validation_pass", True))
    asset_ok = bool(body.get("asset_license_verified", True))
    reason = str(body.get("reason", "lifecycle_transition"))
    if type(target_state) is not str or type(base_revision) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "TARGET_STATE_AND_BASE_REVISION_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = _WORLD_SERVICE.transition_floor(
            floor_id=floor_id,
            target_state=target_state.strip(),
            base_revision=base_revision.strip(),
            actor_principal_id=actor,
            approver_principal_id=str(approver).strip() if isinstance(approver, str) and approver.strip() else None,
            has_validation_pass=has_val,
            asset_license_verified=asset_ok,
            reason=reason,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/departments")
def create_department(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    dep_id = body.get("department_id")
    slug = body.get("slug")
    name = body.get("name")
    color = str(body.get("color_token", "#38bdf8"))
    if not all(type(v) is str and v.strip() for v in (dep_id, slug, name)):
        return JSONResponse({"outcome": "REJECTED", "reason": "DEPARTMENT_FIELDS_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = _WORLD_SERVICE.create_department(
            department_id=dep_id.strip(),
            slug=slug.strip(),
            name=name.strip(),
            color_token=color,
        )
        return JSONResponse(res, status_code=201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/agents")
def create_agent(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    aid = body.get("agent_instance_id")
    dep_id = body.get("department_id")
    role = body.get("role")
    dname = body.get("display_name")
    caps = body.get("capabilities", [])
    skills = body.get("allowed_skills", [])
    admitted = bool(body.get("dec22a_admitted", False))
    if not all(type(v) is str and v.strip() for v in (aid, dep_id, role, dname)):
        return JSONResponse({"outcome": "REJECTED", "reason": "AGENT_FIELDS_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = _WORLD_SERVICE.create_agent(
            agent_instance_id=aid.strip(),
            department_id=dep_id.strip(),
            role=role.strip(),
            display_name=dname.strip(),
            capabilities=[str(c) for c in caps] if isinstance(caps, list) else [],
            allowed_skills=[str(s) for s in skills] if isinstance(skills, list) else [],
            dec22a_admitted=admitted,
            floor_id=body.get("floor_id"),
            room_id=body.get("room_id"),
            station_id=body.get("station_id"),
        )
        return JSONResponse(res, status_code=201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/placements/move")
def move_placement(body: dict[str, Any], request: Request) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    aid = body.get("agent_instance_id")
    tf = body.get("target_floor_id")
    tr = body.get("target_room_id")
    ts = body.get("target_station_id")
    if not all(type(v) is str and v.strip() for v in (aid, tf, tr, ts)):
        return JSONResponse({"outcome": "REJECTED", "reason": "PLACEMENT_MOVE_FIELDS_REQUIRED"}, status_code=422, headers=_NO_STORE)
    scopes = _resolve_visibility_scopes(request)
    try:
        res = _WORLD_SERVICE.move_agent_placement(
            agent_instance_id=aid.strip(),
            target_floor_id=tf.strip(),
            target_room_id=tr.strip(),
            target_station_id=ts.strip(),
            actor_principal_id=str(body.get("actor_principal_id", "human-admin")),
            reason=str(body.get("reason", "cross_floor_transfer")),
            allowed_scopes=scopes,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/route")
def compute_office_route(body: dict[str, Any], request: Request) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    ff = body.get("from_floor_id")
    fn = body.get("from_node_id")
    tf = body.get("to_floor_id")
    tn = body.get("to_node_id")
    rev = body.get("expected_layout_revision")
    if not all(type(v) is str and v.strip() for v in (ff, fn, tf, tn)):
        return JSONResponse({"outcome": "REJECTED", "reason": "ROUTE_ENDPOINTS_REQUIRED"}, status_code=422, headers=_NO_STORE)
    scopes = _resolve_visibility_scopes(request)
    try:
        res = _WORLD_SERVICE.compute_route(
            from_floor_id=ff.strip(),
            from_node_id=fn.strip(),
            to_floor_id=tf.strip(),
            to_node_id=tn.strip(),
            expected_layout_revision=rev.strip() if isinstance(rev, str) and rev.strip() else None,
            allowed_scopes=scopes,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/multi-agent/execute")
def execute_multi_agent(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    user_request = body.get("user_request", "")
    if type(user_request) is not str or not user_request.strip() or len(user_request) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_USER_REQUEST"}, status_code=422, headers=_NO_STORE)

    mode = str(body.get("mode", "ollama")).lower().strip()
    if mode not in ("ollama", "mock"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_OR_MOCK"}, status_code=422, headers=_NO_STORE)

    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    if blueprint not in ("core_4", "multi_floor_company", "dynamic_delegation"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BLUEPRINT"}, status_code=422, headers=_NO_STORE)

    model_name = str(body.get("model_name", "qwen2.5-coder:3b" if mode == "ollama" else "mock-v1")).strip()
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    if not 16 <= max_tokens <= 256:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)

    quota = int(body.get("concurrent_run_quota", 3))
    if not 1 <= quota <= 8:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_CONCURRENT_RUN_QUOTA"}, status_code=422, headers=_NO_STORE)

    budget = int(body.get("total_budget_micro_usd", 40000))
    if not 100 <= budget <= 500000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BUDGET"}, status_code=422, headers=_NO_STORE)

    qa_reviewer_id = str(body.get("qa_reviewer_id", "qa-independent-auditor")).strip()

    try:
        adapter = _resolve_ollama_adapter() if mode == "ollama" else MockModelAdapter()
        gateway = LocalModelGatewayRouter(primary=adapter)
        res = _WORLD_SERVICE.execute_multi_agent_workflow(
            user_request=user_request.strip(),
            router=gateway,
            model_name=model_name,
            blueprint=blueprint,
            qa_reviewer_id=qa_reviewer_id,
            concurrent_run_quota=quota,
            total_budget_micro_usd=budget,
            max_output_tokens_per_stage=max_tokens,
            timeout_seconds=60.0,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.get("/multi-agent/runs")
def list_multi_agent_runs() -> JSONResponse:
    with _WORLD_SERVICE._lock:
        runs = list(_WORLD_SERVICE.workflow_runs[-20:])
    return JSONResponse(
        {
            "count": len(runs),
            "runs": runs,
            "spend_allowed": False,
            "external_egress": False,
        },
        status_code=200,
        headers=_NO_STORE,
    )


def _handle_agent_action(agent_instance_id: str, action: str, body: dict[str, Any], request: Request) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    actor = body.get("actor_principal_id")
    evidence_digest = body.get("evidence_digest")
    reason = body.get("reason")
    expected_rev = body.get("expected_layout_revision")
    if not all(type(v) is str and v.strip() for v in (actor, evidence_digest, reason, expected_rev)):
        return JSONResponse(
            {
                "outcome": "REJECTED",
                "reason": "ACTOR_EVIDENCE_REASON_AND_REVISION_REQUIRED",
                "spend_allowed": False,
                "external_egress": False,
            },
            status_code=422,
            headers=_NO_STORE,
        )
    scopes = _resolve_visibility_scopes(request)
    try:
        res = _WORLD_SERVICE.execute_agent_action(
            agent_instance_id=agent_instance_id.strip(),
            action=action,
            actor_principal_id=actor.strip(),
            evidence_digest=evidence_digest.strip(),
            reason=reason.strip(),
            expected_layout_revision=expected_rev.strip(),
            allowed_scopes=scopes,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/agents/{agent_instance_id}/approve")
def approve_agent_action(agent_instance_id: str, body: dict[str, Any], request: Request) -> JSONResponse:
    return _handle_agent_action(agent_instance_id, "APPROVE", body, request)


@router.post("/agents/{agent_instance_id}/reject")
def reject_agent_action(agent_instance_id: str, body: dict[str, Any], request: Request) -> JSONResponse:
    return _handle_agent_action(agent_instance_id, "REJECT", body, request)


@router.post("/agents/{agent_instance_id}/retry")
def retry_agent_action(agent_instance_id: str, body: dict[str, Any], request: Request) -> JSONResponse:
    return _handle_agent_action(agent_instance_id, "RETRY", body, request)
