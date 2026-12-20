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

import os
from app.api.company_session import Session, transactional
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, APIRouter, Query
from fastapi.responses import JSONResponse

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

_CEO_SERVICE = CeoCommandService(world=get_world_service())


def get_ceo_service() -> CeoCommandService:
    global _CEO_SERVICE
    if _CEO_SERVICE.world is not get_world_service():
        _CEO_SERVICE = CeoCommandService(world=get_world_service())
    return _CEO_SERVICE


def reset_ceo_service_for_tests() -> CeoCommandService:
    global _CEO_SERVICE
    _CEO_SERVICE = CeoCommandService(world=get_world_service())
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
def ceo_summary(session: Session) -> JSONResponse:
    return JSONResponse(session.ceo.get_ceo_summary(), status_code=200, headers=_NO_STORE)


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
    mode = str(body.get("mode", "ollama")).lower().strip()
    if mode not in ("ollama", "mock"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MODE_ALLOWED_OLLAMA_OR_MOCK"}, status_code=422, headers=_NO_STORE)
    model_name = str(body.get("model_name", "qwen2.5-coder:3b" if mode == "ollama" else "mock-v1")).strip()
    quota = int(body.get("concurrent_run_quota", 3))
    max_tokens = int(body.get("max_output_tokens_per_stage", 96))
    session.check_limits(quota, max_tokens)
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    if type(budget) is not int or not 100 <= budget <= min(500000, session.max_budget):
        raise HTTPException(403, "BUDGET_LIMIT")
    if session.hold:
        return JSONResponse({"outcome": "HOLD", "workitem_id": session.workitem_id,
                             "spend_allowed": False}, status_code=202, headers=_NO_STORE)
    if not 16 <= max_tokens <= 256:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_MAX_TOKENS"}, status_code=422, headers=_NO_STORE)

    try:
        adapter = _resolve_ollama_adapter() if mode == "ollama" else MockModelAdapter()
        gateway = LocalModelGatewayRouter(primary=adapter)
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
        )
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code, "spend_allowed": False}, status_code=503, headers=_NO_STORE)
    except ExecutionCoordinatorError as exc:
        return JSONResponse({"outcome": "DENIED", "reason": exc.code, "spend_allowed": False}, status_code=400, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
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
        return JSONResponse(res, status_code=200, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return _err(exc)
