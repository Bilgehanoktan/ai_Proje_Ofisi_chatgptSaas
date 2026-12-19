"""Hold Closure 03 & 04 — Physical PG 16.16 Atomic Budget/Settlement (E09-05) & CEO Cost Reconciliation (E09-06).

Zero test-fixture RLS SQL; real 2-connection PostgreSQL FOR UPDATE race proof.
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
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold03To04BudgetSettlementReconciliationPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aios_rls_app') THEN
                            CREATE ROLE aios_rls_app LOGIN PASSWORD 'aios_rls_pw'
                                NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                        END IF;
                    END$$;
                    """
                )
                cur.execute("DROP SCHEMA IF EXISTS execution_candidate CASCADE")
                # Strictly product DDL (embeds ENABLE+FORCE RLS & product_rls_* policies)
                cur.execute(exec_store.E03_E04_E09_EXECUTION_DDL)
                cur.execute("GRANT USAGE ON SCHEMA execution_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA execution_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope = T03Scope("tenant-bgt-a", "comp-bgt-a", "d0")

    def test_01_concurrent_two_connection_reservation_prevents_overdraw(self) -> None:
        """E09-05 (RT-014/015/022): Two parallel PG connections race for 600u each against 1000u limit -> 1 win, 1 deny."""
        proj = "proj-race-01"
        wi = "wi-race-01"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope, project_id=proj, limit_micro_usd=1000, max_concurrent_runs=5
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope,
                    workitem_id=wi,
                    task_id="task-r1",
                    project_id=proj,
                    predecessor_task_id=None,
                    required_role="RESEARCH_ANALYST",
                    estimated_micro_usd=600,
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope,
                    workitem_id=wi,
                    task_id="task-r2",
                    project_id=proj,
                    predecessor_task_id=None,
                    required_role="RESEARCH_ANALYST",
                    estimated_micro_usd=600,
                )
            conn.commit()

        barrier = threading.Barrier(2)
        results: list[tuple[str, str]] = []
        lock = threading.Lock()

        def worker(task_id: str, run_id: str, lease: str) -> None:
            try:
                with psycopg.connect(self.app_dsn) as conn:
                    with conn.cursor() as cur:
                        _set_scope(cur, self.scope)
                        barrier.wait(timeout=5)
                        exec_store.reserve_budget_and_admit_agent_run(
                            cur,
                            scope=self.scope,
                            project_id=proj,
                            workitem_id=wi,
                            task_id=task_id,
                            run_id=run_id,
                            agent_instance_id="agent-1",
                            lease_token=lease,
                            model_profile_ref="sample-profile-v1",
                            provenance_digest="sha256:" + "1" * 64,
                        )
                    conn.commit()
                with lock:
                    results.append((run_id, "OK"))
            except T03StoreConflictError as exc:
                with lock:
                    results.append((run_id, f"DENIED:{exc}"))

        t1 = threading.Thread(target=worker, args=("task-r1", "run-r1", "lease-r1"))
        t2 = threading.Thread(target=worker, args=("task-r2", "run-r2", "lease-r2"))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        statuses = [r[1] for r in results]
        self.assertEqual(statuses.count("OK"), 1, f"Expected exactly 1 winner, got: {results}")
        self.assertEqual(len([s for s in statuses if s.startswith("DENIED:")]), 1)

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                rec = exec_store.reconcile_budget_ledger_and_runs(cur, scope=self.scope, project_id=proj)
        self.assertTrue(rec["ledger_consistent"])
        self.assertEqual(rec["reserved_micro_usd"], 600)
        self.assertEqual(rec["available_micro_usd"], 400)
        self.assertEqual(rec["active_runs"], 1)
        self.assertFalse(rec["spend_allowed"])

    def test_02_idempotent_settlement_refund_conflict_cancel_rollback_and_ceo_reconciliation(self) -> None:
        """E09-05 & E09-06 (RT-014/015/021/022): Settlement replay, mismatch deny, revoke refund, rollback, CEO view."""
        proj = "proj-settle-02"
        wi = "wi-settle-02"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope, project_id=proj, limit_micro_usd=2000, max_concurrent_runs=4
                )
                for tid, est in (("t-settle", 500), ("t-revoke", 400), ("t-rollback", 300)):
                    exec_store.register_dag_task(
                        cur,
                        scope=self.scope,
                        workitem_id=wi,
                        task_id=tid,
                        project_id=proj,
                        predecessor_task_id=None,
                        required_role="RESEARCH_ANALYST",
                        estimated_micro_usd=est,
                    )
                # 1) Admit + settle t-settle for 265u (refund 235u)
                admit1 = exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="t-settle",
                    run_id="run-s1",
                    agent_instance_id="agent-1",
                    lease_token="lease-s1",
                    model_profile_ref="sample-profile-v1",
                    provenance_digest="sha256:" + "2" * 64,
                )
                self.assertEqual(admit1["state"], "ADMITTED_HOLD")
                self.assertEqual(admit1["reserved_micro_usd"], 500)
                exec_store.transition_agent_run_running(
                    cur,
                    scope=self.scope,
                    run_id="run-s1",
                    lease_token="lease-s1",
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
                s1 = exec_store.settle_agent_run_terminal(
                    cur,
                    scope=self.scope,
                    run_id="run-s1",
                    lease_token="lease-s1",
                    terminal_state="COMPLETED",
                    actual_micro_usd=265,
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
                self.assertEqual(s1["settled_micro_usd"], 265)
                self.assertEqual(s1["released_micro_usd"], 235)

                # Identical fenced replay returns read-only idempotent_replay=True (no double charge)
                s1_replay = exec_store.settle_agent_run_terminal(
                    cur,
                    scope=self.scope,
                    run_id="run-s1",
                    lease_token="lease-s1",
                    terminal_state="COMPLETED",
                    actual_micro_usd=265,
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
                self.assertTrue(s1_replay.get("idempotent_replay"))

                # Conflicting cost replay rejected
                with self.assertRaisesRegex(T03StoreConflictError, "E09_SETTLEMENT_REPLAY_CONFLICT"):
                    exec_store.settle_agent_run_terminal(
                        cur,
                        scope=self.scope,
                        run_id="run-s1",
                        lease_token="lease-s1",
                        terminal_state="COMPLETED",
                        actual_micro_usd=266,
                        expected_fence_epoch=1,
                        expected_project_id=proj,
                    )

                # 2) Admit + revoke t-revoke -> 100% of 400u released, 0 settled
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="t-revoke",
                    run_id="run-rev1",
                    agent_instance_id="agent-1",
                    lease_token="lease-rev1",
                    model_profile_ref="sample-profile-v1",
                    provenance_digest="sha256:" + "3" * 64,
                )
                rev = exec_store.revoke_agent_run_lease(
                    cur,
                    scope=self.scope,
                    run_id="run-rev1",
                    reason_code="CEO_CANCELLED",
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
                self.assertEqual(rev["released_micro_usd"], 400)
                self.assertEqual(rev["fence_epoch"], 2)
            conn.commit()

        # 3) Uncommitted rollback leaves zero phantom reservation
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="t-rollback",
                    run_id="run-rb1",
                    agent_instance_id="agent-1",
                    lease_token="lease-rb1",
                    model_profile_ref="sample-profile-v1",
                    provenance_digest="sha256:" + "4" * 64,
                )
            conn.rollback()

        # 4) CEO reconciliation view matches exact actual vs reserved math
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                rec = exec_store.reconcile_budget_ledger_and_runs(cur, scope=self.scope, project_id=proj)
        self.assertTrue(rec["ledger_consistent"])
        self.assertEqual(rec["reconciliation_status"], "RECONCILED")
        self.assertEqual(rec["limit_micro_usd"], 2000)
        self.assertEqual(rec["reserved_micro_usd"], 0)
        self.assertEqual(rec["settled_micro_usd"], 265)
        self.assertEqual(rec["released_refund_micro_usd"], 635)  # 235 + 400
        self.assertEqual(rec["available_micro_usd"], 1735)
        self.assertEqual(rec["active_runs"], 0)
        self.assertFalse(rec["spend_allowed"])


if __name__ == "__main__":
    unittest.main()
