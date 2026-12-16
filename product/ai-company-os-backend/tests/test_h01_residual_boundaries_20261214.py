"""D0 residual task regressions; cursor/RLS doubles, no physical PostgreSQL."""
import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreError, T03StoreConflictError
from app.core.platform import postgres_e10_platform_ops_store as p
from app.engines.worktypes import postgres_xw1_excel_engine as x
from app.engines.worktypes import postgres_obl_obligation_engine as o


class Residual(unittest.TestCase):
    def setUp(self):
        self.scope = T03Scope("t", "c", "e")
        for module in (p, x, o):
            mock = patch.object(module, "verify_t03_rls_context")
            mock.start()
            self.addCleanup(mock.stop)

    def test_excel_epochs(self):
        for epoch, serial, iso in (("1900", "1", "1900-01-01"), ("1900", "59", "1900-02-28"),
                                   ("1900", "61", "1900-03-01"), ("1904", "0", "1904-01-01"),
                                   ("1904", "1", "1904-01-02")):
            with self.subTest(epoch=epoch, serial=serial):
                self.assertEqual(x.parse_locale_date(serial, excel_epoch=epoch), iso)

    def test_excel_rejects_ambiguous_serial(self):
        for raw, epoch in (("61", None), ("60", "1900"), ("0", "1900"), ("1", "bogus"),
                           ("99999999", "1904"), ("1.5", "1900"), ("-1", "1900"), ("", "1900")):
            with self.subTest(raw=raw, epoch=epoch), self.assertRaises(T03StoreError):
                x.parse_locale_date(raw, excel_epoch=epoch)
        self.assertEqual(x.parse_locale_date("01/02/2026", locale="en-US"), "2026-01-02")
        self.assertEqual(x.parse_locale_date("01.02.2026"), "2026-02-01")
        with self.assertRaises(T03StoreError):
            x.parse_locale_date("01/02/2026")

    def test_staging_dates_and_numbers(self):
        cur = Mock()
        cur.fetchone.return_value = (2,)
        out = x.stage_and_reconcile_xw1_rows(cur, scope=self.scope, workbook_id="w",
                rows=[{"date": "61", "amount": "1.234,50"}], numeric_columns=["amount"],
                date_columns=("date",), excel_date_epoch="1900")
        self.assertIn("AND state = 'MAPPING_APPROVED'", cur.execute.call_args_list[0].args[0])
        self.assertIn("INSERT INTO", cur.execute.call_args_list[1].args[0])
        args = cur.execute.call_args_list[1].args[1]
        self.assertEqual(json.loads(args[5]), {"date": "1900-03-01", "amount": "1234.50"})
        self.assertEqual(args[6], x._sha256_bytes(args[5].encode("ascii")))
        self.assertEqual(out["state"], "STAGED")
        self.assertEqual(out["staged_row_count"], 1)
        self.assertEqual(out["reconciliation_digest"], x._sha256_obj({"row_count": 1, "rows": [json.loads(args[5])]}))

    def test_staging_invalid_later_row_no_write(self):
        for rows, numeric, dates in (([{"d": "61"}, {"d": "60"}], [], ("d",)),
                                    ([{"d": "61"}, {}], [], ("d",)),
                                    ([{"d": "61"}], ["d"], ("d",)),
                                    ([{"n": "1,25"}, {}], ["n"], ()),
                                    ([{"n": "1,25"}, {"n": 2}], ["n"], ()),
                                    ([{"n": "1,25"}, [("n", "2")]], ["n"], ()),
                                    ([{"n": "1,25"}], ["n", "n"], ())):
            cur = Mock()
            with self.subTest(rows=rows, numeric=numeric, dates=dates):
                with self.assertRaises(T03StoreError):
                    x.stage_and_reconcile_xw1_rows(cur, scope=self.scope, workbook_id="w", rows=rows,
                            numeric_columns=numeric, date_columns=dates, excel_date_epoch="1900")
                cur.execute.assert_not_called()
        cur = Mock()
        with self.assertRaises(T03StoreError):
            x.stage_and_reconcile_xw1_rows(cur, scope=self.scope, workbook_id="w", rows=[{"n": "1"}],
                    numeric_columns=[], locale="unknown")
        cur.execute.assert_not_called()
        cur.connection.autocommit = True
        with self.assertRaisesRegex(T03StoreError, "TRANSACTION_REQUIRED"):
            x.stage_and_reconcile_xw1_rows(cur, scope=self.scope, workbook_id="w", rows=[{"n": "1"}], numeric_columns=["n"])
        cur.execute.assert_not_called()
        cur = Mock()
        cur.fetchone.return_value = None
        with self.assertRaisesRegex(T03StoreConflictError, "INVALID_STATE_FOR_STAGING"):
            x.stage_and_reconcile_xw1_rows(cur, scope=self.scope, workbook_id="w", rows=[{"n": "1"}], numeric_columns=["n"])
        self.assertEqual(cur.execute.call_count, 1)
        self.assertNotIn("INSERT INTO", cur.execute.call_args.args[0])

    def test_mapping_and_restore_reject_bad_id(self):
        for ident in (None, "", "  ", True):
            cur = Mock()
            with self.assertRaises(T03StoreError):
                x.approve_xw1_mapping_and_formulas(cur, scope=self.scope, workbook_id="w",
                        approver_principal_id=ident, column_mapping={"A": "a"}, formulas={})
            cur.execute.assert_not_called()
            with self.assertRaises(T03StoreError):
                x.restore_xw1_from_quarantine(cur, scope=self.scope, workbook_id="w", iv_reviewer_id=ident)
            cur.execute.assert_not_called()

    def test_quarantine_restore_never_releases(self):
        cur = Mock()
        cur.fetchone.side_effect = [("a", "QUARANTINE_HOLD"), (3,)]
        out = x.restore_xw1_from_quarantine(cur, scope=self.scope, workbook_id="w", iv_reviewer_id="b")
        self.assertEqual(out["state"], "DELIVERY_HOLD")
        self.assertIs(out["release_allowed"], False)
        cur.reset_mock()
        cur.fetchone.side_effect = [("a", "QUARANTINE_HOLD")]
        with self.assertRaises(T03StoreConflictError):
            x.restore_xw1_from_quarantine(cur, scope=self.scope, workbook_id="w", iv_reviewer_id="a")
        self.assertEqual(cur.execute.call_count, 1)

    def test_deadline_rejects_invalid_input(self):
        for local, zone in (("2026-01-01", "UTC"), (None, "UTC"), ("2026-01-01T12:00", 1),
                            ("2026-01-01T12:00", "/etc/localtime"), ("2026-01-01T12:00", "../UTC"),
                            ("2026-01-01T12:00+01:00", "UTC")):
            with self.subTest(local=local, zone=zone), self.assertRaises(T03StoreError):
                o.compute_tzdb_deadline(local, zone)

    def test_recurrence_invalid_days(self):
        for days in (True, 1.5, 0, 10**12):
            with self.subTest(days=days), self.assertRaises(T03StoreError):
                o.compute_dst_aware_recurrence("2026-01-01T12:00", "UTC", days)

    def test_escalation_exact_boundaries(self):
        for delta, level in ((0, "CRITICAL_OVERDUE_HOLD"), (1, "HIGH_24H_HOLD"),
                             (86400, "HIGH_24H_HOLD"), (86401, "MEDIUM_72H_HOLD"),
                             (259200, "MEDIUM_72H_HOLD"), (259201, "NORMAL_MONITOR_HOLD")):
            out = o.evaluate_obligation_escalation(obligation_id="o", due_utc_epoch=100+delta,
                    server_now_epoch=100, legal_iv_completed=False)
            self.assertEqual(out["escalation_level"], level)
            self.assertTrue(all(out[k] is False for k in ("external_notification_allowed", "legal_decision_ratified", "spend_allowed", "bid_allowed")))
        out = o.evaluate_obligation_escalation(obligation_id="o", due_utc_epoch=100, server_now_epoch=100, legal_iv_completed=True)
        self.assertEqual(out["escalation_level"], "NONE_REVIEWED_HOLD")
        self.assertIs(out["legal_decision_ratified"], False)

    def test_escalation_rejects_coerced_inputs(self):
        for due, now, reviewed in ((True, 100, False), (100, 1.5, False), (100, 100, "false")):
            with self.assertRaises(T03StoreError):
                o.evaluate_obligation_escalation(obligation_id="o", due_utc_epoch=due, server_now_epoch=now, legal_iv_completed=reviewed)

    def test_quota_exact_int_and_cap(self):
        from datetime import date
        sha = "sha256:" + "a" * 64
        for delta in (True, 1.5, -1, 2**63):
            cur = Mock()
            cur.connection.autocommit = False
            with self.assertRaises(T03StoreError):
                p.consume_monthly_quota_atomic(
                    cur, scope=self.scope, subscription_id="s", delta_micro_usd=delta,
                    idempotency_key="k1", provenance_digest=sha,
                )
            cur.execute.assert_not_called()
        cur = Mock()
        cur.connection.autocommit = False
        cur.fetchone.side_effect = [
            (100, "ACTIVE", date(2026, 12, 1), 0),
            (date(2026, 12, 1),),
            None,
            ("k2",),
            (100,),
        ]
        out = p.consume_monthly_quota_atomic(
            cur, scope=self.scope, subscription_id="s", delta_micro_usd=100,
            idempotency_key="k2", provenance_digest=sha,
        )
        self.assertEqual(out["remaining_micro_usd"], 0)
        self.assertTrue(any("FOR UPDATE" in c.args[0] for c in cur.execute.call_args_list))
        cur.reset_mock()
        cur.connection.autocommit = False
        cur.fetchone.side_effect = [(100, "ACTIVE", date(2026, 12, 1), 0), (date(2026, 12, 1),), None]
        with self.assertRaises(T03StoreConflictError):
            p.consume_monthly_quota_atomic(
                cur, scope=self.scope, subscription_id="s", delta_micro_usd=101,
                idempotency_key="k3", provenance_digest=sha,
            )

    def test_template_subscription_bounds(self):
        for projects, cap in ((True, 1), (2**31, 1), (1, False), (1, 2**63)):
            cur = Mock()
            with self.assertRaises(T03StoreError):
                p.upsert_subscription(cur, scope=self.scope, subscription_id="s", tier="D0_SANDBOX", max_projects=projects, max_monthly_micro_usd=cap)
            cur.execute.assert_not_called()
        for worktypes, cap in (("XW1", 1), ([""], 1), (["XW1"], True), (["XW1"], 2**63)):
            cur = Mock()
            with self.assertRaises(T03StoreError):
                p.register_company_template(cur, scope=self.scope, template_id="t", template_name="T", default_worktypes=worktypes, quota_cap_micro_usd=cap)
            cur.execute.assert_not_called()

    def test_backup_metadata_not_bytes(self):
        cur = Mock()
        out = p.record_backup_dr_manifest(cur, scope=self.scope, backup_id="b", table_count=2, verified_at_epoch=100)
        digest = out["snapshot_sha256"]
        cur.fetchone.return_value = (digest, 2, 100)
        proof = p.verify_backup_restore_precheck(cur, scope=self.scope, backup_id="b", expected_snapshot_sha256=digest)
        self.assertIs(proof["metadata_only"], True)
        self.assertIs(proof["backup_bytes_verified"], False)
        self.assertIs(proof["restore_verified"], False)
        with self.assertRaises(T03StoreConflictError):
            p.verify_backup_restore_precheck(cur, scope=self.scope, backup_id="b", expected_snapshot_sha256=digest, snapshot_bytes=b"synthetic")

    def test_backup_exact_bytes_not_restore(self):
        cur = Mock()
        artifact = b"synthetic artifact, not a database dump"
        out = p.record_backup_dr_manifest(cur, scope=self.scope, backup_id="b", table_count=2, verified_at_epoch=100, snapshot_bytes=artifact)
        digest = "sha256:" + hashlib.sha256(artifact).hexdigest()
        self.assertEqual(out["snapshot_sha256"], digest)
        cur.fetchone.return_value = (digest, 2, 100)
        proof = p.verify_backup_restore_precheck(cur, scope=self.scope, backup_id="b", expected_snapshot_sha256=digest, snapshot_bytes=artifact)
        self.assertIs(proof["backup_bytes_verified"], True)
        self.assertIs(proof["metadata_only"], False)
        self.assertIs(proof["restore_verified"], False)
        self.assertIs(proof["prod_restore_allowed"], False)
        for bad in (None, b"", b"tampered"):
            with self.assertRaises((T03StoreError, T03StoreConflictError)):
                p.verify_backup_restore_precheck(cur, scope=self.scope, backup_id="b", expected_snapshot_sha256=digest, snapshot_bytes=bad)


if __name__ == "__main__":
    unittest.main()
