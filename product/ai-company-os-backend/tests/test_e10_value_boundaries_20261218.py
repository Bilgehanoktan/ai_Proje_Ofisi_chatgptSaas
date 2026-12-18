"""Imported E10 store boundary regressions; cursor and RLS doubles, not physical PG."""
import unittest
from unittest.mock import Mock, patch

from app.core.platform import postgres_e10_platform_ops_store as p
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreError


class E10ValueBoundaries(unittest.TestCase):
    def setUp(self):
        self.scope = T03Scope("t", "c", "e")
        guard = patch.object(p, "verify_t03_rls_context")
        guard.start()
        self.addCleanup(guard.stop)

    def test_billing_exact_integer_and_sha256(self):
        def call(cur, amount, digest):
            return p.record_billing_entry_d0(cur, scope=self.scope, entry_id="b", workitem_id="w",
                                             measured_micro_usd=amount, provenance_digest=digest)
        valid = "sha256:" + "a" * 64
        for amount, digest in [(True, valid), (1.0, valid), (-1, valid), (2**63, valid),
                               (0, "sha256:x"), (0, valid.upper()), (0, None)]:
            with self.subTest(amount=amount, digest=digest):
                cur = Mock()
                with self.assertRaisesRegex(T03StoreError, "E10_10_BILLING_INVALID"):
                    call(cur, amount, digest)
                cur.execute.assert_not_called()
        for amount in (0, 2**63 - 1):
            cur = Mock()
            self.assertIs(call(cur, amount, valid)["charge_allowed"], False)
            cur.execute.assert_called_once()

    def test_readiness_exact_integer_and_bounds(self):
        def call(cur, rps, ms):
            return p.record_readiness_probe(cur, scope=self.scope, probe_id="p", target_rps=rps, p95_ms=ms)
        for rps, ms in [(True, 0), (1.0, 0), (0, 0), (2**31, 0), (1, False),
                        (1, 0.0), (1, -1), (1, 2**31)]:
            with self.subTest(rps=rps, ms=ms):
                cur = Mock()
                with self.assertRaisesRegex(T03StoreError, "E10_15_READINESS_INVALID"):
                    call(cur, rps, ms)
                cur.execute.assert_not_called()
        for ms, status in [(0, "PASS_D0"), (500, "PASS_D0"), (501, "HOLD"), (2**31 - 1, "HOLD")]:
            cur = Mock()
            result = call(cur, 1, ms)
            self.assertEqual(result["status"], status)
            self.assertIs(result["prod_deploy_allowed"], False)
            cur.execute.assert_called_once()

    def test_feedback_exact_integer_and_bounds(self):
        def call(cur, score):
            return p.record_learning_feedback(cur, scope=self.scope, feedback_id="f", workitem_id="w",
                                              kpi_name="quality", score_bps=score, recommendation="review")
        for score in (True, 1.0, -1, 10001, None):
            with self.subTest(score=score):
                cur = Mock()
                with self.assertRaisesRegex(T03StoreError, "E10_17_SCORE_BPS_INVALID"):
                    call(cur, score)
                cur.execute.assert_not_called()
        for score in (0, 10000):
            cur = Mock()
            self.assertIs(call(cur, score)["auto_mutate_policy"], False)
            cur.execute.assert_called_once()
