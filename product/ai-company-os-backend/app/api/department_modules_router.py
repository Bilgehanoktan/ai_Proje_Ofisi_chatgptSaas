"""Alan 17: REST Router for DOCUMENT, SOFTWARE, MARKETING, SALES, HR and MANAGEMENT Modules."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.engines.worktypes.department_modules_engine import (
    SUPPORTED_MODULES,
    DepartmentModuleError,
    execute_department_module,
)

router = APIRouter(prefix="/api/v1/modules", tags=["department-modules"])
_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/catalog")
def list_department_modules() -> JSONResponse:
    return JSONResponse(
        {
            "modules": sorted(SUPPORTED_MODULES),
            "count": len(SUPPORTED_MODULES),
            "spend_allowed": False,
            "external_egress": False,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/{module_id}/execute")
def run_department_module(module_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    try:
        out = execute_department_module(
            module_id=module_id,
            tenant_id=str(body.get("tenant_id", "pilot-tenant")).strip(),
            project_id=str(body.get("project_id", "proj-default")).strip(),
            title=str(body.get("title", "")).strip(),
            inputs=body.get("inputs", {}) if isinstance(body.get("inputs", {}), dict) else {},
        )
    except DepartmentModuleError as exc:
        return JSONResponse({"outcome": exc.decision, "reason": exc.code}, status_code=400, headers=_NO_STORE)
    return JSONResponse(out, status_code=200, headers=_NO_STORE)
