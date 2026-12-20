"""Request-local office state. The host must supply a trusted CompanyPolicy."""
from dataclasses import dataclass, fields
from functools import wraps
import json
import hashlib
from typing import Annotated, Callable

from fastapi import Depends, HTTPException, Request
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.ceo_command_engine import CeoCommandService
from app.core.orchestrator.multi_agent_system import MultiFloorWorldService
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError, authorize_and_persist_workitem_atomic, authorize_human_action_for_write, verify_db_clock_session_before_commit,
)
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03WorkItemPersistCommand
from app.engines.office_engine.postgres_multi_floor_store import _apply_scope, _emit_outbox, _write_audit


@dataclass(frozen=True)
class CompanyPolicy:
    connect: Callable
    scope: T03Scope
    project: str
    issuer: str
    h01: str
    max_parallel: int
    max_stage_tokens: int
    max_budget_micro_usd: int
    # Trusted project registry resolves the current published plan and entitlement.
    bind_workitem: Callable
    max_company_budget_micro_usd: int | None = None
    max_project_budget_micro_usd: int | None = None
    max_agent_budget_micro_usd: int | None = None
    max_task_budget_micro_usd: int | None = None
    authorize_dispatch: Callable | None = None


@dataclass
class CompanySession:
    ceo: CeoCommandService
    principal: str
    max_parallel: int
    max_stage_tokens: int

    max_budget: int = 40000
    workitem_id: str | None = None
    hold: bool = False
    rejected: bool = False
    max_agent_budget: int | None = None
    max_task_budget: int | None = None
    t1_dispatch_authorized: bool = False

    def check_limits(self, parallel, tokens):
        if not 1 <= parallel <= self.max_parallel or tokens > self.max_stage_tokens:
            raise HTTPException(403, "COMPANY_LIMIT")


def snapshot(ceo):
    world = {f.name: getattr(ceo.world, f.name) for f in fields(ceo.world) if f.name != "_lock"}
    for name in ("rooms", "stations"):
        world[name] = [[*key, value] for key, value in world[name].items()]
    return json.dumps(dict(version=1, world=world, hired=ceo.hired_catalog_map,
                           directives=ceo.directives, pending=ceo.pending_workitems, decisions=ceo.decisions), allow_nan=False)


def restore(data, scope):
    world = MultiFloorWorldService(tenant_id=scope.tenant_id, company_id=scope.company_id,
                                   environment_id=scope.environment_id)
    ceo = CeoCommandService(world=world)
    if data is None:
        return ceo
    state = data["world"]
    if data["version"] != 1 or any(state[k] != getattr(scope, k)
            for k in ("tenant_id", "company_id", "environment_id")):
        raise ValueError("COMPANY_SCOPE")
    for field in fields(world):
        key = field.name
        if key == "_lock" or key not in state:
            continue
        value = state[key]
        if key in ("rooms", "stations"):
            value = {(a, b): item for a, b, item in value}
        setattr(world, key, value)
    ceo.hired_catalog_map = data["hired"]
    ceo.directives = data["directives"]
    ceo.pending_workitems = data["pending"]
    ceo.decisions = data["decisions"]
    return ceo


def append_changes(cur, scope, project, world, previous):
    # Shared office tables are company scoped. Keep project payloads behind project RLS.
    prefix = hashlib.sha256(project.encode()).hexdigest()
    event_start, audit_start = previous
    for event in world.outbox[event_start:]:
        _emit_outbox(cur, scope=scope, event_id=prefix + "-" + event["event_id"],
                     world_id=prefix + "-" + world.world_id, floor_id=None,
                     layout_revision=event["layout_revision"], event_type=event["event_type"],
                     visibility_scope="RESTRICTED", payload={"project_ref": prefix, "seq": event["seq"]})
    for entry in world.audit_log[audit_start:]:
        _write_audit(cur, scope=scope, audit_id=prefix + "-" + entry["audit_id"],
                     entity_type=entry["entity_type"], entity_id=prefix + "-" + entry["audit_id"],
                     action=entry["action"], actor_principal_id=entry["actor_principal_id"],
                     layout_revision=entry["layout_revision"], reason="PROJECT_AUDIT_REFERENCE",
                     details={"project_ref": prefix, "audit_ref": entry["audit_id"]})


def transactional(endpoint):
    """A rejected JSONResponse must not commit partial changes."""
    @wraps(endpoint)
    def handle(*args, **kwargs):
        response = endpoint(*args, **kwargs)
        kwargs["session"].rejected = response.status_code >= 400
        return response
    return handle


async def capture_payload(request: Request):
    if request.scope["route"].path.endswith(("/dispatch", "/execute")):
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "INVALID_BODY")
        request.state.company_payload = body


def company_session(request: Request, _payload=Depends(capture_payload)):
    policy = getattr(request.app.state, "company_policy", None)
    auth = request.headers.getlist("authorization")
    if len(auth) != 1 or not auth[0].startswith("Bearer ") or not auth[0][7:].strip():
        raise HTTPException(401, "SESSION_REQUIRED")
    if not isinstance(policy, CompanyPolicy):
        raise HTTPException(503, "COMPANY_POLICY_REQUIRED")
    scope = policy.scope
    key = (scope.tenant_id, scope.company_id, scope.environment_id, policy.project)
    route = request.scope["route"].path
    write = request.method == "POST" and not route.endswith(("/recommend", "/route"))
    try:
        with policy.connect() as db:
            if db.autocommit:
                raise HTTPException(503, "TRANSACTION_REQUIRED")
            with db.cursor() as cur:
                _apply_scope(cur, scope)
                cur.execute("SELECT set_config('app.project_id', %s, true)", (policy.project,))
                cur.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
                ctx = authorize_human_action_for_write(
                    cur, scope=scope, credential=auth[0][7:], project_id=policy.project,
                    action="CREATE" if write else "READ", now_epoch=cur.fetchone()[0],
                    expected_issuer_ref=policy.issuer)
                if (ctx.scope != scope or ctx.project_id != policy.project or
                        ctx.principal_kind != "HUMAN" or ctx.role_name != "CEO" or not policy.h01 or ctx.principal_id != policy.h01):
                    raise HTTPException(403, "COMPANY_DENIED")
                cur.execute("INSERT INTO company_world VALUES (%s,%s,%s,%s,0,NULL) ON CONFLICT DO NOTHING", key)
                cur.execute("SELECT revision, state FROM company_world WHERE "
                            "(tenant_id,company_id,environment_id,project_id)=(%s,%s,%s,%s) FOR UPDATE", key)
                revision, data = cur.fetchone()
                ceo = restore(data, scope)
                if data and ceo.world.project_id != policy.project:
                    raise HTTPException(403, "PROJECT_MISMATCH")
                ceo.world.project_id = policy.project
                previous = (len(ceo.world.outbox), len(ceo.world.audit_log)) if data else (0, 0)
                session = CompanySession(ceo, ctx.principal_id, policy.max_parallel,
                                         policy.max_stage_tokens, policy.max_budget_micro_usd,
                                         max_agent_budget=policy.max_agent_budget_micro_usd,
                                         max_task_budget=policy.max_task_budget_micro_usd)
                if route.endswith(("/dispatch", "/execute")):
                    # The canonical receipt is HOLD until separate dispatch admission.
                    payload = request.state.company_payload
                    key_name = "directive" if route.endswith("/dispatch") else "user_request"
                    instruction = payload.get(key_name)
                    if type(instruction) is not str or not instruction.strip() or len(instruction) > 2000:
                        raise HTTPException(422, "INVALID_INSTRUCTION")
                    if any(k in payload for k in ("tenant_id", "company_id", "project_id",
                            "grant", "authz_revision", "issuer_ref", "principal_id", "session_id")):
                        raise HTTPException(403, "SERVER_SCOPE_REQUIRED")
                    for field, minimum, maximum in (
                        ("concurrent_run_quota", 1, min(8, policy.max_parallel)),
                        ("max_output_tokens_per_stage", 16, min(256, policy.max_stage_tokens)),
                        ("total_budget_micro_usd", 100, min(500000, policy.max_budget_micro_usd)),
                    ):
                        if field in payload and (type(payload[field]) is not int or
                                                 not minimum <= payload[field] <= maximum):
                            raise HTTPException(403, "COMPANY_LIMIT")
                    requested_budget = payload.get("total_budget_micro_usd", min(40000, policy.max_budget_micro_usd))
                    try:
                        ceo.world.check_cumulative_budget(
                            project_id=policy.project,
                            requested_micro_usd=requested_budget,
                            company_limit=policy.max_company_budget_micro_usd,
                            project_limit=policy.max_project_budget_micro_usd,
                        )
                    except ExecutionCoordinatorError as exc:
                        raise HTTPException(403, exc.code) from None
                    digest = "sha256:" + hashlib.sha256(json.dumps([route, payload], sort_keys=True,
                                            allow_nan=False).encode()).hexdigest()
                    cmd = policy.bind_workitem(ctx, digest, payload)
                    if (type(cmd) is not T03WorkItemPersistCommand or cmd.project_id != policy.project
                            or cmd.scope != scope or cmd.request_digest != digest):
                        raise HTTPException(403, "WORKITEM_BINDING")
                    cur.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
                    _, receipt = authorize_and_persist_workitem_atomic(
                        cur, scope=scope, credential=auth[0][7:], now_epoch=cur.fetchone()[0],
                        expected_issuer_ref=policy.issuer, command=cmd)
                    if receipt.workitem_id != cmd.workitem_id or receipt.request_digest != digest:
                        raise HTTPException(409, "RECEIPT_MISMATCH")
                    dispatch_allowed = bool(receipt.dispatch_allowed)
                    if not dispatch_allowed and policy.authorize_dispatch is not None:
                        dispatch_allowed = bool(policy.authorize_dispatch(cur, ctx, receipt, payload))
                    session.workitem_id = receipt.workitem_id
                    session.hold = not dispatch_allowed or receipt.idempotent_replay
                    session.t1_dispatch_authorized = not session.hold
                    if session.hold and not receipt.idempotent_replay:
                        ceo.pending_workitems[receipt.workitem_id] = {
                            "workitem_id": receipt.workitem_id, "outcome": "HOLD",
                            "request_digest": digest, "event_id": receipt.event_id,
                            "directive": payload.get("directive", payload.get("user_request"))}
                yield session
                if session.rejected:
                    db.rollback()
                    return
                if write:
                    append_changes(cur, scope, policy.project, ceo.world, previous)
                    cur.execute("UPDATE company_world SET state=%s::jsonb, revision=revision+1 WHERE "
                                "(tenant_id,company_id,environment_id,project_id)=(%s,%s,%s,%s)",
                                (snapshot(ceo), *key))
                    if cur.rowcount != 1:
                        raise HTTPException(409, "COMPANY_CONFLICT")
                    cur.execute("INSERT INTO company_journal VALUES (%s,%s,%s,%s,%s,%s,%s,clock_timestamp())",
                                (*key, revision+1, ctx.principal_id, request.scope["route"].path))
                verify_db_clock_session_before_commit(cur, scope=scope, session_id=ctx.session_id,
                    expected_authz_revision=int(ctx.authz_revision.removeprefix("authz-v")))
    except T02AuthzDeniedError:
        raise HTTPException(403, "COMPANY_DENIED") from None


Session = Annotated[CompanySession, Depends(company_session, scope="function")]
