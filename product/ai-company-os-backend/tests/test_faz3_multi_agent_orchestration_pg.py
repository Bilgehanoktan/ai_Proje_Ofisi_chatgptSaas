"""Faz 3 — Orchestrator & Multi-Agent Execution Verification Suite (Unit + Physical PostgreSQL).

Covers:
  - AgentRunExecutionCoordinator.fail_run -> retry_run -> durable snapshot recovery
  - 3-agent RESEARCH workflow (researcher -> parallel analyst/finance -> reporter) with
    role/capability/skill/model-gateway/memory-scope guards
  - Physical PostgreSQL ENABLE+FORCE RLS non-superuser multi-agent DAG execution:
    * parallel dispatch, concurrency cap, budget reserve/settle/reconcile
    * crash recovery via list_in_flight_runs_for_recovery -> revoke_lease -> reopen_dag_task_for_retry -> retry
    * cross-tenant 0-row RLS isolation on recovery and reopen operations
"""
from __future__ import annotations

import hashlib
import os
import unittest

import psycopg

from app.core.agent_runtime.execution_coordinator import (
    AgentProfile,
    AgentRunExecutionCoordinator,
    DagTaskNode,
    ExecutionCoordinatorError,
    ModelProfileSpec,
    PostgresExecutionBridge,
)
from app.core.agent_runtime.lifecycle import RunState
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import (
    E03_E04_E09_EXECUTION_DDL,
    init_project_budget_ledger,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
)
from app.engines.model_gateway.provider_contract import ProviderKind

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")
SHA_A = "sha256:" + hashlib.sha256(b"faz3-provenance-a").hexdigest()
SHA_B = "sha256:" + hashlib.sha256(b"faz3-provenance-b").hexdigest()


def _set_rls(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


class Faz3CoordinatorMultiAgentUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tenant_id = "tenant-faz3"
        self.project_id = "proj-faz3"
        self.wi_id = "wi-research-faz3"
        self.nodes = [
            DagTaskNode(
                task_id="t1_research",
                workitem_id=self.wi_id,
                required_role="researcher",
                required_capabilities=frozenset({"web_search"}),
                depends_on=(),
                allowed_skills=frozenset({"skill_search"}),
            ),
            DagTaskNode(
                task_id="t2_analysis",
                workitem_id=self.wi_id,
                required_role="analyst",
                required_capabilities=frozenset({"market_analysis"}),
                depends_on=("t1_research",),
                allowed_skills=frozenset({"skill_analyze"}),
            ),
            DagTaskNode(
                task_id="t3_cost",
                workitem_id=self.wi_id,
                required_role="finance_analyst",
                required_capabilities=frozenset({"cost_modeling"}),
                depends_on=("t1_research",),
                allowed_skills=frozenset({"skill_cost"}),
            ),
            DagTaskNode(
                task_id="t4_report",
                workitem_id=self.wi_id,
                required_role="reporter",
                required_capabilities=frozenset({"executive_report"}),
                depends_on=("t2_analysis", "t3_cost"),
                allowed_skills=frozenset({"skill_report"}),
            ),
        ]
        self.researcher = AgentProfile(
            agent_instance_id="agent-res-1",
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            role="researcher",
            capabilities=frozenset({"web_search"}),
            allowed_skills=frozenset({"skill_search"}),
        )
        self.analyst = AgentProfile(
            agent_instance_id="agent-ana-1",
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            role="analyst",
            capabilities=frozenset({"market_analysis"}),
            allowed_skills=frozenset({"skill_analyze"}),
        )
        self.finance = AgentProfile(
            agent_instance_id="agent-fin-1",
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            role="finance_analyst",
            capabilities=frozenset({"cost_modeling"}),
            allowed_skills=frozenset({"skill_cost"}),
        )
        self.reporter = AgentProfile(
            agent_instance_id="agent-rep-1",
            tenant_id=self.tenant_id,
            project_id=self.project_id,
            role="reporter",
            capabilities=frozenset({"executive_report"}),
            allowed_skills=frozenset({"skill_report"}),
        )
        self.models = {
            "sample-primary": ModelProfileSpec(
                profile_id="sample-primary",
                profile_pin="pin-v1",
                provider=ProviderKind.SAMPLE,
                capabilities=frozenset({"reasoning"}),
                estimated_cost_micro_usd=200,
                fallback_profile_id="sample-fallback",
            ),
            "sample-fallback": ModelProfileSpec(
                profile_id="sample-fallback",
                profile_pin="pin-fb-v1",
                provider=ProviderKind.SAMPLE,
                capabilities=frozenset({"reasoning"}),
                estimated_cost_micro_usd=150,
            ),
        }

    def test_fail_run_retry_stale_fence_and_snapshot_recovery(self) -> None:
        coord = AgentRunExecutionCoordinator(tenant_id=self.tenant_id, project_id=self.project_id)
        order = coord.register_dag(self.nodes)
        self.assertEqual(order[0], "t1_research")
        self.assertEqual(order[-1], "t4_report")

        r1 = coord.dispatch_run(run_id="run-1", task_id="t1_research", agent=self.researcher, lease_fence=1)
        coord.start_run(run_id="run-1", lease_fence=1)

        # Fail run with stale fence rejected
        with self.assertRaisesRegex(ExecutionCoordinatorError, "STALE_LEASE_FENCE_DENIED"):
            coord.fail_run(run_id="run-1", lease_fence=99, reason_code="AGENT_CRASH")

        failed = coord.fail_run(run_id="run-1", lease_fence=1, reason_code="AGENT_CRASH")
        self.assertEqual(failed.state, RunState.FAILED)
        self.assertEqual(r1.state, RunState.FAILED)

        # Retry with stale fence rejected
        with self.assertRaisesRegex(ExecutionCoordinatorError, "STALE_LEASE_FENCE_DENIED"):
            coord.retry_run(run_id="run-1", new_run_id="run-1b", agent=self.researcher, new_lease_fence=1)

        # Retry with higher fence succeeds
        r1_retry = coord.retry_run(run_id="run-1", new_run_id="run-1-retry", agent=self.researcher, new_lease_fence=2)
        self.assertEqual(r1_retry.retry_count, 1)
        self.assertEqual(r1_retry.lease_fence, 2)
        coord.start_run(run_id="run-1-retry", lease_fence=2)

        # Durable snapshot mid-flight and recover
        snap = coord.export_durable_state()
        recovered = AgentRunExecutionCoordinator.recover_from_durable_state(snap, self.nodes)

        # Complete recovered run idempotently
        done = recovered.complete_run(
            run_id="run-1-retry",
            lease_fence=2,
            workitem_id=self.wi_id,
            result_payload={"sources": 5},
        )
        self.assertEqual(done["state"], "SUCCEEDED")
        self.assertFalse(done["idempotent_replay"])

        replay = recovered.complete_run(
            run_id="run-1-retry",
            lease_fence=2,
            workitem_id=self.wi_id,
            result_payload={"sources": 5},
        )
        self.assertTrue(replay["idempotent_replay"])

    def test_three_agent_research_dag_roles_skills_and_model_gateway(self) -> None:
        coord = AgentRunExecutionCoordinator(tenant_id=self.tenant_id, project_id=self.project_id)
        coord.register_dag(self.nodes)

        # Wrong role denied
        with self.assertRaisesRegex(ExecutionCoordinatorError, "AGENT_ROLE_MISMATCH_DENY"):
            coord.dispatch_run(run_id="bad-role", task_id="t1_research", agent=self.analyst, lease_fence=1)

        # t1_research
        coord.dispatch_run(run_id="r-res", task_id="t1_research", agent=self.researcher, lease_fence=1)
        coord.start_run(run_id="r-res", lease_fence=1)
        receipt = coord.evaluate_model_invocation(
            run_id="r-res",
            lease_fence=1,
            idempotency_key="idem-res-1",
            agent=self.researcher,
            model_registry=self.models,
            requested_profile_id="sample-primary",
            expected_profile_pin="pin-v1",
            required_model_capabilities=frozenset({"reasoning"}),
            available_budget_micro_usd=500,
            prompt_payload={"query": "TR AI PM tools"},
            simulate_timeout=True,
            fallback_profile_id="sample-fallback",
        )
        self.assertEqual(receipt["profile_id"], "sample-fallback")
        self.assertTrue(receipt["synthetic_output"])
        self.assertFalse(receipt["authoritative_real_output"])

        cp = coord.execute_skill_and_checkpoint_memory(
            run_id="r-res",
            lease_fence=1,
            agent=self.researcher,
            skill_id="skill_search",
            skill_version="1.0.0",
            memory_metadata={"tenant_id": self.tenant_id, "project_id": self.project_id, "topic": "pm"},
        )
        self.assertFalse(cp["retrieval_allowed"])
        coord.complete_run(run_id="r-res", lease_fence=1, workitem_id=self.wi_id, result_payload={"ok": True})

        # Parallel fan-out: t2_analysis & t3_cost
        coord.dispatch_run(run_id="r-ana", task_id="t2_analysis", agent=self.analyst, lease_fence=1)
        coord.dispatch_run(run_id="r-fin", task_id="t3_cost", agent=self.finance, lease_fence=1)
        coord.start_run(run_id="r-ana", lease_fence=1)
        coord.start_run(run_id="r-fin", lease_fence=1)

        # Fan-in t4_report blocked until BOTH predecessors complete
        with self.assertRaisesRegex(ExecutionCoordinatorError, "DAG_PREREQUISITE_INCOMPLETE"):
            coord.dispatch_run(run_id="r-rep-early", task_id="t4_report", agent=self.reporter, lease_fence=1)

        coord.complete_run(run_id="r-ana", lease_fence=1, workitem_id=self.wi_id, result_payload={"segments": 3})
        coord.complete_run(run_id="r-fin", lease_fence=1, workitem_id=self.wi_id, result_payload={"tam_usd": 100})

        # Fan-in t4_report now allowed
        coord.dispatch_run(run_id="r-rep", task_id="t4_report", agent=self.reporter, lease_fence=1)
        coord.start_run(run_id="r-rep", lease_fence=1)
        final = coord.complete_run(run_id="r-rep", lease_fence=1, workitem_id=self.wi_id, result_payload={"report": "done"})
        self.assertEqual(final["state"], "SUCCEEDED")


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class Faz3PhysicalPGMultiAgentOrchestrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS execution_candidate CASCADE")
                cur.execute(E03_E04_E09_EXECUTION_DDL)
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aios_rls_app') THEN
                            CREATE ROLE aios_rls_app LOGIN PASSWORD 'aios_rls_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
                        END IF;
                    END$$;
                    """
                )
                cur.execute("GRANT USAGE ON SCHEMA execution_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA execution_candidate TO aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-faz3-a", "comp-faz3-a", "d0")
        cls.scope_b = T03Scope("tenant-faz3-b", "comp-faz3-b", "d0")

    def test_01_multi_agent_parallel_dag_capacity_budget_and_reconciliation(self) -> None:
        bridge = PostgresExecutionBridge(scope=self.scope_a, project_id="proj-f3-1")
        wi = "wi-f3-parallel"
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                init_project_budget_ledger(cur, scope=self.scope_a, project_id="proj-f3-1", limit_micro_usd=1000, max_concurrent_runs=2)
                bridge.register_task(cur, workitem_id=wi, task_id="t1_research", predecessor_task_id=None, required_role="researcher", estimated_micro_usd=300)
                bridge.register_task(cur, workitem_id=wi, task_id="t2_analysis", predecessor_task_id="t1_research", required_role="analyst", estimated_micro_usd=250)
                bridge.register_task(cur, workitem_id=wi, task_id="t3_cost", predecessor_task_id="t1_research", required_role="finance", estimated_micro_usd=250)
                bridge.register_task(cur, workitem_id=wi, task_id="t4_report", predecessor_task_id="t2_analysis", required_role="reporter", estimated_micro_usd=200)

                self.assertEqual(bridge.ready_tasks(cur, workitem_id=wi), ["t1_research"])

                # Run t1_research
                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t1_research", run_id="r1",
                    agent_instance_id="agent-res-1", lease_token="lease-1",
                    model_profile_ref="sample-v1", provenance_digest=SHA_A,
                )
                bridge.start_running(cur, run_id="r1", lease_token="lease-1", expected_fence_epoch=1)
                bridge.settle_terminal(cur, run_id="r1", lease_token="lease-1", terminal_state="COMPLETED", actual_micro_usd=220, expected_fence_epoch=1)

                # Parallel ready tasks: t2_analysis & t3_cost
                self.assertEqual(bridge.ready_tasks(cur, workitem_id=wi), ["t2_analysis", "t3_cost"])
                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t2_analysis", run_id="r2",
                    agent_instance_id="agent-ana-1", lease_token="lease-2",
                    model_profile_ref="sample-v1", provenance_digest=SHA_A,
                )
                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t3_cost", run_id="r3",
                    agent_instance_id="agent-fin-1", lease_token="lease-3",
                    model_profile_ref="sample-v1", provenance_digest=SHA_A,
                )
                bridge.start_running(cur, run_id="r2", lease_token="lease-2", expected_fence_epoch=1)
                bridge.start_running(cur, run_id="r3", lease_token="lease-3", expected_fence_epoch=1)

                # 3rd concurrent run blocked by max_concurrent_runs=2
                bridge.register_task(cur, workitem_id=wi, task_id="t5_extra", predecessor_task_id=None, required_role="researcher", estimated_micro_usd=50)
                with self.assertRaisesRegex(T03StoreConflictError, "E09_CAPACITY_EXCEEDED"):
                    bridge.admit_and_reserve(
                        cur, workitem_id=wi, task_id="t5_extra", run_id="r5",
                        agent_instance_id="agent-res-2", lease_token="lease-5",
                        model_profile_ref="sample-v1", provenance_digest=SHA_A,
                    )

                bridge.settle_terminal(cur, run_id="r2", lease_token="lease-2", terminal_state="COMPLETED", actual_micro_usd=200, expected_fence_epoch=1)
                bridge.settle_terminal(cur, run_id="r3", lease_token="lease-3", terminal_state="COMPLETED", actual_micro_usd=180, expected_fence_epoch=1)

                # Final report task
                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t4_report", run_id="r4",
                    agent_instance_id="agent-rep-1", lease_token="lease-4",
                    model_profile_ref="sample-v1", provenance_digest=SHA_B,
                )
                bridge.start_running(cur, run_id="r4", lease_token="lease-4", expected_fence_epoch=1)
                bridge.settle_terminal(cur, run_id="r4", lease_token="lease-4", terminal_state="COMPLETED", actual_micro_usd=150, expected_fence_epoch=1)

                rec = bridge.reconcile_budget(cur)
                self.assertTrue(rec["ledger_consistent"])
                self.assertEqual(rec["reconciliation_status"], "RECONCILED")
                self.assertEqual(rec["settled_micro_usd"], 750)
                self.assertEqual(rec["reserved_micro_usd"], 0)
                self.assertEqual(rec["available_micro_usd"], 250)
                self.assertEqual(rec["active_runs"], 0)
            conn.commit()

    def test_02_crash_recovery_in_flight_detection_revoke_reopen_and_retry(self) -> None:
        bridge = PostgresExecutionBridge(scope=self.scope_a, project_id="proj-f3-rec")
        wi = "wi-f3-recovery"
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                init_project_budget_ledger(cur, scope=self.scope_a, project_id="proj-f3-rec", limit_micro_usd=800, max_concurrent_runs=1)
                bridge.register_task(cur, workitem_id=wi, task_id="t1", predecessor_task_id=None, required_role="researcher", estimated_micro_usd=400)
                bridge.register_task(cur, workitem_id=wi, task_id="t2", predecessor_task_id="t1", required_role="reporter", estimated_micro_usd=300)

                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t1", run_id="r1-crash",
                    agent_instance_id="agent-res-1", lease_token="lease-c1",
                    model_profile_ref="sample-v1", provenance_digest=SHA_A,
                )
                bridge.start_running(cur, run_id="r1-crash", lease_token="lease-c1", expected_fence_epoch=1)
            conn.commit()

        # Simulated crash & restart on new DB connection
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                in_flight = bridge.list_in_flight_runs(cur, workitem_id=wi)
                self.assertEqual(len(in_flight), 1)
                self.assertEqual(in_flight[0]["run_id"], "r1-crash")
                self.assertEqual(in_flight[0]["state"], "RUNNING")

                # Cannot reopen while active run exists
                with self.assertRaisesRegex(T03StoreConflictError, "E03_TASK_NOT_REOPENABLE"):
                    bridge.reopen_task(cur, workitem_id=wi, task_id="t1", reason_code="CRASH_RECOVERY")

                # Revoke crashed lease -> budget & capacity released, fence_epoch bumped to 2
                rev = bridge.revoke_lease(cur, run_id="r1-crash", expected_fence_epoch=1, reason="WORKER_CRASH_TIMEOUT")
                self.assertEqual(rev["fence_epoch"], 2)
                self.assertEqual(rev["released_micro_usd"], 400)

                # Zombie worker with stale lease/epoch cannot settle
                with self.assertRaisesRegex(T03StoreConflictError, "E04_FENCE_EPOCH_MISMATCH"):
                    bridge.settle_terminal(cur, run_id="r1-crash", lease_token="lease-c1", terminal_state="COMPLETED", actual_micro_usd=100, expected_fence_epoch=1)

                # Reopen task back to PENDING and dispatch replacement agent
                reopened = bridge.reopen_task(cur, workitem_id=wi, task_id="t1", reason_code="CRASH_RECOVERY_RETRY")
                self.assertEqual(reopened["state"], "PENDING")
                self.assertEqual(bridge.ready_tasks(cur, workitem_id=wi), ["t1"])

                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t1", run_id="r1-retry",
                    agent_instance_id="agent-res-2", lease_token="lease-c2",
                    model_profile_ref="sample-v1", provenance_digest=SHA_B,
                )
                bridge.start_running(cur, run_id="r1-retry", lease_token="lease-c2", expected_fence_epoch=1)
                bridge.settle_terminal(cur, run_id="r1-retry", lease_token="lease-c2", terminal_state="COMPLETED", actual_micro_usd=350, expected_fence_epoch=1)

                # Downstream t2 unlocks and completes
                self.assertEqual(bridge.ready_tasks(cur, workitem_id=wi), ["t2"])
                bridge.admit_and_reserve(
                    cur, workitem_id=wi, task_id="t2", run_id="r2-rec",
                    agent_instance_id="agent-rep-1", lease_token="lease-r2",
                    model_profile_ref="sample-v1", provenance_digest=SHA_B,
                )
                bridge.start_running(cur, run_id="r2-rec", lease_token="lease-r2", expected_fence_epoch=1)
                bridge.settle_terminal(cur, run_id="r2-rec", lease_token="lease-r2", terminal_state="COMPLETED", actual_micro_usd=250, expected_fence_epoch=1)

                self.assertEqual(bridge.list_in_flight_runs(cur, workitem_id=wi), [])
                rec = bridge.reconcile_budget(cur)
                self.assertTrue(rec["ledger_consistent"])
                self.assertEqual(rec["settled_micro_usd"], 600)
                self.assertEqual(rec["available_micro_usd"], 200)
            conn.commit()

    def test_03_cross_tenant_rls_isolation_on_recovery_and_reopen(self) -> None:
        bridge_b = PostgresExecutionBridge(scope=self.scope_b, project_id="proj-f3-rec")
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                self.assertEqual(bridge_b.list_in_flight_runs(cur, workitem_id="wi-f3-recovery"), [])
                self.assertEqual(bridge_b.ready_tasks(cur, workitem_id="wi-f3-recovery"), [])
                with self.assertRaisesRegex(T03StoreError, "E03_TASK_NOT_FOUND"):
                    bridge_b.reopen_task(cur, workitem_id="wi-f3-recovery", task_id="t1", reason_code="CROSS_TENANT_PROBE")
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
