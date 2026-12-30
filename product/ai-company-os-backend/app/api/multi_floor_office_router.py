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
from app.api.company_session import Session, transactional
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.multi_agent_system import MultiFloorWorldService
from app.engines.model_gateway.cmux_adapter import (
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
from app.engines.office_engine.office_presentation_stream import (
    iter_office_sse_events,
    prepare_office_response,
)
from app.engines.office_engine.office_theme_pack import (
    POLICY_TAG,
    ThemePackValidationError,
    build_default_atrium_theme_catalog,
    validate_theme_manifest,
)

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


@router.get("/projection")
def projection(
    session: Session,
    request: Request,
    since: int = Query(0, ge=0),
    redacted: bool = Query(default=False),
) -> JSONResponse:
    world = session.ceo.world
    scopes = _resolve_visibility_scopes(request)
    if not since or since > len(world.outbox):
        data = world.resync_office_from_event_store(allowed_scopes=scopes)
    else:
        data = world.build_live_office_projection(allowed_scopes=scopes, since_seq=since)
    prepared = prepare_office_response(data, redacted=redacted)
    return JSONResponse(prepared, headers=_NO_STORE)


@router.get("/world/overview")
def world_overview(
    session: Session,
    request: Request,
    redacted: bool = Query(default=False),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = session.ceo.world.get_world_overview(allowed_scopes=scopes)
    data["action_context"] = session.ceo.world.build_action_context(
        actor_principal_id=session.principal,
        allowed_scopes=scopes,
    )
    prepared = prepare_office_response(data, redacted=redacted)
    return JSONResponse(prepared, status_code=200, headers=_NO_STORE)


@router.get("/floors/{floor_id}/snapshot")
def floor_snapshot(
    session: Session,
    floor_id: str,
    request: Request,
    redacted: bool = Query(default=False),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    try:
        data = session.ceo.world.get_floor_snapshot(floor_id=floor_id, allowed_scopes=scopes)
        prepared = prepare_office_response(data, redacted=redacted)
        return JSONResponse(prepared, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.get("/stream")
async def office_stream(
    session: Session,
    request: Request,
    since: int = Query(default=0, ge=0),
    redacted: bool = Query(default=False),
    thinking_stall_s: float = Query(default=120.0, ge=10.0, le=3600.0),
    tool_stall_s: float = Query(default=300.0, ge=10.0, le=3600.0),
) -> StreamingResponse:
    """Read-only SSE projection stream (replaces repeated client polling)."""
    world = session.ceo.world
    scopes = _resolve_visibility_scopes(request)
    sse_headers = {
        **_NO_STORE,
        "Content-Type": "text/event-stream; charset=utf-8",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    generator = iter_office_sse_events(
        fetch_projection=lambda seq: world.build_live_office_projection(
            allowed_scopes=scopes, since_seq=seq
        ),
        fetch_resync=lambda: world.resync_office_from_event_store(allowed_scopes=scopes),
        get_outbox_len=lambda: len(world.outbox),
        is_disconnected=request.is_disconnected,
        since_seq=since,
        redacted=redacted,
        thinking_threshold_s=thinking_stall_s,
        tool_threshold_s=tool_stall_s,
    )
    return StreamingResponse(generator, media_type="text/event-stream", headers=sse_headers)


@router.get("/themes")
def get_office_themes() -> JSONResponse:
    """Return built-in RES-02/RES-03 validated Atrium theme catalog."""
    catalog = build_default_atrium_theme_catalog()
    return JSONResponse(
        content={
            "policy": POLICY_TAG,
            "spend_allowed": False,
            "external_egress": False,
            "themes": catalog,
        },
        headers=_NO_STORE,
    )


@router.post("/themes/validate")
def validate_office_theme_manifest_endpoint(payload: dict[str, Any]) -> JSONResponse:
    """Fail-closed RES-03 manifest validation (no disk write, no network egress)."""
    try:
        manifest = validate_theme_manifest(payload)
    except ThemePackValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error_code": exc.code,
                "message": exc.message,
                "policy": POLICY_TAG,
            },
        ) from exc
    return JSONResponse(
        content={
            "valid": True,
            "policy": POLICY_TAG,
            "spend_allowed": False,
            "external_egress": False,
            "manifest": manifest.to_dict(),
        },
        headers=_NO_STORE,
    )


@router.get("/events")
def office_events(
    session: Session,
    request: Request,
    since_seq: int = Query(default=0, ge=0),
    floor_id: str | None = Query(default=None),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = session.ceo.world.get_outbox_events(since_seq=since_seq, floor_id=floor_id, allowed_scopes=scopes)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.get("/live/projection")
def office_live_projection(
    session: Session,
    request: Request,
    since_seq: int = Query(default=0, ge=0),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = session.ceo.world.build_live_office_projection(allowed_scopes=scopes, since_seq=since_seq)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.post("/live/resync")
@transactional
def office_live_resync(session: Session, request: Request) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = session.ceo.world.resync_office_from_event_store(allowed_scopes=scopes)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.get("/search")
def office_search(
    session: Session,
    request: Request,
    q: str = Query(default="", max_length=200),
) -> JSONResponse:
    scopes = _resolve_visibility_scopes(request)
    data = session.ceo.world.search(query=q, allowed_scopes=scopes)
    return JSONResponse(data, status_code=200, headers=_NO_STORE)


@router.post("/floors")
@transactional
def create_floor(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    floor_id = body.get("floor_id")
    name = body.get("name", "")
    template_id = body.get("template_id")
    actor = session.principal
    if type(floor_id) is not str or not floor_id.strip() or type(template_id) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "FLOOR_ID_AND_TEMPLATE_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.world.create_floor(
            floor_id=floor_id.strip(),
            name=str(name),
            template_id=template_id.strip(),
            actor_principal_id=actor,
        )
        return JSONResponse(res, status_code=201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/floors/{floor_id}/transition")
@transactional
def transition_floor(session: Session, floor_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    target_state = body.get("target_state")
    base_revision = body.get("base_revision")
    actor = session.principal
    if target_state == "PUBLISHED" and not (
            body.get("confirm_publish") is True or body.get("approver_principal_id") == session.principal):
        raise HTTPException(403, "APPROVAL_REQUIRED")
    approver = session.principal
    has_val = bool(body.get("has_validation_pass", True))
    asset_ok = session.ceo.world.asset_license_verified and body.get("asset_license_verified", True) is True
    reason = str(body.get("reason", "lifecycle_transition"))
    if type(target_state) is not str or type(base_revision) is not str:
        return JSONResponse({"outcome": "REJECTED", "reason": "TARGET_STATE_AND_BASE_REVISION_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.world.transition_floor(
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
@transactional
def create_department(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    dep_id = body.get("department_id")
    slug = body.get("slug")
    name = body.get("name")
    color = str(body.get("color_token", "#38bdf8"))
    if not all(type(v) is str and v.strip() for v in (dep_id, slug, name)):
        return JSONResponse({"outcome": "REJECTED", "reason": "DEPARTMENT_FIELDS_REQUIRED"}, status_code=422, headers=_NO_STORE)
    try:
        res = session.ceo.world.create_department(
            department_id=dep_id.strip(),
            slug=slug.strip(),
            name=name.strip(),
            color_token=color,
        )
        return JSONResponse(res, status_code=201, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/agents")
@transactional
def create_agent(session: Session, body: dict[str, Any]) -> JSONResponse:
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
        res = session.ceo.world.create_agent(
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
@transactional
def move_placement(session: Session, body: dict[str, Any], request: Request) -> JSONResponse:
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
        res = session.ceo.world.move_agent_placement(
            agent_instance_id=aid.strip(),
            target_floor_id=tf.strip(),
            target_room_id=tr.strip(),
            target_station_id=ts.strip(),
            actor_principal_id=session.principal,
            reason=str(body.get("reason", "cross_floor_transfer")),
            allowed_scopes=scopes,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/route")
@transactional
def compute_office_route(session: Session, body: dict[str, Any], request: Request) -> JSONResponse:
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
        res = session.ceo.world.compute_route(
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
@transactional
def execute_multi_agent(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    user_request = body.get("user_request", "")
    if type(user_request) is not str or not user_request.strip() or len(user_request) > 2000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_USER_REQUEST"}, status_code=422, headers=_NO_STORE)

    mode = normalize_execution_mode(str(body.get("mode", "ollama")).lower().strip())
    if mode is None:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_CMUX_OR_MOCK"}, status_code=422, headers=_NO_STORE)

    blueprint = str(body.get("blueprint", "multi_floor_company")).strip()
    if blueprint not in ("core_4", "multi_floor_company", "dynamic_delegation"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BLUEPRINT"}, status_code=422, headers=_NO_STORE)

    requested_model = body.get("model_name")
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    if not 16 <= max_tokens <= 256:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)

    quota = int(body.get("concurrent_run_quota", 3))
    session.check_limits(quota, max_tokens)
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    if type(budget) is not int or not 100 <= budget <= min(500000, session.max_budget):
        raise HTTPException(403, "BUDGET_LIMIT")
    if session.hold:
        return JSONResponse({"outcome": "HOLD", "workitem_id": session.workitem_id,
                             "spend_allowed": False}, status_code=202, headers=_NO_STORE)
    if not 1 <= quota <= 8:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_CONCURRENT_RUN_QUOTA"}, status_code=422, headers=_NO_STORE)

    if not 100 <= budget <= 500000:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BUDGET"}, status_code=422, headers=_NO_STORE)

    qa_reviewer_id = "qa-independent-auditor"
    if body.get("qa_reviewer_id", qa_reviewer_id) != qa_reviewer_id:
        return JSONResponse({"outcome": "DENIED", "reason": "QA_SEPARATION_OF_DUTIES_DENY"},
                            status_code=400, headers=_NO_STORE)

    try:
        gateway, mode, model_name = resolve_execution_gateway(
            mode,
            model_name=requested_model,
            ollama_factory=_resolve_ollama_adapter,
        )
        res = session.ceo.world.execute_multi_agent_workflow(
            user_request=user_request.strip(),
            router=gateway,
            model_name=model_name,
            blueprint=blueprint,
            qa_reviewer_id=qa_reviewer_id,
            workitem_id=session.workitem_id,
            concurrent_run_quota=quota,
            total_budget_micro_usd=budget,
            max_output_tokens_per_stage=max_tokens,
            timeout_seconds=120.0,
            agent_budget_limit_micro_usd=session.max_agent_budget,
            task_budget_limit_micro_usd=session.max_task_budget,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        payload: dict[str, Any] = {"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}
        if exc.detail:
            payload["detail"] = exc.detail
        return JSONResponse(payload, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.get("/multi-agent/runs")
def list_multi_agent_runs(session: Session) -> JSONResponse:
    with session.ceo.world._lock:
        runs = list(session.ceo.world.workflow_runs[-20:])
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


def _handle_agent_action(
    session: Session,
    agent_instance_id: str,
    action: str,
    body: dict[str, Any],
    request: Request,
) -> JSONResponse:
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
    if actor.strip() != session.principal:
        return JSONResponse(
            {
                "outcome": "DENIED",
                "reason": "ACTOR_PRINCIPAL_MISMATCH_DENY",
                "spend_allowed": False,
                "external_egress": False,
            },
            status_code=403,
            headers=_NO_STORE,
        )
    scopes = _resolve_visibility_scopes(request)
    try:
        res = session.ceo.world.execute_agent_action(
            agent_instance_id=agent_instance_id.strip(),
            action=action,
            actor_principal_id=session.principal,
            evidence_digest=evidence_digest.strip(),
            reason=reason.strip(),
            expected_layout_revision=expected_rev.strip(),
            allowed_scopes=scopes,
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)


@router.post("/agents/{agent_instance_id}/approve")
@transactional
def approve_agent_action(
    session: Session, agent_instance_id: str, body: dict[str, Any], request: Request
) -> JSONResponse:
    return _handle_agent_action(session, agent_instance_id, "APPROVE", body, request)


@router.post("/agents/{agent_instance_id}/reject")
@transactional
def reject_agent_action(
    session: Session, agent_instance_id: str, body: dict[str, Any], request: Request
) -> JSONResponse:
    return _handle_agent_action(session, agent_instance_id, "REJECT", body, request)


@router.post("/agents/{agent_instance_id}/retry")
@transactional
def retry_agent_action(
    session: Session, agent_instance_id: str, body: dict[str, Any], request: Request
) -> JSONResponse:
    return _handle_agent_action(session, agent_instance_id, "RETRY", body, request)
