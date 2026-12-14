"""FastAPI HTTP router exposing D0 endpoints for E10-08..17, WT-XW1-01..10, and WT-OBL-01..06.

Preserves P0 security rules (server-controlled clock, fail-closed boundaries) and D0 HOLD flags.
"""
from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.agent_runtime.execution_coordinator import (
    AgentProfile,
    AgentRunExecutionCoordinator,
    DagTaskNode,
    ExecutionCoordinatorError,
    ModelProfileSpec,
)
from app.core.transaction.postgres_t03_workitem_store import T03StoreConflictError, T03StoreError
from app.engines.model_gateway.provider_contract import ProviderKind
from app.engines.worktypes.postgres_obl_obligation_engine import compute_tzdb_deadline
from app.engines.worktypes.postgres_xw1_excel_engine import (
    parse_formula_ast_and_check_cycles,
    parse_locale_decimal,
    validate_ooxml_package_safe,
)

router = APIRouter(prefix="/api/v1/worktypes", tags=["planned-26-d0"])
_NO_STORE = {"Cache-Control": "no-store"}


@router.post("/xw1/validate")
def xw1_validate_ooxml_and_formulas(body: dict[str, Any]) -> JSONResponse:
    """WT-XW1-01/03/04: Safe OOXML admission, formula cycle check, and locale Decimal parsing."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    try:
        raw_b64 = str(body.get("ooxml_base64", ""))
        raw_bytes = base64.b64decode(raw_b64.encode("ascii"), validate=True) if raw_b64 else b""
        ooxml_meta = validate_ooxml_package_safe(raw_bytes)
        formulas = body.get("formulas") or {}
        graph = parse_formula_ast_and_check_cycles(formulas)
        locale = str(body.get("locale", "tr-TR"))
        parsed_nums = {k: str(parse_locale_decimal(str(v), locale=locale)) for k, v in (body.get("numbers") or {}).items()}
        return JSONResponse(
            {
                "outcome": "XW1_VALIDATED_D0",
                "decision": "HOLD",
                "prod_commit_ratified": False,
                "release_allowed": False,
                "ooxml": ooxml_meta,
                "formula_graph": graph,
                "parsed_numbers": parsed_nums,
            },
            status_code=200,
            headers=_NO_STORE,
        )
    except T03StoreConflictError as exc:
        return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
    except (T03StoreError, ValueError) as exc:
        return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)


@router.post("/obligation/deadline")
def obligation_compute_deadline(body: dict[str, Any]) -> JSONResponse:
    """WT-OBL-01/03/04: TZDB/DST deadline calculation with NO_SPEND / NO_BID / NO_EXTERNAL_EFFECT."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    try:
        dl = compute_tzdb_deadline(str(body.get("due_local_iso", "")), str(body.get("tz_name", "")))
        return JSONResponse(
            {
                "outcome": "OBLIGATION_DEADLINE_COMPUTED_D0",
                "decision": "HOLD",
                "spend_allowed": False,
                "bid_allowed": False,
                "release_allowed": False,
                "external_effect_allowed": False,
                **dl,
            },
            status_code=200,
            headers=_NO_STORE,
        )
    except T03StoreError as exc:
        return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)


@router.post("/runtime/coordinate")
def coordinate_runtime_dag_and_model_d0(body: dict[str, Any]) -> JSONResponse:
    """E03-06/08 & E04-07/09/10: Real FastAPI consumer wiring AgentRunExecutionCoordinator (D0 fail-closed).

    Rejects client-supplied authority overrides (grant_active, available_budget_micro_usd, lease_fence).
    """
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    ag_raw = body.get("agent") or {}
    if "available_budget_micro_usd" in body or "lease_fence" in body or "grant_active" in ag_raw:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_AUTHORITY_OVERRIDE_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    try:
        tenant_id = str(body.get("tenant_id", ""))
        project_id = str(body.get("project_id", ""))
        workitem_id = str(body.get("workitem_id", ""))
        task_id = str(body.get("task_id", ""))
        run_id = str(body.get("run_id", ""))
        lease_fence = 1
        if not all((tenant_id, project_id, workitem_id, task_id, run_id)):
            return JSONResponse({"outcome": "REJECTED", "reason": "RUNTIME_SCOPE_MISSING"}, status_code=422, headers=_NO_STORE)

        coord = AgentRunExecutionCoordinator(tenant_id=tenant_id, project_id=project_id)
        nodes = [
            DagTaskNode(
                task_id=str(n["task_id"]),
                workitem_id=workitem_id,
                required_role=str(n["required_role"]),
                required_capabilities=frozenset(n.get("required_capabilities") or ()),
                depends_on=tuple(n.get("depends_on") or ()),
                allowed_skills=frozenset(n.get("allowed_skills") or ()),
            )
            for n in (body.get("nodes") or [])
        ]
        order = coord.register_dag(nodes)
        agent = AgentProfile(
            agent_instance_id=str(ag_raw.get("agent_instance_id", "")),
            tenant_id=tenant_id,
            project_id=project_id,
            role=str(ag_raw.get("role", "")),
            capabilities=frozenset(ag_raw.get("capabilities") or ()),
            grant_active=True,
            allowed_skills=frozenset(ag_raw.get("allowed_skills") or ()),
        )
        coord.dispatch_run(run_id=run_id, task_id=task_id, agent=agent, lease_fence=lease_fence)
        coord.start_run(run_id=run_id, lease_fence=lease_fence)

        m_raw = body.get("model") or {}
        spec = ModelProfileSpec(
            profile_id=str(m_raw.get("profile_id", "")),
            profile_pin=str(m_raw.get("profile_pin", "")),
            provider=ProviderKind(str(m_raw.get("provider", "SAMPLE"))),
            capabilities=frozenset(m_raw.get("capabilities") or ()),
            estimated_cost_micro_usd=int(m_raw.get("estimated_cost_micro_usd", 0)),
        )
        server_d0_budget_cap = 1000
        receipt = coord.evaluate_model_invocation(
            run_id=run_id,
            lease_fence=lease_fence,
            idempotency_key=str(body.get("idempotency_key", run_id)),
            agent=agent,
            model_registry={spec.profile_id: spec},
            requested_profile_id=spec.profile_id,
            expected_profile_pin=str(m_raw.get("expected_profile_pin", spec.profile_pin)),
            required_model_capabilities=frozenset(m_raw.get("required_capabilities") or ()),
            available_budget_micro_usd=server_d0_budget_cap,
            prompt_payload=body.get("prompt_payload") or {},
        )
        return JSONResponse(
            {
                "outcome": "RUNTIME_COORDINATED_D0",
                "decision": "HOLD",
                "dag_order": order,
                "invocation_receipt": receipt,
            },
            status_code=200,
            headers=_NO_STORE,
        )
    except ExecutionCoordinatorError as exc:
        code = 409 if exc.decision == "HOLD" else 403
        return JSONResponse({"outcome": exc.decision, "reason": exc.code}, status_code=code, headers=_NO_STORE)
    except (ValueError, KeyError, TypeError) as exc:
        return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
