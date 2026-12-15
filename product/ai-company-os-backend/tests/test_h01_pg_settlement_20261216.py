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


if __name__ == '__main__':
    unittest.main()
