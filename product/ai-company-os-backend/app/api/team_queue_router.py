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
    if set(body) != {"action","id","version"}:
        raise HTTPException(422, "QUEUE_CONTROL_INVALID")
    try:
        return response({"job":control(session, body["id"], body["version"], body["action"])})
    except MultiFloorEngineError as exc:
        return response({"reason":exc.code}, exc.status_code)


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
            job = create_job(session, profiles, body.get("directive"), body.get("routing"),
                             body.get("profile", "auto"), budget)
            return response({"job":job}, 201)
        if (body.get("action") != "step" or not {"id","version"} <= set(body)
                or set(body) - {"action","id","version","directive","total_budget_micro_usd"}
                or body.get("directive") != f"queue/{body['id']}/{body['version']}"):
            raise HTTPException(422, "QUEUE_STEP_INVALID")
        result = advance(session, profiles, body["id"], body["version"], budget)
        return response({"job":result["job"], "stage":result["stage"],
                         "directive_record":result.get("directive_record")})
    except MultiFloorEngineError as exc:
        return response({"reason":exc.code}, exc.status_code)
    except ModelAdapterError as exc:
        return response({"outcome":"HOLD","reason":exc.code}, 503)
    except ExecutionCoordinatorError as exc:
        return response({"outcome":"HOLD","reason":exc.code}, 409)
