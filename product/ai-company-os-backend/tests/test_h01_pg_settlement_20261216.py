"""Scoped SQL-call contract regression; cursor/RLS doubles, no physical PG."""
import unittest
from unittest.mock import patch
from app.core.agent_runtime.execution_coordinator import PostgresExecutionBridge, ExecutionCoordinatorError
from app.core.orchestrator import postgres_e03_e04_e09_execution_store as store
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreConflictError


class Cursor:
    def __init__(self, *rows):
        self.rows = list(rows)
        self.calls = []
    def execute(self, sql, params=None):
        self.calls.append((sql, params))
    def fetchone(self):
        return self.rows.pop(0)
    @property
    def updates(self):
        return [c for c in self.calls if c[0].startswith('UPDATE ')]


class SettlementBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.scope = T03Scope('tenant-a', 'company-a', 'env-a')
        self.rls = patch.object(store, 'verify_t03_rls_context')
        self.rls.start()
        self.addCleanup(self.rls.stop)
        self.bridge = PostgresExecutionBridge(scope=self.scope, project_id='project-a')

    def settle(self, cur, **kwargs):
        args = dict(scope=self.scope, run_id='run-a', lease_token='lease-a', terminal_state='COMPLETED', actual_micro_usd=60, expected_fence_epoch=1)
        args.update(kwargs)
        return store.settle_agent_run_terminal(cur, **args)

    def test_bridge_fenced_revoke(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 1, 100, 'RUNNING'))
        r = self.bridge.revoke_lease(cur, run_id='run-a', expected_fence_epoch=1, reason='cancelled')
        self.assertEqual((r['fence_epoch'], r['released_micro_usd']), (2, 100))
        self.assertEqual(len(cur.updates), 3)

    def test_bridge_stale_revoke_no_updates(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 2, 100, 'RUNNING'))
        with self.assertRaisesRegex(T03StoreConflictError, 'E04_FENCE_EPOCH_MISMATCH'):
            self.bridge.revoke_lease(cur, run_id='run-a', expected_fence_epoch=1, reason='cancelled')
        self.assertEqual(cur.updates, [])

    def test_bridge_invalid_fence_no_sql(self):
        cur = Cursor()
        with self.assertRaisesRegex(ExecutionCoordinatorError, 'E04_FENCE_EPOCH_INVALID'):
            self.bridge.revoke_lease(cur, run_id='run-a', expected_fence_epoch=True, reason='cancelled')
        self.assertEqual(cur.calls, [])

    def test_identical_terminal_settlement_read_only(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 'lease-a', 100, 'COMPLETED', 1), (60,))
        receipt = self.settle(cur)
        self.assertEqual((receipt['settled_micro_usd'], receipt['released_micro_usd'], receipt['idempotent_replay']), (60, 40, True))
        self.assertEqual(cur.updates, [])
        self.assertIn('FOR UPDATE', cur.calls[0][0])

    def test_different_cost_cannot_replay(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 'lease-a', 100, 'COMPLETED', 1), (59,))
        with self.assertRaisesRegex(T03StoreConflictError, 'E09_SETTLEMENT_REPLAY_CONFLICT'):
            self.settle(cur)
        self.assertEqual(cur.updates, [])

    def test_stale_missing_fence_and_revocation_cannot_replay(self):
        for state, fence, terminal in [('COMPLETED', 2, 'COMPLETED'), ('COMPLETED', None, 'COMPLETED'), ('REVOKED', 1, 'REVOKED'), ('CANCELLED', 1, 'COMPLETED')]:
            with self.subTest(state=state, fence=fence, terminal=terminal):
                cur = Cursor(('project-a', 'wi-a', 'task-a', 'lease-a', 100, state, 1))
                with self.assertRaises(T03StoreConflictError):
                    self.settle(cur, expected_fence_epoch=fence, terminal_state=terminal)
                self.assertEqual(cur.updates, [])

    def test_initial_settlement_original_updates(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 'lease-a', 100, 'RUNNING', 1))
        receipt = self.settle(cur)
        self.assertEqual((receipt['settled_micro_usd'], receipt['released_micro_usd']), (60, 40))
        self.assertEqual(len(cur.updates), 3)
        self.assertEqual(cur.updates[-1][1][:2], (100, 60))


    def test_bridge_project_bound_start(self):
        cur = Cursor(('wi-a', 'task-a', 'lease-a', 1, 'ADMITTED_HOLD'))
        result = self.bridge.start_running(cur, run_id='run-a', lease_token='lease-a', expected_fence_epoch=1)
        self.assertEqual(result['state'], 'RUNNING')
        self.assertIn('AND project_id = %s FOR UPDATE', cur.calls[0][0])
        self.assertEqual(cur.calls[0][1][-1], 'project-a')

    def test_bridge_cross_project_run_denied_before_mutation(self):
        for operation in ('start', 'revoke', 'settle'):
            with self.subTest(operation=operation):
                cur = Cursor(None)
                with self.assertRaisesRegex(store.T03StoreError, 'E04_RUN_NOT_FOUND'):
                    if operation == 'start':
                        self.bridge.start_running(cur, run_id='foreign-run', lease_token='lease-a', expected_fence_epoch=1)
                    elif operation == 'revoke':
                        self.bridge.revoke_lease(cur, run_id='foreign-run', expected_fence_epoch=1, reason='cancelled')
                    else:
                        self.bridge.settle_terminal(cur, run_id='foreign-run', lease_token='lease-a', expected_fence_epoch=1, terminal_state='COMPLETED', actual_micro_usd=60)
                self.assertIn('AND project_id = %s FOR UPDATE', cur.calls[0][0])
                self.assertEqual(cur.calls[0][1][-1], 'project-a')
                self.assertEqual(cur.updates, [])

    def test_bridge_project_bound_terminal_replay(self):
        cur = Cursor(('project-a', 'wi-a', 'task-a', 'lease-a', 100, 'COMPLETED', 1), (60,))
        result = self.bridge.settle_terminal(cur, run_id='run-a', lease_token='lease-a', terminal_state='COMPLETED', actual_micro_usd=60, expected_fence_epoch=1)
        self.assertTrue(result['idempotent_replay'])
        self.assertEqual(cur.calls[0][1][-1], 'project-a')
        self.assertEqual(cur.updates, [])

    def test_bridge_ready_tasks_same_project_and_predecessor(self):
        cur = Cursor()
        cur.fetchall = lambda: [('task-a',)]
        self.assertEqual(self.bridge.ready_tasks(cur, workitem_id='wi-a'), ['task-a'])
        self.assertIn('p.project_id = t.project_id', cur.calls[0][0])
        self.assertIn('AND t.project_id = %s', cur.calls[0][0])
        self.assertEqual(cur.calls[0][1][-1], 'project-a')

    def test_reservation_rejects_missing_same_project_predecessor(self):
        cur = Cursor(('pred-a', 100, 'PENDING'), None)
        with self.assertRaisesRegex(T03StoreConflictError, 'E03_PREDECESSOR_NOT_COMPLETED'):
            self.bridge.admit_and_reserve(cur, workitem_id='wi-a', task_id='task-a', run_id='run-a', agent_instance_id='agent-a', lease_token='lease-a', model_profile_ref='model-a', provenance_digest='sha256:' + 'a' * 64)
        self.assertIn('AND project_id = %s AND workitem_id = %s', cur.calls[1][0])
        self.assertEqual(cur.calls[1][1][-3:], ('project-a', 'wi-a', 'pred-a'))
        self.assertEqual(cur.updates, [])

    def test_bridge_rejects_missing_project_scope(self):
        for bad in (None, True, ''):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ExecutionCoordinatorError, 'E04_PROJECT_SCOPE_INVALID'):
                    PostgresExecutionBridge(scope=self.scope, project_id=bad)


if __name__ == '__main__':
    unittest.main()
