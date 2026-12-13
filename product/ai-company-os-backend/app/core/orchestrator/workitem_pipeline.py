"""Connected D0 WorkItem Vertical Pipeline (E06-04/08 -> E02 -> E03 -> E04 -> E05 -> E08).

Wires existing product engines together over a SINGLE shared WorkItem identity,
canonical plan revision, and scope without bypassing any fail-closed HOLD boundary:
  1. E06-04/08: app.core.iam_session + app.core.orchestrator.research_command_review
  2. E02:       Optional physical PostgreSQL t03_a1_candidate WorkItem persistence + readback
  3. E03:       app.core.orchestrator.engine + readiness.ready_tasks + scheduler_review.inspect_schedule
  4. E04:       Shared AgentRun Scope -> app.engines.model_gateway (router, cost_estimator, DisabledModelGateway)
  5. E05:       Shared Scope/AdapterPin -> app.engines.skill_engine.resolver + app.engines.memory_engine.snapshot_store
  6. E08:       Cross-stage causal consistency verification & deterministic evidence digest
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any, Callable

from app.core.agent_runtime.lifecycle import RunObservation, RunState, Scope
from app.core.agent_runtime.scheduler_review import inspect_schedule
from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionObservation
from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.readiness import ready_tasks
from app.core.orchestrator.research_command_review import (
    bind_research_command,
    bind_research_publication_draft,
)
from app.core.runtime_preview import Scope as PreviewScope
from app.core.transaction.readback_review import (
    WorkItemReadbackPin,
    WorkItemRoleReadback,
    inspect_workitem_authority_readback,
)
from app.core.transaction.review import WorkItemRequestDraft, WorkItemScopeDraft, inspect_workitem_request
from app.engines.memory_engine.snapshot_store import (
    Snapshot,
    create_store,
    inspect_stored_memory,
    publish_snapshot,
)
from app.engines.model_gateway.capability_resolver import CapabilityQuery
from app.engines.model_gateway.cost_estimator import CostProfile, cost_digest, estimate_cost
from app.engines.model_gateway.gateway import DisabledModelGateway
from app.engines.model_gateway.profile_registry import ModelProfile, catalog_digest, profile_digest
from app.engines.model_gateway.provider_contract import ProviderKind
from app.engines.model_gateway.registry import AdapterPin
from app.engines.model_gateway.router import (
    RouteMetric,
    RoutePolicy,
    inspect_route,
    metrics_digest,
    policy_digest,
)
from app.engines.skill_engine.manifest_review import SkillManifestSample
from app.engines.skill_engine.resolver import SourcePin, inspect_capabilities


def _sha256_hex(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ConnectedWorkItemResult:
    workitem_id: str
    creation_anchor: str
    tenant_id: str
    company_id: str
    environment_id: str
    project_ref: str
    plan_revision: str
    root_task_id: str
    run_id: str
    stages: dict[str, Any]
    evidence_digest: str
    decision: str = "HOLD"
    dispatch_allowed: bool = False
    grant_allowed: bool = False
    spend_allowed: bool = False
    retrieval_allowed: bool = False


def verify_scheduler_agent_root_run(
    sched_observations: tuple[RunObservation, ...],
    agent_scope: Scope,
) -> None:
    """Enforce exact root run_id equality between Scheduler root task observation and AgentRun Scope."""
    root_obs = [obs for obs in sched_observations if obs.scope.task_id == agent_scope.task_id]
    if len(root_obs) != 1:
        raise ValueError("WORKITEM_SCHEDULER_ROOT_TASK_OBSERVATION_MISSING")
    if root_obs[0].scope.run_id != agent_scope.run_id:
        raise ValueError(
            f"WORKITEM_SCHEDULER_AGENT_RUN_ID_MISMATCH:"
            f"scheduler={root_obs[0].scope.run_id} agent={agent_scope.run_id}"
        )


def run_connected_workitem_pipeline(
    *,
    session_resolver: D0SessionResolver,
    human_secret: str,
    raw_command_body: bytes,
    idempotency_key: str,
    project_ref: str,
    retained_plan: dict[str, Any],
    publication_package_bytes: bytes,
    memory_db_path: Path,
    memory_snapshot_builder: Callable[[Scope], tuple[Snapshot, Any, Any, Any]],
    pg_persist_hook: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    authority_readback_provider: Callable[
        [WorkItemRequestDraft],
        tuple[WorkItemReadbackPin | None, WorkItemReadbackPin | None, tuple[WorkItemRoleReadback, ...], bool],
    ] | None = None,
    project_revision: str = "project-v1",
    max_body_bytes: int = 4096,
) -> ConnectedWorkItemResult:
    """Execute all 6 product engine stages over ONE shared WorkItem identity."""
    # --- Stage 1 (E06-04/08): Synthetic HUMAN session + D0 Research command + Publication Draft ---
    if type(session_resolver) is not D0SessionResolver:
        raise PermissionError("WORKITEM_PIPELINE_HUMAN_SESSION_DENIED")
    iam_obs = session_resolver.resolve(human_secret, expected_scope=D0_SCOPE)
    if (
        type(iam_obs) is not SessionObservation
        or iam_obs.kind != "HUMAN"
        or iam_obs.scope != D0_SCOPE
        or iam_obs.agent_instance_id is not None
        or iam_obs.decision != "HOLD"
        or iam_obs.grant_allowed is not False
        or iam_obs.dispatch_allowed is not False
    ):
        raise PermissionError("WORKITEM_PIPELINE_HUMAN_SESSION_DENIED")

    # A legacy binder must never silently reopen the command review path.
    try:
        review_flag = inspect.signature(bind_research_command).parameters.get("d0_review_only")
    except (TypeError, ValueError) as exc:
        raise ValueError("WORKITEM_COMMAND_BINDER_VERSION_HOLD") from exc
    if (review_flag is None or review_flag.kind is not inspect.Parameter.KEYWORD_ONLY
            or review_flag.default is not False):
        raise ValueError("WORKITEM_COMMAND_BINDER_VERSION_HOLD")
    approved_revision = canonical_plan(retained_plan)["revision"]
    cmd_binding = bind_research_command(
        raw_command_body,
        idempotency_key,
        max_body_bytes=max_body_bytes,
        project_ref=project_ref,
        approved_revision=approved_revision,
        retained_plan=retained_plan,
        d0_review_only=True,
    )
    if cmd_binding.decision != "HOLD" or cmd_binding.committed or cmd_binding.dispatch_allowed:
        raise ValueError("WORKITEM_COMMAND_INVARIANT_VIOLATION")

    scope_draft = WorkItemScopeDraft(
        D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], cmd_binding.project_ref, iam_obs.principal_id
    )
    _pub_candidate, workitem_draft = bind_research_publication_draft(
        cmd_binding,
        publication_package_bytes,
        retained_plan,
        scope_draft,
        project_revision=project_revision,
        workowner_ref="demo-owner",
    )
    req_review = inspect_workitem_request(workitem_draft)
    if req_review.decision != "HOLD" or not req_review.structural_match or req_review.commit_allowed:
        raise ValueError("WORKITEM_REQUEST_REVIEW_INVARIANT_VIOLATION")

    authority_readback_reason = "NOT_PROVIDED_HOLD"
    authority_readback_workitem_id: str | None = None
    authority_readback_event_id: str | None = None
    authority_readback_project_revision: str | None = None
    authority_readback_scope_binding_revision: str | None = None
    if authority_readback_provider is not None:
        exp_pin, obs_pin, role_rows, outcome_unknown = authority_readback_provider(workitem_draft)
        rb_review = inspect_workitem_authority_readback(
            workitem_draft,
            exp_pin,
            obs_pin,
            role_rows,
            outcome_unknown=outcome_unknown,
        )
        if rb_review.commit_allowed or not rb_review.structural_match:
            raise ValueError(f"WORKITEM_CANONICAL_READBACK_HOLD:{rb_review.reason}")
        authority_readback_reason = rb_review.reason
        if obs_pin is not None:
            authority_readback_workitem_id = obs_pin.request_id
            if obs_pin.authorities is not None:
                authority_readback_project_revision = obs_pin.authorities.project.revision
                authority_readback_scope_binding_revision = obs_pin.authorities.binding.revision
        event_row = next((r for r in role_rows if r.role == "EVENT"), None)
        if event_row is not None:
            authority_readback_event_id = event_row.event_ref

    # Derive deterministic scoped WorkItem identity & creation anchor
    creation_anchor = _sha256_hex(
        f"{D0_SCOPE[0]}:{D0_SCOPE[1]}:{D0_SCOPE[2]}:{cmd_binding.project_ref}:"
        f"{cmd_binding.plan_revision}:{cmd_binding.idempotency_key}:{iam_obs.principal_id}"
    )
    workitem_id = f"wi-{creation_anchor[7:19]}"
    run_id = f"demo-{workitem_id}"

    # Even a consistent six-role readback must match this request and session.
    if authority_readback_provider is not None:
        if authority_readback_workitem_id != workitem_id:
            raise ValueError("WORKITEM_READBACK_ID_MISMATCH_HOLD")
        if obs_pin.session_ref != iam_obs.session_id:
            raise PermissionError("WORKITEM_READBACK_SESSION_MISMATCH_HOLD")
    # An intervening readback may outlive the synthetic HUMAN observation.
    # Recheck the entire D0 observation before the optional persistence hook.
    if session_resolver.resolve(human_secret, expected_scope=D0_SCOPE) != iam_obs:
        raise PermissionError("WORKITEM_PIPELINE_HUMAN_SESSION_CHANGED_HOLD")

    # --- Stage 2 (E02): Optional Physical PostgreSQL Persistence (same workitem_id & full scope integrity) ---
    pg_expected = {
        "workitem_id": workitem_id,
        "creation_anchor": creation_anchor,
        "tenant_id": D0_SCOPE[0],
        "company_id": D0_SCOPE[1],
        "environment_id": D0_SCOPE[2],
        "project_ref": cmd_binding.project_ref,
        "plan_revision": cmd_binding.plan_revision,
        "idempotency_key": cmd_binding.idempotency_key,
    }
    pg_stage: dict[str, Any]
    if pg_persist_hook is not None:
        pg_stage = pg_persist_hook({
            **pg_expected,
            "principal_id": iam_obs.principal_id,
            "session_id": iam_obs.session_id,
        })
        for field_name, expected_val in pg_expected.items():
            if pg_stage.get(field_name) != expected_val:
                raise ValueError(f"WORKITEM_PG_INTEGRITY_MISMATCH:{field_name}")
    else:
        pg_stage = {"mode": "IN_MEMORY_REVIEW_ONLY", **pg_expected}

    # --- Stage 3 (E03): Same workitem_id -> Plan -> DAG Readiness -> Scheduler ---
    initial_states = {t["id"]: RunState.QUEUED for t in retained_plan["tasks"]}
    ready = ready_tasks(retained_plan, initial_states)
    if not ready or ready[0] != cmd_binding.root_task_id:
        raise ValueError(f"WORKITEM_DAG_ROOT_MISMATCH: ready={ready}, root={cmd_binding.root_task_id}")

    _agent_roles = frozenset({"orchestrator", "research", "engineer", "qa"})
    sched_observations = tuple(
        RunObservation(
            Scope(
                D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], cmd_binding.plan_revision,
                t["id"], run_id if t["id"] == ready[0] else f"{run_id}-{t['id']}",
                "demo-agent", iam_obs.principal_id,
            ),
            RunState.QUEUED, 0, 0,
        )
        for t in retained_plan["tasks"]
        if t.get("role") in _agent_roles
    )
    sched_review = inspect_schedule(retained_plan, sched_observations)

    # --- Stage 4 (E04): Same workitem_id & root_task_id -> AgentRun Scope -> Model Gateway ---
    agent_scope = Scope(
        D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], cmd_binding.plan_revision,
        ready[0], run_id, "demo-agent", iam_obs.principal_id,
    )
    verify_scheduler_agent_root_run(sched_observations, agent_scope)
    adapter_a = AdapterPin(agent_scope, "demo-model", "v1", "b" * 64, ("text", "demo-tool"), ())
    adapter_b = replace(adapter_a, adapter_id="demo-fallback")
    registry = (adapter_a, adapter_b)
    prof_a = ModelProfile(
        adapter_a, ProviderKind.SAMPLE, "sample-a", "v1", 100, 20,
        ("synthetic",), ("local",), ("routine",), "cost-a", "latency-a",
    )
    prof_b = replace(prof_a, adapter=adapter_b, model_id="sample-b", cost_profile_ref="cost-b", latency_profile_ref="latency-b")
    profiles = (prof_a, prof_b)
    prof_keys = tuple(profile_digest(p, registry) for p in profiles)
    cap_query = CapabilityQuery(agent_scope, ("text",), "synthetic", "local", "routine", 40, 10)
    cost_prof = CostProfile(prof_keys[0], "cost-a", "USD", 100, 10, 20, 1)
    metrics = (
        RouteMetric(prof_keys[0], cost_prof, "latency-a", 40),
        RouteMetric(prof_keys[1], replace(cost_prof, profile_digest=prof_keys[1], reference="cost-b", input_minor=20), "latency-b", 20),
    )
    route_policy = RoutePolicy(
        agent_scope, "policy-v1", catalog_digest(profiles, registry, agent_scope),
        prof_keys, metrics_digest(metrics), "USD", 30, 100, 2, 3,
    )
    route_review = inspect_route(
        query=cap_query, profiles=profiles, registry=registry, policy=route_policy,
        expected_policy_pin=policy_digest(route_policy), metrics=metrics,
        current_policy_epoch=2, current_witness_epoch=3,
    )
    cost_est = estimate_cost(cost_prof, cost_digest(cost_prof), prof_keys[0], "cost-a", "USD", 40, 10)
    gateway = DisabledModelGateway()
    if route_review.decision != "HOLD" or route_review.provider_call_allowed or route_review.spend_allowed:
        raise ValueError("WORKITEM_MODEL_GATEWAY_INVARIANT_VIOLATION")

    # --- Stage 5 (E05): Same workitem_id / AgentRun Scope -> Skill Engine -> Memory Engine ---
    skill_scope = PreviewScope(
        agent_scope.tenant_id, agent_scope.company_id, agent_scope.environment_id,
        agent_scope.plan_revision, agent_scope.task_id, agent_scope.run_id,
        agent_scope.agent_instance_id, agent_scope.principal_id,
    )
    skill_adapter = AdapterPin(skill_scope, adapter_a.adapter_id, adapter_a.revision, adapter_a.adapter_digest, ("demo-tool",), ())
    skill_manifest = SkillManifestSample(skill_scope, "demo-skill", "v1", "b" * 64, "c" * 64, "d" * 64, ("demo-tool",))
    skill_src = SourcePin("demo-source", "v1", "b" * 64, "license-ref", "custody-ref")
    skill_review = inspect_capabilities(
        skill_manifest, skill_manifest, skill_scope, skill_src, skill_src,
        skill_adapter, (skill_adapter,), ("demo-tool",), ("demo-tool",),
    )
    if skill_review.status != "QUARANTINED" or skill_review.enabled or skill_review.diagnostic_overlap != ("demo-tool",):
        raise ValueError("WORKITEM_SKILL_INVARIANT_VIOLATION")

    mem_snapshot, mem_run, mem_lease, mem_clock = memory_snapshot_builder(agent_scope)
    # AG-05: Enforce real AgentRun scope binding on MemoryEngine Run (no decoupled fixture run)
    mem_scope = getattr(mem_run, "scope", None)
    for attr in ("tenant_id", "company_id", "environment_id", "plan_revision", "task_id", "run_id", "principal_id"):
        if getattr(mem_scope, attr, None) != getattr(agent_scope, attr):
            raise ValueError(f"WORKITEM_MEMORY_SCOPE_MISMATCH:{attr}")
    create_store(memory_db_path)
    mem_pin = publish_snapshot(memory_db_path, mem_snapshot, None)
    mem_review = inspect_stored_memory(
        path=memory_db_path, expected=mem_pin, run=mem_run,
        lease=mem_lease, lease_reference=mem_lease, clock=mem_clock,
    )
    if mem_review.retrieval_allowed or mem_review.release_allowed or hasattr(mem_review, "raw"):
        raise ValueError("WORKITEM_MEMORY_INVARIANT_VIOLATION")

    # --- Stage 6 (E08): Unified Cross-Stage Causal Consistency & Evidence Digest ---
    task_run_chain = [
        {
            "workitem_id": workitem_id,
            "task_id": obs.scope.task_id,
            "run_id": obs.scope.run_id,
            "plan_revision": obs.scope.plan_revision,
        }
        for obs in sched_observations
    ]
    stages = {
        "E06_iam_ceo_command": {
            "principal_id": iam_obs.principal_id,
            "session_kind": iam_obs.kind,
            "workitem_id": workitem_id,
            "creation_anchor": creation_anchor,
            "idempotency_key": cmd_binding.idempotency_key,
            "plan_revision": cmd_binding.plan_revision,
            "root_task_id": cmd_binding.root_task_id,
            "command_decision": cmd_binding.decision,
            "request_review_decision": req_review.decision,
            "authority_readback_reason": authority_readback_reason,
            "authority_readback_workitem_id": authority_readback_workitem_id,
            "authority_readback_event_id": authority_readback_event_id,
            "authority_readback_project_revision": authority_readback_project_revision,
            "authority_readback_scope_binding_revision": authority_readback_scope_binding_revision,
            "structural_match": req_review.structural_match,
            "commit_allowed": req_review.commit_allowed,
            "dispatch_allowed": cmd_binding.dispatch_allowed,
            "status": "PASS",
        },
        "E02_physical_workitem": pg_stage,
        "E03_plan_dag_scheduler": {
            "workitem_id": workitem_id,
            "plan_revision": cmd_binding.plan_revision,
            "approved_revision": approved_revision,
            "root_task_id": cmd_binding.root_task_id,
            "ready_tasks": list(ready),
            "scheduler_decision": getattr(sched_review, "decision", str(sched_review)),
            "status": "PASS",
        },
        "E04_agentrun_model_gateway": {
            "workitem_id": workitem_id,
            "run_id": agent_scope.run_id,
            "task_id": agent_scope.task_id,
            "plan_revision": agent_scope.plan_revision,
            "task_run_chain": task_run_chain,
            "route_decision": route_review.decision,
            "estimated_cost_minor": cost_est.estimated_minor,
            "gateway_class": type(gateway).__name__,
            "provider_call_allowed": route_review.provider_call_allowed,
            "spend_allowed": route_review.spend_allowed,
            "status": "PASS",
        },
        "E05_skill_memory": {
            "workitem_id": workitem_id,
            "run_id": skill_scope.run_id,
            "skill_status": skill_review.status,
            "skill_diagnostic_overlap": list(skill_review.diagnostic_overlap),
            "skill_enabled": skill_review.enabled,
            "memory_pin_digest": getattr(mem_pin, "digest", str(mem_pin)),
            "memory_retrieval_allowed": mem_review.retrieval_allowed,
            "memory_release_allowed": mem_review.release_allowed,
            "status": "PASS",
        },
    }
    evidence_digest = _sha256_hex(json.dumps(stages, sort_keys=True, separators=(",", ":")))
    return ConnectedWorkItemResult(
        workitem_id=workitem_id,
        creation_anchor=creation_anchor,
        tenant_id=D0_SCOPE[0],
        company_id=D0_SCOPE[1],
        environment_id=D0_SCOPE[2],
        project_ref=cmd_binding.project_ref,
        plan_revision=cmd_binding.plan_revision,
        root_task_id=cmd_binding.root_task_id,
        run_id=run_id,
        stages=stages,
        evidence_digest=evidence_digest,
    )
