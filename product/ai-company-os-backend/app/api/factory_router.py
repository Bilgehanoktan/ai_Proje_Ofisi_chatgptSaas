"""FastAPI router for AI CEO Software & Project Factory (Faz 5-7)."""
from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response

from app.api.company_session import Session, transactional
from app.core.orchestrator.project_factory import (
    apply_factory_run,
    reject_factory_run,
    rollback_factory_run,
    run_project_factory,
)
from app.engines.model_gateway.local_adapters import ModelAdapterError
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError


router = APIRouter(prefix="/factory")
_NO_STORE = {"Cache-Control": "no-store"}
_PREVIEW_CSP = "default-src 'self' 'unsafe-inline'; connect-src 'none'; img-src 'self' data:; frame-ancestors 'self'"
_ALLOWED_PREVIEW_EXTS = frozenset({".html", ".css", ".js", ".svg", ".txt", ".md", ".json"})


def _public_run_view(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": run["run_id"],
        "goal": run["goal"],
        "project_mode": run["project_mode"],
        "worktype_id": run["worktype_id"],
        "status": run["status"],
        "preview_url": run.get("preview_url"),
        "departments_count": run.get("departments_count", 0),
        "agents_count": run.get("agents_count", 0),
        "files": run.get("files", []),
        "manifest": run.get("manifest", {}),
        "unified_diff": run.get("unified_diff", ""),
        "verification_report": run.get("verification_report", {}),
        "security_report": run.get("security_report", {}),
        "rollback_plan": {
            "strategy": run.get("rollback_plan", {}).get("strategy"),
            "apply_target_dir": run.get("rollback_plan", {}).get("apply_target_dir"),
            "schema_impact": run.get("rollback_plan", {}).get("schema_impact"),
            "manifest_digest": run.get("rollback_plan", {}).get("manifest_digest"),
        },
        "decision_id": run.get("decision_id"),
        "external_publish_requested": bool(run.get("external_publish_requested")),
        "created_at_epoch": run.get("created_at_epoch"),
    }


@router.get("/runs")
def list_factory_runs(session: Session) -> JSONResponse:
    runs = session.ceo.operations_state.get("factory_runs") or []
    owned = [_public_run_view(r) for r in reversed(runs) if r.get("owner") in (None, session.principal)]
    return JSONResponse({"runs": owned, "count": len(owned)}, headers=_NO_STORE)


@router.get("/runs/{run_id}")
def get_factory_run(session: Session, run_id: str) -> JSONResponse:
    runs = session.ceo.operations_state.get("factory_runs") or []
    run = next((r for r in runs if r.get("run_id") == run_id), None)
    if not run:
        return JSONResponse({"reason": "FACTORY_RUN_NOT_FOUND"}, status_code=404, headers=_NO_STORE)
    return JSONResponse({"run": _public_run_view(run)}, headers=_NO_STORE)


@router.get("/runs/{run_id}/preview/{file_path:path}")
def preview_factory_file(session: Session, run_id: str, file_path: str) -> Response:
    runs = session.ceo.operations_state.get("factory_runs") or []
    run = next((r for r in runs if r.get("run_id") == run_id), None)
    if not run:
        raise HTTPException(404, "FACTORY_RUN_NOT_FOUND")
    cleaned = file_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in cleaned or ":" in cleaned or ".trash" in cleaned.lower():
        raise HTTPException(403, "PREVIEW_PATH_FORBIDDEN")
    sandbox_root = Path(run["sandbox_root"]).resolve()
    target = (sandbox_root / cleaned).resolve()
    if not target.is_relative_to(sandbox_root) or target == sandbox_root:
        raise HTTPException(403, "PREVIEW_PATH_FORBIDDEN")
    if target.suffix.lower() not in _ALLOWED_PREVIEW_EXTS:
        raise HTTPException(403, "PREVIEW_EXTENSION_FORBIDDEN")
    if not target.is_file():
        raise HTTPException(404, "PREVIEW_FILE_NOT_FOUND")
    mime, _ = mimetypes.guess_type(target.name)
    content_type = mime or "text/plain; charset=utf-8"
    if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
        content_type = f"{content_type}; charset=utf-8"
    return Response(
        content=target.read_bytes(),
        media_type=content_type,
        headers={
            "Content-Security-Policy": _PREVIEW_CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/runs")
@transactional
def create_factory_run(session: Session, body: dict) -> JSONResponse:
    if session.hold or not session.t1_dispatch_authorized:
        return JSONResponse({"outcome": "HOLD", "reason": "DISPATCH_ADMISSION_REQUIRED"}, status_code=202, headers=_NO_STORE)
    allowed_fields = {"goal", "routing", "mode", "model_name"}
    if not isinstance(body, dict) or set(body) - allowed_fields:
        raise HTTPException(422, "FACTORY_REQUEST_INVALID")
    try:
        out = run_project_factory(
            ceo=session.ceo,
            goal=body.get("goal", ""),
            routing=body.get("routing"),
            mode=str(body.get("mode", "auto")),
            model_name=body.get("model_name"),
            principal=session.principal,
        )
        return JSONResponse(
            {"run": _public_run_view(out["run"]), "decision_box_item": out["decision_box_item"]},
            status_code=201,
            headers=_NO_STORE,
        )
    except MultiFloorEngineError as exc:
        return JSONResponse({"reason": exc.code}, status_code=exc.status_code, headers=_NO_STORE)
    except ModelAdapterError as exc:
        return JSONResponse({"outcome": "HOLD", "reason": exc.code}, status_code=503, headers=_NO_STORE)


@router.post("/runs/{run_id}/apply")
@transactional
def apply_run(session: Session, run_id: str, body: dict) -> JSONResponse:
    if not isinstance(body, dict) or set(body) - {"rationale"}:
        raise HTTPException(422, "FACTORY_APPLY_INVALID")
    try:
        run = apply_factory_run(session.ceo, run_id, principal=session.principal, rationale=str(body.get("rationale", "")))
        return JSONResponse({"run": _public_run_view(run)}, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return JSONResponse({"reason": exc.code}, status_code=exc.status_code, headers=_NO_STORE)


@router.post("/runs/{run_id}/rollback")
@transactional
def rollback_run(session: Session, run_id: str, body: dict) -> JSONResponse:
    if not isinstance(body, dict) or set(body) - {"rationale"}:
        raise HTTPException(422, "FACTORY_ROLLBACK_INVALID")
    try:
        run = rollback_factory_run(session.ceo, run_id, principal=session.principal, rationale=str(body.get("rationale", "")))
        return JSONResponse({"run": _public_run_view(run)}, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return JSONResponse({"reason": exc.code}, status_code=exc.status_code, headers=_NO_STORE)


@router.post("/runs/{run_id}/reject")
@transactional
def reject_run(session: Session, run_id: str, body: dict) -> JSONResponse:
    if not isinstance(body, dict) or set(body) - {"rationale", "request_revision"}:
        raise HTTPException(422, "FACTORY_REJECT_INVALID")
    try:
        run = reject_factory_run(
            session.ceo,
            run_id,
            principal=session.principal,
            rationale=str(body.get("rationale", "")),
            request_revision=bool(body.get("request_revision", False)),
        )
        return JSONResponse({"run": _public_run_view(run)}, headers=_NO_STORE)
    except MultiFloorEngineError as exc:
        return JSONResponse({"reason": exc.code}, status_code=exc.status_code, headers=_NO_STORE)
