"""Oracle & negative regression tests for WT-XW1-01..10, WT-OBL-01..06, and E10-08..17 SaaS ops."""
from __future__ import annotations

from decimal import Decimal
import io
import unittest
from unittest.mock import patch
import zipfile

from app.core.platform import postgres_e10_platform_ops_store as e10_ops
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreConflictError, T03StoreError
from app.engines.worktypes.postgres_obl_obligation_engine import (
    compute_dst_aware_recurrence,
    compute_tzdb_deadline,
    evaluate_obligation_escalation,
    validate_hob_expert_payload,
    validate_obligation_applicability_r27,
)
from app.engines.worktypes.postgres_xw1_excel_engine import (
    compute_workbook_diff,
    detect_staging_duplicates_and_layout,
    parse_formula_ast,
    parse_formula_ast_and_check_cycles,
    parse_locale_date,
    parse_locale_decimal,
    validate_ooxml_package_safe,
)


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        for k, v in entries.items():
            zf.writestr(k, v)
    return buf.getvalue()


class _FakeCur:
    def __init__(self, rows: list[tuple | None]):
        self._rows = list(rows)
        self.queries: list[str] = []

    def execute(self, sql: str, _params: tuple = ()) -> None:
        self.queries.append(sql)

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None


class Xw1OblSaasOracleTests(unittest.TestCase):
    def test_xw1_01_external_links_rejected(self) -> None:
        with self.assertRaises(T03StoreError) as cm1:
            validate_ooxml_package_safe(_zip_bytes({"xl/externalLinks/externalLink1.xml": b"<ext/>"}))
        self.assertEqual(str(cm1.exception), "XW1_01_EXTERNAL_LINK_REJECTED")

        with self.assertRaises(T03StoreError) as cm2:
            validate_ooxml_package_safe(
                _zip_bytes({"xl/_rels/workbook.xml.rels": b'<Relationship Target="https://evil.example" TargetMode="External"/>'})
            )
        self.assertEqual(str(cm2.exception), "XW1_01_EXTERNAL_LINK_REJECTED")

    def test_xw1_03_true_formula_ast_strings_ranges_syntax_and_forbidden_funcs(self) -> None:
        # String literal containing "B1" must NOT become a cell dependency
        parsed = parse_formula_ast('=IF(A1>0, "B1", SUM(C1:C3))')
        self.assertEqual(parsed["ast"]["type"], "call")
        self.assertEqual(parsed["ast"]["func"], "IF")
        self.assertEqual(parsed["dependencies"], ["A1", "C1", "C2", "C3"])

        # Range cycle detection through true AST expansion
        with self.assertRaises(T03StoreConflictError) as cm_cyc:
            parse_formula_ast_and_check_cycles({"A2": "=SUM(A1:A3)", "A3": "=A2+1"})
        self.assertIn("XW1_03_FORMULA_CYCLE_DETECTED", str(cm_cyc.exception))

        # Forbidden dynamic/external functions rejected
        for bad_expr in ('=WEBSERVICE("https://x")', '=INDIRECT("A1")', '=HYPERLINK("https://x")'):
            with self.assertRaises(T03StoreError) as cm_fn:
                parse_formula_ast(bad_expr)
            self.assertIn("XW1_03_FORBIDDEN_FORMULA_FUNCTION", str(cm_fn.exception))

        # Unbalanced parens / trailing operator syntax error
        for bad_syn in ("=SUM(A1,B1", "=A1+", "=()"):
            with self.assertRaises(T03StoreError) as cm_syn:
                parse_formula_ast(bad_syn)
            self.assertIn("XW1_03_FORMULA_SYNTAX_ERROR", str(cm_syn.exception))

    def test_xw1_04_locale_grouping_and_date_negatives(self) -> None:
        self.assertEqual(parse_locale_decimal("1.234.567,89", locale="tr-TR"), Decimal("1234567.89"))
        self.assertEqual(parse_locale_decimal("1,234,567.89", locale="en-US"), Decimal("1234567.89"))
        # Malformed grouping rejected
        with self.assertRaises(T03StoreError):
            parse_locale_decimal("1.23.456,00", locale="tr-TR")
        with self.assertRaises(T03StoreError):
            parse_locale_decimal("1,23,456.00", locale="en-US")
        with self.assertRaises(T03StoreError):
            parse_locale_decimal("NaN", locale="en-US")
        self.assertEqual(parse_locale_date("14.12.2026", locale="tr-TR"), "2026-12-14")

    def test_obl_01_02_03_04_hob_r27_and_dst_oracles(self) -> None:
        # R27 unknown applicability rejected fail-closed
        with self.assertRaises(T03StoreError) as cm_r27:
            validate_obligation_applicability_r27(
                legal_basis_ref="KVKK-m12",
                jurisdiction="TR",
                legal_source_provenance_sha256="sha256:" + "a" * 64,
                applicability_status="UNKNOWN",
            )
        self.assertEqual(str(cm_r27.exception), "ERR_R27_APPLICABILITY_UNKNOWN")

        ok_r27 = validate_obligation_applicability_r27(
            legal_basis_ref="KVKK-m12",
            jurisdiction="TR",
            legal_source_provenance_sha256="sha256:" + "a" * 64,
            applicability_status="APPLICABLE",
        )
        self.assertFalse(ok_r27["external_effect_allowed"])

        # HOB payload positive & NO_SPEND/NO_BID negative
        ok_hob = validate_hob_expert_payload(
            {
                "obligation_id": "obl-1",
                "expert_principal_id": "legal-exp-1",
                "legal_basis_ref": "KVKK-m12",
                "jurisdiction": "TR",
                "tz_name": "Europe/Istanbul",
                "due_local_iso": "2026-12-31T17:00:00",
            }
        )
        self.assertFalse(ok_hob["spend_allowed"])
        self.assertFalse(ok_hob["bid_allowed"])

        with self.assertRaises(T03StoreError) as cm_ns:
            validate_hob_expert_payload(
                {
                    "obligation_id": "obl-2",
                    "expert_principal_id": "legal-exp-1",
                    "legal_basis_ref": "KVKK-m12",
                    "jurisdiction": "TR",
                    "tz_name": "Europe/Istanbul",
                    "due_local_iso": "2026-12-31T17:00:00",
                    "spend_allowed": True,
                }
            )
        self.assertEqual(str(cm_ns.exception), "OBL_04_NO_SPEND_NO_BID_VIOLATION")

        # DST gap / fold / recurrence preserved
        with self.assertRaises(T03StoreError) as cm_gap:
            compute_tzdb_deadline("2026-03-29T02:30:00", "Europe/Berlin")
        self.assertEqual(str(cm_gap.exception), "ERR_TIMEZONE_GAP")
        rec = compute_dst_aware_recurrence("2026-03-20T10:00:00", "Europe/Berlin", 15)
        self.assertTrue(rec["dst_changed"])

        # WT-OBL-06: escalation boundaries (external notification & legal decision always False)
        esc_hi = evaluate_obligation_escalation(
            obligation_id="obl-1", due_utc_epoch=1700010000, server_now_epoch=1700000000, legal_iv_completed=False
        )
        self.assertEqual(esc_hi["escalation_level"], "HIGH_24H_HOLD")
        self.assertFalse(esc_hi["external_notification_allowed"])
        self.assertFalse(esc_hi["legal_decision_ratified"])

        esc_over = evaluate_obligation_escalation(
            obligation_id="obl-1", due_utc_epoch=1700000000, server_now_epoch=1700000500, legal_iv_completed=False
        )
        self.assertEqual(esc_over["escalation_level"], "CRITICAL_OVERDUE_HOLD")

    def test_e10_09_and_e10_14_atomic_quota_and_corrupt_backup_hash(self) -> None:
        scope = T03Scope("t1", "c1", "d0")
        with patch.object(e10_ops, "verify_t03_rls_context", return_value={"current_user": "cl06_d0_runner"}):
            # Quota deduction success & exceeded rejection
            cur_ok = _FakeCur([(1000, "ACTIVE")])
            res = e10_ops.consume_monthly_quota_atomic(cur_ok, scope=scope, subscription_id="sub-1", delta_micro_usd=400)
            self.assertEqual(res["remaining_micro_usd"], 600)

            cur_over = _FakeCur([(300, "ACTIVE")])
            with self.assertRaises(T03StoreConflictError) as cm_q:
                e10_ops.consume_monthly_quota_atomic(cur_over, scope=scope, subscription_id="sub-1", delta_micro_usd=400)
            self.assertEqual(str(cm_q.exception), "E10_09_MONTHLY_QUOTA_EXCEEDED")

            # Corrupt backup hash rejected
            cur_bk = _FakeCur([("sha256:" + "a" * 64, 14, False)])
            with self.assertRaises(T03StoreConflictError) as cm_bk:
                e10_ops.verify_backup_restore_precheck(
                    cur_bk, scope=scope, backup_id="bk-1", expected_snapshot_sha256="sha256:" + "f" * 64
                )
            self.assertIn("SHA256_MISMATCH", str(cm_bk.exception))

    def test_xw1_05_staging_layout_duplicates_and_xw1_07_diff_and_e10_17_learning(self) -> None:
        # WT-XW1-05: layout & duplicate key detection
        ok_stage = detect_staging_duplicates_and_layout(
            [{"sku": "A1", "qty": 10}, {"sku": "A2", "qty": 20}],
            required_columns=("sku", "qty"),
            key_column="sku",
        )
        self.assertEqual(ok_stage["unique_keys"], 2)
        with self.assertRaises(T03StoreError) as cm_lay:
            detect_staging_duplicates_and_layout([{"sku": "A1"}], required_columns=("sku", "qty"), key_column="sku")
        self.assertIn("XW1_05_LAYOUT_MISMATCH", str(cm_lay.exception))
        with self.assertRaises(T03StoreConflictError) as cm_dup:
            detect_staging_duplicates_and_layout(
                [{"sku": "A1", "qty": 1}, {"sku": "A1", "qty": 2}],
                required_columns=("sku", "qty"),
                key_column="sku",
            )
        self.assertIn("XW1_05_DUPLICATE_KEY_DETECTED", str(cm_dup.exception))

        # WT-XW1-07: deterministic workbook diff
        diff = compute_workbook_diff(
            [{"sku": "A1", "qty": 10}, {"sku": "A2", "qty": 20}],
            [{"sku": "A1", "qty": 15}, {"sku": "A3", "qty": 30}],
            key_column="sku",
        )
        self.assertEqual(diff["added"], ["A3"])
        self.assertEqual(diff["removed"], ["A2"])
        self.assertEqual(diff["modified"], ["A1"])
        self.assertEqual(diff["unchanged_count"], 0)
        self.assertTrue(diff["diff_digest"].startswith("sha256:"))

        # E10-17: governed learning promotion, rollback & SoD
        prov = "sha256:" + "d" * 64
        rb = e10_ops.evaluate_learning_promotion_and_rollback(
            feedback_provenance_sha256=prov,
            kpi_bps=7200,
            min_kpi_bps=8500,
            reviewer_principal_id="rev-1",
            author_principal_id="auth-1",
            rollback_target_version="v1.0.0",
        )
        self.assertEqual(rb["outcome"], "ROLLBACK_REQUIRED")
        self.assertFalse(rb["auto_mutate_policy"])

        promo = e10_ops.evaluate_learning_promotion_and_rollback(
            feedback_provenance_sha256=prov,
            kpi_bps=9400,
            min_kpi_bps=8500,
            reviewer_principal_id="rev-1",
            author_principal_id="auth-1",
            rollback_target_version="v1.0.0",
        )
        self.assertEqual(promo["outcome"], "PROMOTION_CANDIDATE_HOLD")
        self.assertFalse(promo["auto_mutate_policy"])

        with self.assertRaises(T03StoreConflictError) as cm_sod:
            e10_ops.evaluate_learning_promotion_and_rollback(
                feedback_provenance_sha256=prov,
                kpi_bps=9400,
                min_kpi_bps=8500,
                reviewer_principal_id="same-1",
                author_principal_id="same-1",
                rollback_target_version="v1.0.0",
            )
        self.assertEqual(str(cm_sod.exception), "E10_17_SOD_REVIEWER_CONFLICT")


if __name__ == "__main__":
    unittest.main()
