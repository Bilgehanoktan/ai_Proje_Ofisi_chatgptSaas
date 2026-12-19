"""E03-06/E03-08 & E04-07/E04-09/E04-10: Deterministic Orchestrator, AgentRun & Model Gateway Coordinator.

Bridges existing `app.core.agent_runtime.lifecycle` (`RunState`, `TERMINAL`),
`app.engines.model_gateway.provider_contract` (`ProviderKind`), Skill/Memory scope guards,
and fail-closed DEV execution boundaries without modifying shared Codex ledger files.

Fail-closed invariants:
  - No external/paid model provider egress (`ProviderKind.SAMPLE` only in DEV D0).
  - Synthetic model outputs are always marked `synthetic_output=True` and `authoritative_real_output=False`.
  - UNKNOWN outcomes forbid unsafe automatic retries (`UNKNOWN_AUTO_RETRY_FORBIDDEN`).
  - Memory retrieval remains metadata-only (`retrieval_allowed=False`) unless explicitly ratified.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

from app.core.agent_runtime.lifecycle import TERMINAL, RunState
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import (
    list_in_flight_runs_for_recovery as pg_list_in_flight_runs_for_recovery,
    list_ready_tasks as pg_list_ready_tasks,
    reconcile_budget_ledger_and_runs as pg_reconcile_budget_ledger_and_runs,
    register_dag_task as pg_register_dag_task,
    reopen_dag_task_for_retry as pg_reopen_dag_task_for_retry,
    reserve_budget_and_admit_agent_run as pg_reserve_budget_and_admit_agent_run,
    revoke_agent_run_lease as pg_revoke_agent_run_lease,
    settle_agent_run_terminal as pg_settle_agent_run_terminal,
    transition_agent_run_running as pg_transition_agent_run_running,
)
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.engines.model_gateway.provider_contract import ProviderKind


class ExecutionCoordinatorError(ValueError):
    """Deterministic fail-closed denial or conflict in E03/E04 coordination."""

    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


def _canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class DagTaskNode:
    task_id: str
    workitem_id: str
    required_role: str
    required_capabilities: frozenset[str]
    depends_on: tuple[str, ...] = ()
    allowed_skills: frozenset[str] = frozenset()


@dataclass(frozen=True)
class AgentProfile:
    agent_instance_id: str
    tenant_id: str
    project_id: str
    role: str
    capabilities: frozenset[str]
    grant_active: bool = True
    allowed_skills: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ModelProfileSpec:
    profile_id: str
    profile_pin: str
    provider: ProviderKind
    capabilities: frozenset[str]
    estimated_cost_micro_usd: int
    fallback_profile_id: str | None = None


@dataclass
class AgentRunRecord:
    run_id: str
    workitem_id: str
    task_id: str
    tenant_id: str
    project_id: str
    agent_instance_id: str
    lease_fence: int
    state: RunState = RunState.QUEUED
    unknown_outcome: bool = False
    retry_count: int = 0
    max_retries: int = 1
    result_digest: str | None = None
    invocation_receipts: dict[str, dict[str, Any]] = field(default_factory=dict)
    invocation_request_digests: dict[str, str] = field(default_factory=dict)
    memory_checkpoint_digest: str | None = None
    skill_executions: list[dict[str, Any]] = field(default_factory=list)


def validate_dag_acyclic(nodes: dict[str, DagTaskNode]) -> list[str]:
    """E03-08: Validate DAG has no cycles or missing prerequisites; return deterministic topological order."""
    color: dict[str, int] = {}
    order: list[str] = []

    def _dfs(tid: str) -> None:
        color[tid] = 1
        node = nodes[tid]
        for dep in node.depends_on:
            if dep not in nodes:
                raise ExecutionCoordinatorError(f"DAG_MISSING_DEPENDENCY:{tid}->{dep}")
            st = color.get(dep, 0)
            if st == 1:
                raise ExecutionCoordinatorError(f"DAG_CYCLE_DETECTED:{tid}->{dep}")
            if st == 0:
                _dfs(dep)
        color[tid] = 2
        order.append(tid)

    for tid in sorted(nodes):
        if color.get(tid, 0) == 0:
            _dfs(tid)
    return order


def validate_task_assignment(
    node: DagTaskNode,
    agent: AgentProfile,
    *,
    completed_tasks: frozenset[str],
    expected_tenant_id: str,
    expected_project_id: str,
) -> dict[str, Any]:
    """E03-06: Enforce prerequisite completion, tenant/project scope, grant, role and capability match."""
    for dep in node.depends_on:
        if dep not in completed_tasks:
            raise ExecutionCoordinatorError(f"DAG_PREREQUISITE_INCOMPLETE:{node.task_id}:{dep}")
    if not agent.grant_active:
        raise ExecutionCoordinatorError("AGENT_GRANT_REVOKED_DENY")
    if agent.tenant_id != expected_tenant_id or agent.project_id != expected_project_id:
        raise ExecutionCoordinatorError("AGENT_SCOPE_MISMATCH_DENY")
    if agent.role != node.required_role:
        raise ExecutionCoordinatorError(f"AGENT_ROLE_MISMATCH_DENY:{agent.role}!={node.required_role}")
    missing_caps = node.required_capabilities - agent.capabilities
    if missing_caps:
        raise ExecutionCoordinatorError(f"AGENT_CAPABILITY_DENIED:{','.join(sorted(missing_caps))}")
    return {
        "decision": "ALLOW_DEV_ASSIGNMENT",
        "workitem_id": node.workitem_id,
        "task_id": node.task_id,
        "agent_instance_id": agent.agent_instance_id,
    }


class AgentRunExecutionCoordinator:
    """E03-06/08 + E04-07/09/10 + Skill/Memory durable DEV coordinator."""

    def __init__(self, *, tenant_id: str, project_id: str) -> None:
        self.tenant_id = tenant_id
        self.project_id = project_id
        self._nodes: dict[str, DagTaskNode] = {}
        self._runs_by_id: dict[str, AgentRunRecord] = {}
        self._active_task_run: dict[str, str] = {}
        self._completed_tasks: set[str] = set()
        self._events: list[dict[str, Any]] = []
        self._snapshots: dict[str, dict[str, Any]] = {}

    def register_dag(self, nodes: list[DagTaskNode]) -> list[str]:
        mapping = {n.task_id: n for n in nodes}
        if len(mapping) != len(nodes):
            raise ExecutionCoordinatorError("DAG_DUPLICATE_TASK_DENY")
        if self._runs_by_id and mapping != self._nodes:
            raise ExecutionCoordinatorError("DAG_CHANGE_AFTER_DISPATCH_HOLD", decision="HOLD")
        order = validate_dag_acyclic(mapping)
        self._nodes = mapping
        return order

    def dispatch_run(
        self,
        *,
        run_id: str,
        task_id: str,
        agent: AgentProfile,
        lease_fence: int,
    ) -> AgentRunRecord:
        if any(r.task_id == task_id for r in self._runs_by_id.values()):
            raise ExecutionCoordinatorError(f"DUPLICATE_DISPATCH_DENIED:{task_id}")
        return self._admit_run(run_id=run_id, task_id=task_id, agent=agent, lease_fence=lease_fence)

    def _admit_run(self, *, run_id: str, task_id: str, agent: AgentProfile, lease_fence: int) -> AgentRunRecord:
        if task_id not in self._nodes:
            raise ExecutionCoordinatorError(f"DAG_TASK_NOT_FOUND:{task_id}")
        if type(lease_fence) is not int or lease_fence <= 0:
            raise ExecutionCoordinatorError("LEASE_FENCE_INVALID")
        if task_id in self._active_task_run:
            raise ExecutionCoordinatorError(f"DUPLICATE_DISPATCH_DENIED:{task_id}")
        if run_id in self._runs_by_id:
            raise ExecutionCoordinatorError(f"DUPLICATE_RUN_ID_DENIED:{run_id}")

        node = self._nodes[task_id]
        validate_task_assignment(
            node,
            agent,
            completed_tasks=frozenset(self._completed_tasks),
            expected_tenant_id=self.tenant_id,
            expected_project_id=self.project_id,
        )
        rec = AgentRunRecord(
            run_id=run_id,
            workitem_id=node.workitem_id,
            task_id=task_id,
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            agent_instance_id=agent.agent_instance_id,
            lease_fence=lease_fence,
            state=RunState.ADMITTED,
        )
        self._runs_by_id[run_id] = rec
        self._active_task_run[task_id] = run_id
        self._record_event("RUN_ADMITTED", rec)
        return rec

    def start_run(self, *, run_id: str, lease_fence: int) -> AgentRunRecord:
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        if rec.state is RunState.CANCELLED:
            raise ExecutionCoordinatorError("RUN_ALREADY_CANCELLED_DENY")
        if rec.state is not RunState.ADMITTED:
            raise ExecutionCoordinatorError(f"RUN_INVALID_TRANSITION:{rec.state.value}->RUNNING")
        rec.state = RunState.RUNNING
        self._record_event("RUN_STARTED", rec)
        return rec

    def cancel_run(self, *, run_id: str) -> AgentRunRecord:
        rec = self._runs_by_id.get(run_id)
        if rec is None:
            raise ExecutionCoordinatorError("RUN_NOT_FOUND")
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        if rec.state is RunState.CANCELLED:
            return rec  # idempotent terminal cancel
        if rec.state in TERMINAL:
            raise ExecutionCoordinatorError(f"RUN_TERMINAL_CANNOT_CANCEL:{rec.state.value}")
        rec.state = RunState.CANCELLED
        self._active_task_run.pop(rec.task_id, None)
        self._record_event("RUN_CANCELLED", rec)
        return rec

    def fail_run(self, *, run_id: str, lease_fence: int, reason_code: str) -> AgentRunRecord:
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        if type(reason_code) is not str or not reason_code:
            raise ExecutionCoordinatorError("FAIL_REASON_INVALID")
        if rec.state not in (RunState.ADMITTED, RunState.RUNNING):
            raise ExecutionCoordinatorError(f"RUN_INVALID_TRANSITION:{rec.state.value}->FAILED")
        rec.state = RunState.FAILED
        self._active_task_run.pop(rec.task_id, None)
        self._record_event("RUN_FAILED", rec, extra={"reason_code": reason_code})
        return rec

    def mark_unknown_outcome(self, *, run_id: str, lease_fence: int, reason: str) -> AgentRunRecord:
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.state in TERMINAL:
            raise ExecutionCoordinatorError("RUN_TERMINAL_UNKNOWN_DENY")
        rec.unknown_outcome = True
        self._record_event("RUN_OUTCOME_UNKNOWN", rec, extra={"reason": reason})
        return rec

    def retry_run(self, *, run_id: str, new_run_id: str, agent: AgentProfile, new_lease_fence: int) -> AgentRunRecord:
        rec = self._runs_by_id.get(run_id)
        if rec is None:
            raise ExecutionCoordinatorError("RUN_NOT_FOUND")
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        if rec.state not in (RunState.FAILED, RunState.TIMED_OUT):
            raise ExecutionCoordinatorError(f"RETRY_NOT_ALLOWED_IN_STATE:{rec.state.value}")
        if rec.retry_count >= rec.max_retries:
            raise ExecutionCoordinatorError("RETRY_LIMIT_EXCEEDED_DENY")
        latest = max((r for r in self._runs_by_id.values() if r.task_id == rec.task_id), key=lambda r: r.lease_fence)
        if latest is not rec or rec.task_id in self._completed_tasks:
            raise ExecutionCoordinatorError("RETRY_SUPERSEDED_DENY")
        if type(new_lease_fence) is not int or new_lease_fence <= rec.lease_fence:
            raise ExecutionCoordinatorError("STALE_LEASE_FENCE_DENIED")
        new_rec = self._admit_run(run_id=new_run_id, task_id=rec.task_id, agent=agent, lease_fence=new_lease_fence)
        new_rec.retry_count = rec.retry_count + 1
        new_rec.max_retries = rec.max_retries
        return new_rec

    def evaluate_model_invocation(
        self,
        *,
        run_id: str,
        lease_fence: int,
        idempotency_key: str,
        agent: AgentProfile,
        model_registry: dict[str, ModelProfileSpec],
        requested_profile_id: str,
        expected_profile_pin: str,
        required_model_capabilities: frozenset[str],
        available_budget_micro_usd: int,
        prompt_payload: dict[str, Any],
        simulate_timeout: bool = False,
        fallback_profile_id: str | None = None,
    ) -> dict[str, Any]:
        """E04-09/E04-10: Model profile pin, capability, budget HOLD, fallback, timeout, idempotency & synthetic isolation."""
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.state is not RunState.RUNNING:
            raise ExecutionCoordinatorError(f"MODEL_INVOCATION_REQUIRES_RUNNING:{rec.state.value}")
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        self._require_bound_agent(rec, agent)
        if type(idempotency_key) is not str or not idempotency_key:
            raise ExecutionCoordinatorError("MODEL_IDEMPOTENCY_KEY_INVALID_DENY")
        if (type(available_budget_micro_usd) is not int or available_budget_micro_usd < 0
                or type(simulate_timeout) is not bool):
            raise ExecutionCoordinatorError("MODEL_INVOCATION_INPUT_INVALID_DENY")
        request_digest = _canonical_sha256({
            "requested_profile_id": requested_profile_id,
            "expected_profile_pin": expected_profile_pin,
            "required_model_capabilities": sorted(required_model_capabilities),
            "available_budget_micro_usd": available_budget_micro_usd,
            "prompt_payload": prompt_payload,
            "simulate_timeout": simulate_timeout,
            "fallback_profile_id": fallback_profile_id,
        })
        # A key is reusable only for the original request; replay is not a new effect.
        if idempotency_key in rec.invocation_receipts:
            if rec.invocation_request_digests.get(idempotency_key) != request_digest:
                raise ExecutionCoordinatorError("MODEL_IDEMPOTENCY_CONFLICT_DENY")
            return dict(deepcopy(rec.invocation_receipts[idempotency_key]), idempotent_replay=True)

        spec = model_registry.get(requested_profile_id)
        if spec is None or spec.profile_pin != expected_profile_pin:
            raise ExecutionCoordinatorError("INVALID_MODEL_PROFILE_OR_PIN_DENY")
        if spec.provider is not ProviderKind.SAMPLE:
            raise ExecutionCoordinatorError("EXTERNAL_PROVIDER_EGRESS_HOLD", decision="HOLD")
        if not required_model_capabilities.issubset(spec.capabilities):
            raise ExecutionCoordinatorError("MODEL_CAPABILITY_MISMATCH_DENY")
        if spec.estimated_cost_micro_usd > available_budget_micro_usd:
            raise ExecutionCoordinatorError("INSUFFICIENT_BUDGET_HOLD", decision="HOLD")

        if simulate_timeout:
            if fallback_profile_id is not None:
                fb = model_registry.get(fallback_profile_id)
                if (
                    fb is None
                    or fb.provider is not ProviderKind.SAMPLE
                    or not required_model_capabilities.issubset(fb.capabilities)
                    or fb.estimated_cost_micro_usd > available_budget_micro_usd
                ):
                    raise ExecutionCoordinatorError("INVALID_FALLBACK_PROFILE_DENY")
                spec = fb
            else:
                rec.state = RunState.TIMED_OUT
                self._active_task_run.pop(rec.task_id, None)
                self._record_event("MODEL_PROVIDER_TIMEOUT", rec)
                return {
                    "outcome": "PROVIDER_TIMEOUT_CONTROLLED_ERROR",
                    "decision": "ERROR",
                    "run_id": rec.run_id,
                    "workitem_id": rec.workitem_id,
                    "retry_allowed": True,
                    "synthetic_output": True,
                    "authoritative_real_output": False,
                }

        scope_snapshot = {
            "tenant_id": rec.tenant_id,
            "project_id": rec.project_id,
            "workitem_id": rec.workitem_id,
            "task_id": rec.task_id,
            "run_id": rec.run_id,
            "agent_instance_id": rec.agent_instance_id,
            "lease_fence": rec.lease_fence,
        }
        input_digest = _canonical_sha256(prompt_payload)
        receipt = {
            "outcome": "DEV_SAMPLE_INVOCATION_RECEIPT",
            "decision": "ALLOW_DEV_SAMPLE",
            "idempotency_key": idempotency_key,
            "idempotent_replay": False,
            "workitem_id": rec.workitem_id,
            "run_id": rec.run_id,
            "profile_id": spec.profile_id,
            "profile_pin": spec.profile_pin,
            "provider": spec.provider.value,
            "scope_snapshot_digest": _canonical_sha256(scope_snapshot),
            "input_digest": input_digest,
            "estimated_cost_micro_usd": spec.estimated_cost_micro_usd,
            "synthetic_output": True,
            "authoritative_real_output": False,
            "provenance": {
                "mode": "D0_DEV_SAMPLE_ONLY",
                "real_provider_called": False,
            },
        }
        rec.invocation_receipts[idempotency_key] = receipt
        rec.invocation_request_digests[idempotency_key] = request_digest
        self._record_event("MODEL_INVOKED_SAMPLE", rec, extra={"profile_id": spec.profile_id, "input_digest": input_digest})
        return deepcopy(receipt)

    def execute_skill_and_checkpoint_memory(
        self,
        *,
        run_id: str,
        lease_fence: int,
        agent: AgentProfile,
        skill_id: str,
        skill_version: str,
        memory_metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Skill permission + Memory metadata-only checkpoint bound to AgentRun (retrieval_allowed=False)."""
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.state is not RunState.RUNNING:
            raise ExecutionCoordinatorError(f"SKILL_EXECUTION_REQUIRES_RUNNING:{rec.state.value}")
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        self._require_bound_agent(rec, agent)
        node = self._nodes[rec.task_id]
        if skill_id not in node.allowed_skills or skill_id not in agent.allowed_skills:
            raise ExecutionCoordinatorError(f"SKILL_PERMISSION_DENIED:{skill_id}")
        if memory_metadata.get("tenant_id") != self.tenant_id or memory_metadata.get("project_id") != self.project_id:
            raise ExecutionCoordinatorError("MEMORY_SCOPE_MISMATCH_DENY")

        checkpoint_digest = _canonical_sha256(
            {
                "tenant_id": self.tenant_id,
                "project_id": self.project_id,
                "run_id": rec.run_id,
                "skill_id": skill_id,
                "skill_version": skill_version,
                "metadata": memory_metadata,
                "retrieval_allowed": False,
            }
        )
        entry = {
            "skill_id": skill_id,
            "skill_version": skill_version,
            "checkpoint_digest": checkpoint_digest,
            "retrieval_allowed": False,
        }
        rec.skill_executions.append(entry)
        rec.memory_checkpoint_digest = checkpoint_digest
        self._record_event("SKILL_AND_MEMORY_CHECKPOINTED", rec, extra=entry)
        return deepcopy(entry)

    def complete_run(
        self,
        *,
        run_id: str,
        lease_fence: int,
        workitem_id: str,
        result_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """E04-07: Idempotent terminal completion bound to matching WorkItem & AgentRun."""
        rec = self._require_fenced_run(run_id, lease_fence)
        if rec.unknown_outcome:
            raise ExecutionCoordinatorError("UNKNOWN_AUTO_RETRY_FORBIDDEN", decision="HOLD")
        if rec.workitem_id != workitem_id:
            raise ExecutionCoordinatorError("RESULT_WORKITEM_MISMATCH_DENY")
        digest = _canonical_sha256(result_payload)
        if rec.state is RunState.SUCCEEDED:
            if rec.result_digest == digest:
                return {"run_id": rec.run_id, "workitem_id": rec.workitem_id, "state": "SUCCEEDED", "result_digest": digest, "idempotent_replay": True}
            raise ExecutionCoordinatorError("TERMINAL_RESULT_CONFLICT_DENY")
        if rec.state is not RunState.RUNNING:
            raise ExecutionCoordinatorError(f"COMPLETE_REQUIRES_RUNNING:{rec.state.value}")
        rec.state = RunState.SUCCEEDED
        rec.result_digest = digest
        self._active_task_run.pop(rec.task_id, None)
        self._completed_tasks.add(rec.task_id)
        self._record_event("RUN_SUCCEEDED", rec, extra={"result_digest": digest})
        return {"run_id": rec.run_id, "workitem_id": rec.workitem_id, "state": "SUCCEEDED", "result_digest": digest, "idempotent_replay": False}

    def export_durable_state(self) -> dict[str, Any]:
        """Versioned D0 snapshot; not an authoritative database checkpoint."""
        return deepcopy({
            "snapshot_version": 2,
            "tenant_id": self.tenant_id,
            "project_id": self.project_id,
            "completed_tasks": sorted(self._completed_tasks),
            "runs": {
                rid: {
                    "run_id": r.run_id,
                    "workitem_id": r.workitem_id,
                    "task_id": r.task_id,
                    "agent_instance_id": r.agent_instance_id,
                    "lease_fence": r.lease_fence,
                    "state": r.state.value,
                    "unknown_outcome": r.unknown_outcome,
                    "result_digest": r.result_digest,
                    "memory_checkpoint_digest": r.memory_checkpoint_digest,
                    "retry_count": r.retry_count,
                    "max_retries": r.max_retries,
                    "invocation_receipts": r.invocation_receipts,
                    "invocation_request_digests": r.invocation_request_digests,
                    "skill_executions": r.skill_executions,
                }
                for rid, r in self._runs_by_id.items()
            },
            "event_count": len(self._events),
            "events": self._events,
        })

    @classmethod
    def recover_from_durable_state(cls, snapshot: dict[str, Any], nodes: list[DagTaskNode]) -> "AgentRunExecutionCoordinator":
        # Legacy snapshots omitted replay/retry state and cannot safely resume.
        if type(snapshot) is not dict or type(snapshot.get("snapshot_version")) is not int or snapshot["snapshot_version"] != 2:
            raise ExecutionCoordinatorError("RECOVERY_SNAPSHOT_VERSION_HOLD", decision="HOLD")
        try:
            snapshot = deepcopy(snapshot)
            coord = cls(tenant_id=snapshot["tenant_id"], project_id=snapshot["project_id"])
            coord.register_dag(nodes)
            if not all(type(x) is str and x for x in (coord.tenant_id, coord.project_id)):
                raise ValueError("scope")
            completed = snapshot["completed_tasks"]
            if type(completed) is not list or any(type(x) is not str for x in completed) or len(set(completed)) != len(completed):
                raise ValueError("completed")
            histories: dict[str, list[AgentRunRecord]] = {}
            for rid, raw in snapshot["runs"].items():
                st = RunState(raw["state"])
                task = coord._nodes[raw["task_id"]]
                if (type(rid) is not str or not rid or raw["run_id"] != rid or raw["workitem_id"] != task.workitem_id
                        or type(raw["agent_instance_id"]) is not str or not raw["agent_instance_id"]
                        or type(raw["lease_fence"]) is not int or raw["lease_fence"] < 1
                        or type(raw["unknown_outcome"]) is not bool
                        or (raw["unknown_outcome"] and st in TERMINAL)
                        or type(raw["retry_count"]) is not int or type(raw["max_retries"]) is not int
                        or not 0 <= raw["retry_count"] <= raw["max_retries"] == 1):
                    raise ValueError("run binding")
                receipts, digests = raw["invocation_receipts"], raw["invocation_request_digests"]
                if type(receipts) is not dict or type(digests) is not dict or receipts.keys() != digests.keys() or type(raw["skill_executions"]) is not list:
                    raise ValueError("receipt state")
                for key, receipt in receipts.items():
                    if (type(key) is not str or type(receipt) is not dict or receipt.get("idempotency_key") != key
                            or receipt.get("run_id") != rid or receipt.get("workitem_id") != task.workitem_id
                            or receipt.get("synthetic_output") is not True or receipt.get("authoritative_real_output") is not False
                            or type(digests[key]) is not str or not digests[key].startswith("sha256:") or len(digests[key]) != 71):
                        raise ValueError("receipt binding")
                rec = AgentRunRecord(
                    run_id=rid, workitem_id=task.workitem_id, task_id=task.task_id,
                    tenant_id=coord.tenant_id, project_id=coord.project_id, agent_instance_id=raw["agent_instance_id"],
                    lease_fence=raw["lease_fence"], state=st, unknown_outcome=raw["unknown_outcome"],
                    retry_count=raw["retry_count"], max_retries=raw["max_retries"], result_digest=raw["result_digest"],
                    invocation_receipts=receipts, invocation_request_digests=digests,
                    memory_checkpoint_digest=raw["memory_checkpoint_digest"], skill_executions=raw["skill_executions"],
                )
                if (st is RunState.SUCCEEDED) != (type(rec.result_digest) is str and rec.result_digest.startswith("sha256:") and len(rec.result_digest) == 71):
                    raise ValueError("result state")
                coord._runs_by_id[rid] = rec
                histories.setdefault(rec.task_id, []).append(rec)
            successful = set()
            for tid, history in histories.items():
                history.sort(key=lambda r: r.lease_fence)
                for i, rec in enumerate(history):
                    if rec.retry_count != i or (i and rec.lease_fence <= history[i-1].lease_fence):
                        raise ValueError("retry history")
                    if i < len(history)-1 and (rec.state not in (RunState.FAILED, RunState.TIMED_OUT) or rec.unknown_outcome):
                        raise ValueError("superseded run")
                latest = history[-1]
                if latest.state is RunState.SUCCEEDED:
                    successful.add(tid)
                if latest.state not in TERMINAL:
                    coord._active_task_run[tid] = latest.run_id
            if set(completed) != successful:
                raise ValueError("completion history")
            coord._completed_tasks = successful
            events = snapshot["events"]
            if type(events) is not list or type(snapshot["event_count"]) is not int or snapshot["event_count"] != len(events):
                raise ValueError("event count")
            for i, event in enumerate(events, 1):
                if type(event.get("seq")) is not int or event["seq"] != i or event["run_id"] not in coord._runs_by_id:
                    raise ValueError("event sequence")
                run = coord._runs_by_id[event["run_id"]]
                if (event["task_id"], event["workitem_id"]) != (run.task_id, run.workitem_id):
                    raise ValueError("event binding")
            coord._events = events
            return coord
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ExecutionCoordinatorError("RECOVERY_SNAPSHOT_INVALID_HOLD", decision="HOLD") from exc

    def _require_fenced_run(self, run_id: str, lease_fence: int) -> AgentRunRecord:
        rec = self._runs_by_id.get(run_id)
        if rec is None:
            raise ExecutionCoordinatorError("RUN_NOT_FOUND")
        if type(lease_fence) is not int or lease_fence <= 0 or lease_fence != rec.lease_fence:
            raise ExecutionCoordinatorError("STALE_LEASE_FENCE_DENIED")
        return rec

    def _require_bound_agent(self, rec: AgentRunRecord, agent: AgentProfile) -> None:
        if type(agent) is not AgentProfile:
            raise ExecutionCoordinatorError("AGENT_RUN_BINDING_MISMATCH_DENY")
        if agent.grant_active is not True:
            raise ExecutionCoordinatorError("AGENT_GRANT_REVOKED_DENY")
        if (type(agent.agent_instance_id) is not str or type(agent.tenant_id) is not str
                or type(agent.project_id) is not str
                or (agent.agent_instance_id, agent.tenant_id, agent.project_id)
                != (rec.agent_instance_id, rec.tenant_id, rec.project_id)):
            raise ExecutionCoordinatorError("AGENT_RUN_BINDING_MISMATCH_DENY")
        validate_task_assignment(
            self._nodes[rec.task_id], agent,
            completed_tasks=frozenset(self._completed_tasks),
            expected_tenant_id=rec.tenant_id,
            expected_project_id=rec.project_id,
        )

    def _record_event(self, event_type: str, rec: AgentRunRecord, *, extra: dict[str, Any] | None = None) -> None:
        self._events.append(
            {
                "seq": len(self._events) + 1,
                "event_type": event_type,
                "workitem_id": rec.workitem_id,
                "task_id": rec.task_id,
                "run_id": rec.run_id,
                "state": rec.state.value,
                "extra": extra or {},
            }
        )


class PostgresExecutionBridge:
    """E03-06/08 & E04-07/09/10: Server-owned PG bridge delegating directly to postgres_e03_e04_e09_execution_store."""

    def __init__(self, *, scope: T03Scope, project_id: str) -> None:
        if type(scope) is not T03Scope or type(project_id) is not str or not project_id:
            raise ExecutionCoordinatorError("E04_PROJECT_SCOPE_INVALID")
        self.scope = scope
        self.project_id = project_id

    def register_task(
        self,
        cursor: Any,
        *,
        workitem_id: str,
        task_id: str,
        predecessor_task_id: str | None,
        required_role: str,
        estimated_micro_usd: int,
    ) -> dict[str, Any]:
        return pg_register_dag_task(
            cursor,
            scope=self.scope,
            project_id=self.project_id,
            workitem_id=workitem_id,
            task_id=task_id,
            predecessor_task_id=predecessor_task_id,
            required_role=required_role,
            estimated_micro_usd=estimated_micro_usd,
        )

    def ready_tasks(self, cursor: Any, *, workitem_id: str) -> list[str]:
        return pg_list_ready_tasks(cursor, scope=self.scope, workitem_id=workitem_id, expected_project_id=self.project_id)

    def admit_and_reserve(
        self,
        cursor: Any,
        *,
        workitem_id: str,
        task_id: str,
        run_id: str,
        agent_instance_id: str,
        lease_token: str,
        model_profile_ref: str,
        provenance_digest: str,
    ) -> dict[str, Any]:
        return pg_reserve_budget_and_admit_agent_run(
            cursor,
            scope=self.scope,
            project_id=self.project_id,
            workitem_id=workitem_id,
            task_id=task_id,
            run_id=run_id,
            agent_instance_id=agent_instance_id,
            lease_token=lease_token,
            model_profile_ref=model_profile_ref,
            provenance_digest=provenance_digest,
        )

    def start_running(
        self,
        cursor: Any,
        *,
        run_id: str,
        lease_token: str,
        expected_fence_epoch: int,
    ) -> dict[str, Any]:
        return pg_transition_agent_run_running(
            cursor,
            scope=self.scope,
            run_id=run_id,
            lease_token=lease_token,
            expected_fence_epoch=expected_fence_epoch,
            expected_project_id=self.project_id,
        )

    def revoke_lease(
        self,
        cursor: Any,
        *,
        run_id: str,
        expected_fence_epoch: int,
        reason: str,
    ) -> dict[str, Any]:
        if type(expected_fence_epoch) is not int or expected_fence_epoch < 1:
            raise ExecutionCoordinatorError("E04_FENCE_EPOCH_INVALID")
        return pg_revoke_agent_run_lease(
            cursor,
            scope=self.scope,
            run_id=run_id,
            expected_fence_epoch=expected_fence_epoch,
            expected_project_id=self.project_id,
            reason_code=reason,
        )

    def settle_terminal(
        self,
        cursor: Any,
        *,
        run_id: str,
        lease_token: str,
        terminal_state: str,
        actual_micro_usd: int,
        expected_fence_epoch: int | None = None,
    ) -> dict[str, Any]:
        return pg_settle_agent_run_terminal(
            cursor,
            scope=self.scope,
            run_id=run_id,
            lease_token=lease_token,
            terminal_state=terminal_state,
            actual_micro_usd=actual_micro_usd,
            expected_fence_epoch=expected_fence_epoch,
            expected_project_id=self.project_id,
        )

    def reopen_task(
        self,
        cursor: Any,
        *,
        workitem_id: str,
        task_id: str,
        reason_code: str,
    ) -> dict[str, Any]:
        return pg_reopen_dag_task_for_retry(
            cursor,
            scope=self.scope,
            project_id=self.project_id,
            workitem_id=workitem_id,
            task_id=task_id,
            reason_code=reason_code,
        )

    def list_in_flight_runs(
        self,
        cursor: Any,
        *,
        workitem_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return pg_list_in_flight_runs_for_recovery(
            cursor,
            scope=self.scope,
            project_id=self.project_id,
            workitem_id=workitem_id,
        )

    def reconcile_budget(self, cursor: Any) -> dict[str, Any]:
        return pg_reconcile_budget_ledger_and_runs(
            cursor,
            scope=self.scope,
            project_id=self.project_id,
        )
