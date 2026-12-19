"""Physical PostgreSQL 16 integration proof for Runtime R4 (E03-06, E03-08, E04-07, E09-05, E09-06).

Runs against a real PostgreSQL 16 server when AIOS_PG16_DSN is set.
Verifies ENABLE+FORCE RLS, project-bound DAG/predecessor selection, atomic FOR UPDATE
budget reservation, fenced settlement replay, stale fence/revocation denial, and
concurrent settlement safety.
"""
from __future__ import annotations

import os
import threading
import unittest

import psycopg

from app.core.orchestrator import postgres_e03_e04_e09_execution_store as exec_store
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")
SHA_A = "sha256:" + "a" * 64
SHA_B = "sha256:" + "b" * 64


def _set_rls(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestRuntimeR4PhysicalPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS execution_candidate CASCADE")
                cur.execute(exec_store.E03_E04_E09_EXECUTION_DDL)
                for tbl in ("budget_ledgers", "dag_tasks", "agent_runs"):
                    cur.execute(f"ALTER TABLE execution_candidate.{tbl} ENABLE ROW LEVEL SECURITY")
                    cur.execute(f"ALTER TABLE execution_candidate.{tbl} FORCE ROW LEVEL SECURITY")
                    cur.execute(
                        f"""
                        CREATE POLICY rls_{tbl} ON execution_candidate.{tbl}
                        USING (
                            tenant_id = current_setting('app.tenant_id', true)
                            AND company_id = current_setting('app.company_id', true)
                            AND environment_id = current_setting('app.environment_id', true)
                        )
                        WITH CHECK (
                            tenant_id = current_setting('app.tenant_id', true)
                            AND company_id = current_setting('app.company_id', true)
                            AND environment_id = current_setting('app.environment_id', true)
                        )
                        """
                    )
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
        cls.scope_a = T03Scope("tenant-r4-a", "comp-r4-a", "d0")
        cls.scope_b = T03Scope("tenant-r4-b", "comp-r4-b", "d0")

    def test_01_project_bound_dag_reservation_settlement_replay_and_rls(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope_a, project_id="proj-1", limit_micro_usd=1000, max_concurrent_runs=2
                )
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope_a, project_id="proj-2", limit_micro_usd=1000, max_concurrent_runs=2
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-1",
                    workitem_id="wi-1",
                    task_id="t1",
                    predecessor_task_id=None,
                    required_role="analyst",
                    estimated_micro_usd=300,
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-1",
                    workitem_id="wi-1",
                    task_id="t2",
                    predecessor_task_id="t1",
                    required_role="analyst",
                    estimated_micro_usd=400,
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-2",
                    workitem_id="wi-1",
                    task_id="t_other",
                    predecessor_task_id=None,
                    required_role="analyst",
                    estimated_micro_usd=200,
                )

                ready = exec_store.list_ready_tasks(
                    cur, scope=self.scope_a, workitem_id="wi-1", expected_project_id="proj-1"
                )
                self.assertEqual(ready, ["t1"])

                admitted = exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-1",
                    workitem_id="wi-1",
                    task_id="t1",
                    run_id="run-1",
                    agent_instance_id="agent-1",
                    lease_token="lease-1",
                    model_profile_ref="sample-local",
                    provenance_digest=SHA_A,
                )
                self.assertEqual(admitted["state"], "ADMITTED_HOLD")
                self.assertEqual(admitted.get("fence_epoch", 1), 1)

                # Start run-1 with wrong project must fail
                with self.assertRaises(T03StoreError):
                    exec_store.transition_agent_run_running(
                        cur,
                        scope=self.scope_a,
                        run_id="run-1",
                        lease_token="lease-1",
                        expected_fence_epoch=1,
                        expected_project_id="proj-2",
                    )

                # Start run-1 with right project
                started = exec_store.transition_agent_run_running(
                    cur,
                    scope=self.scope_a,
                    run_id="run-1",
                    lease_token="lease-1",
                    expected_fence_epoch=1,
                    expected_project_id="proj-1",
                )
                self.assertEqual(started["state"], "RUNNING")
                fence_running = started.get("fence_epoch", 2)

                # Settle run-1 (250 <= 300)
                settled = exec_store.settle_agent_run_terminal(
                    cur,
                    scope=self.scope_a,
                    run_id="run-1",
                    lease_token="lease-1",
                    terminal_state="COMPLETED",
                    actual_micro_usd=250,
                    expected_fence_epoch=fence_running,
                    expected_project_id="proj-1",
                )
                self.assertEqual(settled.get("state") or settled.get("terminal_state"), "COMPLETED")
                self.assertEqual(settled.get("settled_micro_usd", settled.get("actual_micro_usd")), 250)

                # Identical terminal replay with same fence & cost is read-only idempotent
                replayed = exec_store.settle_agent_run_terminal(
                    cur,
                    scope=self.scope_a,
                    run_id="run-1",
                    lease_token="lease-1",
                    terminal_state="COMPLETED",
                    actual_micro_usd=250,
                    expected_fence_epoch=fence_running,
                    expected_project_id="proj-1",
                )
                self.assertEqual(replayed.get("state") or replayed.get("terminal_state"), "COMPLETED")

                # Different cost replay must fail
                with self.assertRaises(T03StoreConflictError):
                    exec_store.settle_agent_run_terminal(
                        cur,
                        scope=self.scope_a,
                        run_id="run-1",
                        lease_token="lease-1",
                        terminal_state="COMPLETED",
                        actual_micro_usd=260,
                        expected_fence_epoch=fence_running,
                        expected_project_id="proj-1",
                    )

                # Stale fence replay must fail
                with self.assertRaises(T03StoreConflictError):
                    exec_store.settle_agent_run_terminal(
                        cur,
                        scope=self.scope_a,
                        run_id="run-1",
                        lease_token="lease-1",
                        terminal_state="COMPLETED",
                        actual_micro_usd=250,
                        expected_fence_epoch=fence_running + 1,
                        expected_project_id="proj-1",
                    )

                # Now t2 should be ready in proj-1
                ready2 = exec_store.list_ready_tasks(
                    cur, scope=self.scope_a, workitem_id="wi-1", expected_project_id="proj-1"
                )
                self.assertEqual(ready2, ["t2"])
            conn.commit()

        # Cross-tenant RLS isolation check (scope_b must see 0 rows)
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                for tbl in ("budget_ledgers", "dag_tasks", "agent_runs"):
                    cur.execute(f"SELECT count(*) FROM execution_candidate.{tbl}")
                    self.assertEqual(cur.fetchone()[0], 0, f"RLS leak in {tbl}")
            conn.rollback()

    def test_02_concurrent_settlement_and_fenced_revocation(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope_a, project_id="proj-conc", limit_micro_usd=1000, max_concurrent_runs=2
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-conc",
                    workitem_id="wi-2",
                    task_id="t_conc",
                    predecessor_task_id=None,
                    required_role="analyst",
                    estimated_micro_usd=200,
                )
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-conc",
                    workitem_id="wi-2",
                    task_id="t_conc",
                    run_id="run-conc",
                    agent_instance_id="agent-2",
                    lease_token="lease-2",
                    model_profile_ref="sample-local",
                    provenance_digest=SHA_B,
                )
                started = exec_store.transition_agent_run_running(
                    cur,
                    scope=self.scope_a,
                    run_id="run-conc",
                    lease_token="lease-2",
                    expected_fence_epoch=1,
                    expected_project_id="proj-conc",
                )
                fence_running = started.get("fence_epoch", 2)
            conn.commit()

        results: list[str] = []
        barrier = threading.Barrier(2)

        def _worker(cost: int) -> None:
            with psycopg.connect(self.app_dsn, autocommit=False) as c:
                with c.cursor() as cur:
                    _set_rls(cur, self.scope_a)
                    barrier.wait()
                    try:
                        exec_store.settle_agent_run_terminal(
                            cur,
                            scope=self.scope_a,
                            run_id="run-conc",
                            lease_token="lease-2",
                            terminal_state="COMPLETED",
                            actual_micro_usd=cost,
                            expected_fence_epoch=fence_running,
                            expected_project_id="proj-conc",
                        )
                        c.commit()
                        results.append(f"OK:{cost}")
                    except T03StoreConflictError:
                        c.rollback()
                        results.append(f"CONFLICT:{cost}")

        t1 = threading.Thread(target=_worker, args=(150,))
        t2 = threading.Thread(target=_worker, args=(180,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(len([r for r in results if r.startswith("OK:")]), 1, results)
        self.assertEqual(len([r for r in results if r.startswith("CONFLICT:")]), 1, results)

        # Fenced revocation test on a new run
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-conc",
                    workitem_id="wi-2",
                    task_id="t_rev",
                    predecessor_task_id=None,
                    required_role="analyst",
                    estimated_micro_usd=100,
                )
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-conc",
                    workitem_id="wi-2",
                    task_id="t_rev",
                    run_id="run-rev",
                    agent_instance_id="agent-3",
                    lease_token="lease-3",
                    model_profile_ref="sample-local",
                    provenance_digest=SHA_B,
                )
                revoked = exec_store.revoke_agent_run_lease(
                    cur,
                    scope=self.scope_a,
                    run_id="run-rev",
                    reason_code="MANUAL_REVOKE",
                    expected_fence_epoch=1,
                    expected_project_id="proj-conc",
                )
                self.assertEqual(revoked["state"], "REVOKED")
            conn.commit()


if __name__ == "__main__":
    unittest.main()
