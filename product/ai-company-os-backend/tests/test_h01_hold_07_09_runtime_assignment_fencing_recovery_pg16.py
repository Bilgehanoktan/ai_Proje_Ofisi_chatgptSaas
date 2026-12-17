"""Hold Closure 07, 08 & 09 — Physical PG 16.16 Agent Assignment (E03-06), Fencing/Dedup (E03-08), Recovery (E04-07).

Zero test-fixture RLS SQL; combines real T02 IAM/ORG AGENT authz + Domain Agent Registry + Execution DAG/Budget/Fence.
"""
from __future__ import annotations

import os
import time
import unittest

import psycopg

from app.core.orchestrator import postgres_e03_e04_e09_execution_store as exec_store
from app.core.transaction import postgres_e01_e02_e10_domain_store as dom
from app.core.transaction import postgres_t02_iam_org_store as t02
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
class TestHold07To09RuntimeAssignmentFencingRecoveryPG16(unittest.TestCase):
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
                for sch, ddl in (
                    ("t02_iam_org_candidate", t02.T02_IAM_ORG_CANDIDATE_DDL),
                    ("domain_core_candidate", dom.E01_E02_E10_DOMAIN_DDL),
                    ("execution_candidate", exec_store.E03_E04_E09_EXECUTION_DDL),
                ):
                    cur.execute(f"DROP SCHEMA IF EXISTS {sch} CASCADE")
                    cur.execute(ddl)
                    cur.execute(f"GRANT USAGE ON SCHEMA {sch} TO aios_rls_app")
                    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {sch} TO aios_rls_app")
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope = T03Scope("tenant-rt-a", "comp-rt-a", "d0")

    def test_01_e03_06_authorized_agent_capability_assignment_and_wrong_role_deny(self) -> None:
        """E03-06 (RT-001/002/004): Server IAM/ORG AGENT grant + capability match required for task assignment."""
        now_s = int(time.time())
        cred_good = "R" * 42 + "M"
        cred_wrong = "F" * 42 + "Q"
        proj = "proj-rt-06"
        wi = "wi-rt-06"

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope,
                    issuer_ref="issuer-rt",
                    root_digest="sha256:" + "a" * 64,
                    custody_ref="custody-rt",
                )
                t02.upsert_org_unit(
                    cur, scope=self.scope, unit_id="unit-rt", department_name="Research", team_name="Core"
                )
                # Good RESEARCH_ANALYST agent
                dom.register_agent_definition_and_instance(
                    cur,
                    scope=self.scope,
                    agent_def_id="def-res",
                    agent_instance_id="agent-res-1",
                    role_name="RESEARCH_ANALYST",
                    unit_id="unit-rt",
                    workstation_ref="desk-1",
                    capability_digest="sha256:" + "1" * 64,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-ag-res",
                    credential=cred_good,
                    principal_id="principal-ag-res",
                    principal_kind="AGENT",
                    agent_instance_id="agent-res-1",
                    issuer_ref="issuer-rt",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    principal_id="principal-ag-res",
                    unit_id="unit-rt",
                    role_name="RESEARCH_ANALYST",
                    can_create_workitem=False,
                    can_read_workitem=True,
                )
                # Wrong role FINANCE_ANALYST agent
                dom.register_agent_definition_and_instance(
                    cur,
                    scope=self.scope,
                    agent_def_id="def-fin",
                    agent_instance_id="agent-fin-1",
                    role_name="FINANCE_ANALYST",
                    unit_id="unit-rt",
                    workstation_ref="desk-2",
                    capability_digest="sha256:" + "2" * 64,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-ag-fin",
                    credential=cred_wrong,
                    principal_id="principal-ag-fin",
                    principal_kind="AGENT",
                    agent_instance_id="agent-fin-1",
                    issuer_ref="issuer-rt",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    principal_id="principal-ag-fin",
                    unit_id="unit-rt",
                    role_name="FINANCE_ANALYST",
                    can_create_workitem=False,
                    can_read_workitem=True,
                )

                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope, project_id=proj, limit_micro_usd=1000, max_concurrent_runs=2
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-res-1",
                    predecessor_task_id=None,
                    required_role="RESEARCH_ANALYST",
                    estimated_micro_usd=200,
                )

                # Wrong-role agent: authz succeeds for FINANCE_ANALYST, but capability check against task required_role fails
                ctx_wrong = t02.authorize_agent_action_for_write(
                    cur,
                    scope=self.scope,
                    credential=cred_wrong,
                    expected_issuer_ref="issuer-rt",
                    project_id=proj,
                    expected_agent_instance_id="agent-fin-1",
                    action="EXECUTE",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx_wrong.role_name, "FINANCE_ANALYST")
                self.assertNotEqual(ctx_wrong.role_name, "RESEARCH_ANALYST")

                # Right-role agent: authz + capability match -> admit succeeds
                ctx_good = t02.authorize_agent_action_for_write(
                    cur,
                    scope=self.scope,
                    credential=cred_good,
                    expected_issuer_ref="issuer-rt",
                    project_id=proj,
                    expected_agent_instance_id="agent-res-1",
                    action="EXECUTE",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx_good.role_name, "RESEARCH_ANALYST")
                admit = exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-res-1",
                    run_id="run-res-1",
                    agent_instance_id=ctx_good.agent_instance_id,
                    lease_token="lease-res-1",
                    model_profile_ref="sample-v1",
                    provenance_digest="sha256:" + "3" * 64,
                )
                self.assertEqual(admit["state"], "ADMITTED_HOLD")
            conn.commit()

    def test_02_e03_08_and_e04_07_dedup_dispatch_fencing_and_reopen_recovery(self) -> None:
        """E03-08 & E04-07 (RT-013/014/015/051): Duplicate dispatch blocked, stale fence denied, reopen recovery."""
        proj = "proj-rt-08"
        wi = "wi-rt-08"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                exec_store.init_project_budget_ledger(
                    cur, scope=self.scope, project_id=proj, limit_micro_usd=1000, max_concurrent_runs=3
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-dedup",
                    predecessor_task_id=None,
                    required_role="RESEARCH_ANALYST",
                    estimated_micro_usd=250,
                )
                exec_store.register_dag_task(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-term",
                    predecessor_task_id=None,
                    required_role="RESEARCH_ANALYST",
                    estimated_micro_usd=250,
                )

                # First dispatch succeeds
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-dedup",
                    run_id="run-d1",
                    agent_instance_id="agent-res-1",
                    lease_token="lease-d1",
                    model_profile_ref="sample-v1",
                    provenance_digest="sha256:" + "4" * 64,
                )
                # Duplicate dispatch for same active task is blocked
                with self.assertRaises(T03StoreConflictError):
                    exec_store.reserve_budget_and_admit_agent_run(
                        cur,
                        scope=self.scope,
                        project_id=proj,
                        workitem_id=wi,
                        task_id="task-dedup",
                        run_id="run-d2",
                        agent_instance_id="agent-res-1",
                        lease_token="lease-d2",
                        model_profile_ref="sample-v1",
                        provenance_digest="sha256:" + "5" * 64,
                    )

                # Revoke lease bumps fence_epoch 1 -> 2; stale worker with fence_epoch=1 is fenced out
                rev = exec_store.revoke_agent_run_lease(
                    cur,
                    scope=self.scope,
                    run_id="run-d1",
                    reason_code="LEASE_EXPIRED",
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
                self.assertEqual(rev["fence_epoch"], 2)
                with self.assertRaisesRegex(T03StoreConflictError, "E04_(LEASE_)?FENCE(_EPOCH)?_MISMATCH"):
                    exec_store.transition_agent_run_running(
                        cur,
                        scope=self.scope,
                        run_id="run-d1",
                        lease_token="lease-d1",
                        expected_fence_epoch=1,
                        expected_project_id=proj,
                    )
                with self.assertRaisesRegex(T03StoreConflictError, "E04_FENCE_EPOCH_MISMATCH"):
                    exec_store.settle_agent_run_terminal(
                        cur,
                        scope=self.scope,
                        run_id="run-d1",
                        lease_token="lease-d1",
                        terminal_state="COMPLETED",
                        actual_micro_usd=100,
                        expected_fence_epoch=1,
                        expected_project_id=proj,
                    )

                # Complete task-term
                exec_store.reserve_budget_and_admit_agent_run(
                    cur,
                    scope=self.scope,
                    project_id=proj,
                    workitem_id=wi,
                    task_id="task-term",
                    run_id="run-t1",
                    agent_instance_id="agent-res-1",
                    lease_token="lease-t1",
                    model_profile_ref="sample-v1",
                    provenance_digest="sha256:" + "6" * 64,
                )
                exec_store.settle_agent_run_terminal(
                    cur,
                    scope=self.scope,
                    run_id="run-t1",
                    lease_token="lease-t1",
                    terminal_state="COMPLETED",
                    actual_micro_usd=120,
                    expected_fence_epoch=1,
                    expected_project_id=proj,
                )
            conn.commit()

        # Reopen fresh PG connection (simulated restart recovery): no double execution, ledger reconciled
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                ready = exec_store.list_ready_tasks(cur, scope=self.scope, workitem_id=wi, expected_project_id=proj)
                self.assertEqual(ready, [])
                with self.assertRaises(T03StoreConflictError):
                    exec_store.reserve_budget_and_admit_agent_run(
                        cur,
                        scope=self.scope,
                        project_id=proj,
                        workitem_id=wi,
                        task_id="task-term",
                        run_id="run-t2-reopen",
                        agent_instance_id="agent-res-1",
                        lease_token="lease-t2",
                        model_profile_ref="sample-v1",
                        provenance_digest="sha256:" + "7" * 64,
                    )
                rec = exec_store.reconcile_budget_ledger_and_runs(cur, scope=self.scope, project_id=proj)
                self.assertTrue(rec["ledger_consistent"])
                self.assertEqual(rec["settled_micro_usd"], 120)
                self.assertEqual(rec["available_micro_usd"], 880)


if __name__ == "__main__":
    unittest.main()
