"""D0 service transaction boundary regression; driver and IAM/T03 doubles only."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.api import ceo_workitem_service as service


class TestCeoWorkItemTransactionFence(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()
        self.conn.autocommit = False
        self.cur = self.conn.cursor.return_value
        self.scope = SimpleNamespace(tenant_id="t", company_id="c", environment_id="d0")
        self.common = dict(scope=self.scope, credential="credential", now_epoch=1,
                           expected_issuer_ref="issuer")
        self.cmd = SimpleNamespace(project_revision_no=1)
        self.receipt = SimpleNamespace(workitem_id="wi", event_id="ev", version=1,
                                       idempotent_replay=False)
        self.post_auth = self.enterContext(patch.object(service, "authorize_and_persist_workitem_atomic"))
        self.post_auth.return_value = (object(), self.receipt)
        self.read_auth = self.enterContext(patch.object(service, "authorize_human_action_for_write"))
        self.cur.fetchone.side_effect = [("wi", "proj", 1, 1, "RESEARCH", "1", "binding", "human"),
                                         ("ev",), (False,)]

    def post(self):
        return service.ceo_post_workitem(self.conn, command=self.cmd, **self.common)

    def get(self):
        return service.ceo_get_workitem_same_id(self.conn, project_id="proj", workitem_id="wi",
                                                 **self.common)

    def test_autocommit_and_unknown_transport_denied_before_cursor(self):
        for value in (True, None, 0, "false"):
            with self.subTest(value=value):
                self.conn.autocommit = value
                for result in (self.post(), self.get()):
                    self.assertEqual((result.status_code, result.reason), (403, "T02_AUTHZ_DENIED"))
        self.conn.cursor.assert_not_called()
        self.post_auth.assert_not_called()
        self.read_auth.assert_not_called()
        self.conn.commit.assert_not_called()

    def test_successful_post_closes_before_commit_and_remains_hold(self):
        result = self.post()
        self.assertEqual((result.status_code, result.workitem_id, result.decision), (201, "wi", "HOLD"))
        self.assertTrue(result.committed)
        self.assertFalse(result.dispatch_allowed)
        self.assertFalse(result.protected_commit_ratified)
        self.assertLess(self.conn.mock_calls.index(unittest.mock.call.cursor().close()),
                        self.conn.mock_calls.index(unittest.mock.call.commit()))
        self.conn.rollback.assert_not_called()

    def test_idempotent_replay_preserves_hold(self):
        self.receipt.idempotent_replay = True
        result = self.post()
        self.assertEqual((result.status_code, result.outcome, result.decision), (200, "REPLAYED", "HOLD"))
        self.conn.commit.assert_called_once()

    def test_unexpected_precommit_failure_rolls_back(self):
        self.post_auth.side_effect = RuntimeError("driver error")
        with self.assertRaisesRegex(RuntimeError, "driver error"):
            self.post()
        self.conn.rollback.assert_called_once()
        self.cur.close.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_cursor_close_failure_prevents_commit(self):
        self.cur.close.side_effect = RuntimeError("cursor close")
        with self.assertRaisesRegex(RuntimeError, "cursor close"):
            self.post()
        self.conn.rollback.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_original_error_preserved_on_cleanup_failure(self):
        self.post_auth.side_effect = RuntimeError("original")
        self.cur.close.side_effect = RuntimeError("close")
        self.conn.rollback.side_effect = RuntimeError("rollback")
        with self.assertRaisesRegex(RuntimeError, "original"):
            self.post()
        self.conn.commit.assert_not_called()

    def test_commit_driver_error_returns_unknown_without_retry(self):
        self.conn.commit.side_effect = RuntimeError("driver commit error")
        result = self.post()
        self.assertEqual((result.status_code, result.outcome, result.workitem_id), (503, "UNKNOWN", "wi"))
        self.assertFalse(result.committed)
        self.assertFalse(result.protected_commit_ratified)
        self.conn.commit.assert_called_once()
        self.conn.rollback.assert_not_called()

    def test_commit_interrupt_preserves_unknown_without_rollback(self):
        self.conn.commit.side_effect = KeyboardInterrupt()
        with self.assertRaisesRegex(service.CommitInterruptedError, "COMMIT_OUTCOME_UNKNOWN") as caught:
            self.post()
        self.assertIsInstance(caught.exception.__cause__, KeyboardInterrupt)
        self.conn.commit.assert_called_once()
        self.conn.rollback.assert_not_called()

    def test_read_auth_driver_failure_rolls_back_and_closes(self):
        self.read_auth.side_effect = RuntimeError("auth read")
        with self.assertRaisesRegex(RuntimeError, "auth read"):
            self.get()
        self.conn.rollback.assert_called_once()
        self.cur.close.assert_called_once()
        self.cur.execute.assert_not_called()

    def test_readback_driver_failure_rolls_back_and_closes(self):
        self.cur.execute.side_effect = RuntimeError("readback")
        with self.assertRaisesRegex(RuntimeError, "readback"):
            self.get()
        self.conn.rollback.assert_called_once()
        self.cur.close.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_read_success_remains_hold_and_releases_fence(self):
        result = self.get()
        self.assertEqual((result.status_code, result.workitem_id, result.freshness, result.decision),
                         (200, "wi", "CURRENT", "HOLD"))
        self.assertFalse(result.dispatch_allowed)
        self.conn.rollback.assert_called_once()
        self.cur.close.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_read_denial_does_not_read_resource(self):
        self.read_auth.side_effect = service.T02AuthzDeniedError("T02_AUTHZ_DENIED")
        result = self.get()
        self.assertEqual((result.status_code, result.reason), (403, "T02_AUTHZ_DENIED"))
        self.cur.execute.assert_not_called()
        self.conn.rollback.assert_called_once()
        self.cur.close.assert_called_once()

    def test_known_denial_with_failed_rollback_does_not_return_clean_response(self):
        self.post_auth.side_effect = service.T02AuthzDeniedError("T02_AUTHZ_DENIED")
        self.conn.rollback.side_effect = RuntimeError("rollback failure")
        with self.assertRaisesRegex(RuntimeError, "rollback failure"):
            self.post()
        self.conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
