"""E08 D0 sequence regression: the 2026-12-14 H01 decision removes mandatory IV."""
import unittest
from unittest.mock import Mock, patch

from app.api import postgres_e05_e08_projection_qa_service as qa


class TestH01QASequence(unittest.TestCase):
    def setUp(self):
        self.scope = qa.T03Scope("tenant-1", "company-1", "d0")
        self.cur = Mock()
        self.cur.fetchall.return_value = []
        self.guard = patch.object(qa, "verify_t03_rls_context")
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def record(self, stage="H01", principal="owner-1", verdict="PASS"):
        return qa.record_review_verdict(
            self.cur, scope=self.scope, workitem_id="wi-1", result_id="res-1",
            review_stage=stage, reviewer_principal_id=principal, verdict=verdict,
            provenance_digest="sha256:" + "a" * 64,
        )

    def prior(self, *rows):
        self.cur.fetchall.return_value = list(rows)

    def deny(self, reason, **kwargs):
        with self.assertRaisesRegex(qa.T03StoreConflictError, reason):
            self.record(**kwargs)
        self.assertEqual(self.cur.execute.call_count, 1)

    def test_qa_pass_without_iv_allows_h01_record_not_release(self):
        self.prior(("QA", "PASS", "reviewer-1"))
        result = self.record()
        self.assertEqual(result["result_state"], "RELEASE_HOLD")
        self.assertFalse(result["release_allowed"])
        self.assertEqual(self.cur.execute.call_count, 3)
        self.assertEqual(self.cur.execute.call_args_list[1].args[1][5], "H01")

    def test_missing_qa_denied(self):
        self.deny("E08_QA_PASS_REQUIRED_BEFORE_H01")

    def test_qa_fail_denied(self):
        self.prior(("QA", "FAIL", "reviewer-1"))
        self.deny("E08_QA_PASS_REQUIRED_BEFORE_H01")

    def test_qa_hold_denied(self):
        self.prior(("QA", "HOLD", "reviewer-1"))
        self.deny("E08_QA_PASS_REQUIRED_BEFORE_H01")

    def test_same_qa_reviewer_denied(self):
        self.prior(("QA", "PASS", "owner-1"))
        self.deny("E08_SEPARATION_OF_DUTIES_VIOLATION")

    def test_legacy_pass_record_compatible(self):
        self.prior(("QA", "PASS", "reviewer-1"), ("IV", "PASS", "legacy-1"))
        self.assertFalse(self.record()["release_allowed"])

    def test_same_legacy_reviewer_denied(self):
        self.prior(("QA", "PASS", "reviewer-1"), ("IV", "PASS", "owner-1"))
        self.deny("E08_SEPARATION_OF_DUTIES_VIOLATION")

    def test_legacy_failure_blocks_positive_decision(self):
        self.prior(("QA", "PASS", "reviewer-1"), ("IV", "FAIL", "legacy-1"))
        self.deny("E08_LEGACY_NEGATIVE_EVIDENCE_HOLD")

    def test_legacy_failure_allows_negative_decision_not_release(self):
        self.prior(("QA", "PASS", "reviewer-1"), ("IV", "FAIL", "legacy-1"))
        result = self.record(verdict="FAIL")
        self.assertTrue(result["remediation_required"])
        self.assertFalse(result["release_allowed"])

    def test_legacy_hold_does_not_require_new_iv(self):
        self.prior(("QA", "PASS", "reviewer-1"), ("IV", "HOLD", "legacy-1"))
        self.assertFalse(self.record()["release_allowed"])

    def test_qa_record_stays_fail_closed(self):
        result = self.record(stage="QA", principal="reviewer-1")
        self.assertEqual(result["result_state"], "QA_PASS")
        self.assertFalse(result["release_allowed"])

    def test_legacy_iv_still_requires_qa(self):
        self.deny("E08_QA_PASS_REQUIRED_BEFORE_IV", stage="IV")


if __name__ == "__main__":
    unittest.main()
