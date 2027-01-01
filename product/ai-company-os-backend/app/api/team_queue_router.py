"""CompanySession owns the transaction, project row lock and T03 receipt for each dispatch."""
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from app.api.team_queue_runner import drain, running, scope_key
from fastapi.responses import JSONResponse

from app.api.company_session import Session, transactional
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.persistent_team_queue import advance, control, create_job, job_view
from app.engines.model_gateway.local_adapters import ModelAdapterError
from app.engines.model_gateway.queue_models import LocalProfiles
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError


router = APIRouter(prefix="/ai-ceo/queue")
_DEFAULT = LocalProfiles()


def response(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control":"no-store"})


@router.get("")
def list_jobs(request: Request, session: Session, result_id: str | None = None):
    profiles = getattr(request.app.state, "team_models", _DEFAULT)
    owned = [j for j in session.ceo.world.team_queue if j["owner"] == session.principal]
    if result_id is not None:
        if not any(j["id"] == result_id and j["decision_id"] for j in owned):
            return response({"reason":"QUEUE_JOB_NOT_FOUND"}, 404)
        record = next((d for d in session.ceo.directives if d.get("workitem_id") == result_id), None)
        return response({"directive_record":record})
    return response({"profiles":profiles.list(), "jobs":[job_view(j) for j in owned],
                     "running":running(scope_key(request.app, session)), "max_budget":min(session.max_budget, 500000)})


@router.post("/run")
@transactional
def start_batch(request: Request, session: Session, body: dict, tasks: BackgroundTasks):
    key = scope_key(request.app, session)
    if session.ceo.operations_halted or running(key):
        return response({"reason":"QUEUE_UNAVAILABLE"}, 409)
    batch = tuple((j["id"], j["version"], j["budget"]-j["spent"]) for j in session.ceo.world.team_queue
                  if j["owner"] == session.principal and j["state"] == "READY")
    if (not batch or body != {"id":batch[0][0], "version":batch[0][1]}
            or type(body.get("version")) is not int):
        return response({"reason":"QUEUE_STALE_VERSION"}, 409)
    # FastAPI's function-scoped session commits before the background callback starts.
    tasks.add_task(drain, request.app, key, request.headers["authorization"], batch)
    return response({"count":len(batch)})


@router.post("/control")
@transactional
def change_job(session: Session, body: dict):
    if not {"action", "id", "version"} <= set(body) or set(body) - {"action", "id", "version", "budget_micro_usd"}:
        raise HTTPException(422, "QUEUE_CONTROL_INVALID")
    try:
        return response({
            "job": control(
                session,
                body["id"],
                body["version"],
                body["action"],
                budget_micro_usd=body.get("budget_micro_usd"),
            )
        })
    except MultiFloorEngineError as exc:
        return response({"reason": exc.code}, exc.status_code)


@router.post("/dispatch")
@transactional
def dispatch(request: Request, session: Session, body: dict):
    if session.hold or not session.t1_dispatch_authorized or not session.workitem_id:
        return response({"outcome":"HOLD","reason":"DISPATCH_ADMISSION_REQUIRED"}, 202)
    profiles = getattr(request.app.state, "team_models", _DEFAULT)
    budget = body.get("total_budget_micro_usd", min(40000, session.max_budget))
    try:
        if body.get("action") == "enqueue":
            if set(body) - {"action","directive","routing","profile","total_budget_micro_usd","request_id"}:
                raise HTTPException(422, "QUEUE_FIELDS_INVALID")
            from app.api.ceo_command_router import _load_session_playbooks_for_ai_ceo
            playbooks = _load_session_playbooks_for_ai_ceo(session)
            job = create_job(session, profiles, body.get("directive"), body.get("routing"),
                             body.get("profile", "auto"), budget, available_playbooks=playbooks)
            return response({"job":job}, 201)
        if (body.get("action") != "step" or not {"id","version"} <= set(body)
                or set(body) - {"action","id","version","directive","total_budget_micro_usd"}
                or body.get("directive") != f"queue/{body['id']}/{body['version']}"):
            raise HTTPException(422, "QUEUE_STEP_INVALID")
        result = advance(session, profiles, body["id"], body["version"], budget)
        if result.get("directive_record"):
            from app.api.ceo_command_router import _sync_archive_on_dispatch, _sync_operations_meter
            if session.report_skills:
                from app.engines.skill_engine.local_tool_executor import CanonicalToolGateway, ToolSandboxError
                world = session.ceo.world
                report = result["workflow_run"]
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
                    result["report_statistics"] = stats["output"]
                    world._write_audit(
                        entity_type="WORKITEM",
                        entity_id=report["workitem_id"],
                        action="REPORT_TOOL",
                        actor_principal_id=agent_id,
                        reason="text_stats",
                        details=stats["audit"],
                    )
                except ToolSandboxError:
                    pass
            _sync_operations_meter(result.get("workflow_run", {}).get("stages", []))
            _sync_archive_on_dispatch(result)
        return response({
            "job": result["job"],
            "stage": result.get("stage"),
            "budget_paused": bool(result.get("budget_paused")),
            "decision_box_item": result.get("decision_box_item"),
            "directive_record": result.get("directive_record"),
            "report_statistics": result.get("report_statistics"),
        })
    except MultiFloorEngineError as exc:
        return response({"reason":exc.code}, exc.status_code)
    except ModelAdapterError as exc:
        return response({"outcome":"HOLD","reason":exc.code}, 503)
    except ExecutionCoordinatorError as exc:
        return response({"outcome":"HOLD","reason":exc.code}, 409)
