"""Scoped D0 regressions: exact locale input, formula drift, wall-clock recurrence.

No physical PG or RLS acceptance; cursor tests use test doubles.
"""
from decimal import Decimal
import unittest
from unittest.mock import Mock, patch

from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope, T03StoreConflictError, T03StoreError,
)
from app.engines.worktypes.postgres_xw1_excel_engine import (
    _sha256_obj, detect_mapping_drift, parse_locale_date, parse_locale_decimal,
)
from app.engines.worktypes.postgres_obl_obligation_engine import (
    compute_tzdb_deadline, generate_obligation_notification_draft,
)


class Regression(unittest.TestCase):
    def setUp(self):
        for module in ("postgres_xw1_excel_engine", "postgres_obl_obligation_engine"):
            p = patch("app.engines.worktypes." + module + ".verify_t03_rls_context")
            p.start()
            self.addCleanup(p.stop)

    def test_valid_locale(self):
        self.assertEqual(parse_locale_decimal("1.234.567,89", locale="tr-TR"), Decimal("1234567.89"))
        self.assertEqual(parse_locale_decimal("-1,234.50", locale="en-US"), Decimal("-1234.50"))
        self.assertEqual(parse_locale_decimal("0,01"), Decimal("0.01"))

    def test_nonfinite(self):
        for value in ("NaN", "sNaN", "Infinity", "-Infinity", "1e3"):
            with self.subTest(value=value), self.assertRaises(T03StoreError):
                parse_locale_decimal(value)

    def test_bad_grouping(self):
        for locale, value in (("tr-TR", "1.23,45"), ("tr-TR", "1..234"),
                              ("en-US", "1,23.45"), ("en-US", "1,,000"), ("en-US", "1_000")):
            with self.subTest(value=value), self.assertRaises(T03StoreError):
                parse_locale_decimal(value, locale=locale)

    def test_date(self):
        self.assertEqual(parse_locale_date("29.02.2024"), "2024-02-29")
        self.assertEqual(parse_locale_date("12/13/2026", locale="en-US"), "2026-12-13")
        with self.assertRaises(T03StoreError):
            parse_locale_date("2026-12-13", locale="unknown")
        with self.assertRaises(T03StoreError):
            parse_locale_date("29.02.2026")

    def test_mapping_equal_graph_changed_text(self):
        cur = Mock()
        scope = T03Scope("t", "c", "e")
        mapping = {"X": "x"}
        cur.fetchone.return_value = (_sha256_obj({"mapping": mapping, "formulas": {"C1": ["A1", "B1"]}}),)
        cur.fetchall.return_value = [("C1", "=A1+B1")]
        self.assertFalse(detect_mapping_drift(cur, scope=scope, workbook_id="w",
                        observed_column_mapping=mapping, observed_formulas={"C1": "=A1+B1"})["drift_detected"])
        with self.assertRaises(T03StoreConflictError):
            detect_mapping_drift(cur, scope=scope, workbook_id="w",
                                 observed_column_mapping=mapping, observed_formulas={"C1": "=A1-B1"})

    def draft(self, local, days, stored_delta=0):
        cur = Mock()
        scope = T03Scope("t", "c", "e")
        base = compute_tzdb_deadline(local, "Europe/Berlin")["due_utc_epoch"]
        cur.fetchone.side_effect = [("norm", "DE", "Europe/Berlin", local, base + stored_delta, days, "RECORDED"),
                                    (base - 3600,), ("DRAFT_READY_HOLD",)]
        return cur, scope

    def test_draft_spring(self):
        cur, scope = self.draft("2026-03-20T10:00:00", 15)
        out = generate_obligation_notification_draft(cur, scope=scope, obligation_id="o")
        self.assertEqual(out["next_cycle_utc_epoch"],
                         compute_tzdb_deadline("2026-04-04T10:00:00", "Europe/Berlin")["due_utc_epoch"])
        self.assertTrue(all(out[k] is False for k in ("spend_allowed", "bid_allowed", "release_allowed", "external_effect_allowed")))

    def test_draft_fall(self):
        cur, scope = self.draft("2026-10-20T10:00:00", 10)
        out = generate_obligation_notification_draft(cur, scope=scope, obligation_id="o")
        self.assertEqual(out["next_cycle_utc_epoch"],
                         compute_tzdb_deadline("2026-10-30T10:00:00", "Europe/Berlin")["due_utc_epoch"])

    def test_draft_gap_fold(self):
        for local, code in (("2026-03-28T02:30:00", "ERR_TIMEZONE_GAP"),
                            ("2026-10-24T02:30:00", "ERR_TIMEZONE_FOLD_AMBIGUOUS")):
            with self.subTest(code=code):
                cur, scope = self.draft(local, 1)
                with self.assertRaisesRegex(T03StoreError, code):
                    generate_obligation_notification_draft(cur, scope=scope, obligation_id="o")
                self.assertEqual(cur.execute.call_count, 1)

    def test_draft_drift(self):
        cur, scope = self.draft("2026-03-20T10:00:00", 15, 1)
        with self.assertRaisesRegex(T03StoreConflictError, "OBL_06_STORED_DEADLINE_DRIFT"):
            generate_obligation_notification_draft(cur, scope=scope, obligation_id="o")
        self.assertEqual(cur.execute.call_count, 1)

    def test_nonrecurring(self):
        cur, scope = self.draft("2026-03-20T10:00:00", 0)
        self.assertIsNone(generate_obligation_notification_draft(cur, scope=scope, obligation_id="o")["next_cycle_utc_epoch"])


if __name__ == "__main__":
    unittest.main()
