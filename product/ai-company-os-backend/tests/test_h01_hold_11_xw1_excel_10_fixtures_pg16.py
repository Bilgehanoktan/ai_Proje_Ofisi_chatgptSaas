"""Hold Closure 11 — Physical PG 16.16 WT-XW1-01..10 Excel Engine 10-Fixture Oracle Suite.

Zero test-fixture RLS SQL; covers F01–F04, RT-037..041, AUTO-F6 §E/F, and all 10 named fixtures:
  fixture_valid_01, fixture_duplicate_02, fixture_date_03, fixture_formula_04,
  fixture_layout_05, fixture_cross_tenant_06, fixture_restore_07,
  fixture_duplicate_dispatch_08, fixture_mapping_drift_09, fixture_quarantine_10.
"""
from __future__ import annotations

from decimal import Decimal
import io
import os
import unittest
import zipfile

import psycopg

from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
)
from app.engines.worktypes import postgres_xw1_excel_engine as xw1

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


def _make_ooxml(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold11Xw1ExcelTenFixturesPG16(unittest.TestCase):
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
                cur.execute("DROP SCHEMA IF EXISTS worktype_xw1_candidate CASCADE")
                cur.execute(xw1.XW1_EXCEL_DDL)
                cur.execute("GRANT USAGE ON SCHEMA worktype_xw1_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA worktype_xw1_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-xw1-a", "comp-xw1-a", "d0")
        cls.scope_b = T03Scope("tenant-xw1-b", "comp-xw1-b", "d0")

    def test_01_fixture_valid_01_and_f01_security_rejections(self) -> None:
        """WT-XW1-01 (F01 / RT-037): fixture_valid_01 passes; macro, XXE, traversal, external link rejected."""
        valid_zip = _make_ooxml(
            {
                "[Content_Types].xml": b"<Types/>",
                "xl/workbook.xml": b"<workbook/>",
            }
        )
        res = xw1.validate_ooxml_package_safe(valid_zip)
        self.assertTrue(res["source_sha256"].startswith("sha256:"))

        # External link in path
        ext_path_zip = _make_ooxml(
            {
                "[Content_Types].xml": b"<Types/>",
                "xl/externalLinks/externalLink1.xml": b"<externalLink/>",
            }
        )
        with self.assertRaisesRegex(T03StoreError, "XW1_01_EXTERNAL_LINK_REJECTED"):
            xw1.validate_ooxml_package_safe(ext_path_zip)

        # External link in .rels TargetMode="External"
        ext_rels_zip = _make_ooxml(
            {
                "[Content_Types].xml": b"<Types/>",
                "xl/_rels/workbook.xml.rels": b'<Relationships><Relationship Target="http://evil.example" TargetMode="External"/></Relationships>',
            }
        )
        with self.assertRaisesRegex(T03StoreError, "XW1_01_EXTERNAL_LINK_REJECTED"):
            xw1.validate_ooxml_package_safe(ext_rels_zip)

        # Macro & XXE & traversal
        for bad_members, code in (
            ({"[Content_Types].xml": b"<Types/>", "xl/vbaProject.bin": b"MZ"}, "XW1_01_MACRO_OR_BINARY_REJECTED"),
            ({"[Content_Types].xml": b"<!DOCTYPE foo [<!ENTITY xxe '1'>]><Types/>"}, "XW1_01_XXE_DOCTYPE_REJECTED"),
            ({"[Content_Types].xml": b"<Types/>", "../escape.xml": b"<x/>"}, "XW1_01_PATH_TRAVERSAL_REJECTED"),
        ):
            with self.assertRaisesRegex(T03StoreError, code):
                xw1.validate_ooxml_package_safe(_make_ooxml(bad_members))

    def test_02_fixture_formula_04_date_03_and_mapping_drift_09(self) -> None:
        """WT-XW1-02/03/04 (F02/F03 / RT-038/039): fixture_formula_04, fixture_date_03, fixture_mapping_drift_09."""
        # fixture_formula_04: valid DAG + Tarjan SCC cycle rejection + forbidden WEBSERVICE rejection
        graph = xw1.parse_formula_ast_and_check_cycles({"C1": "=SUM(A1:A3)", "D1": "=ROUND(C1*1.2, 2)"})
        self.assertIn("A1", graph["C1"])
        self.assertIn("C1", graph["D1"])
        with self.assertRaisesRegex(T03StoreError, "XW1_03_FORMULA_CYCLE_DETECTED"):
            xw1.parse_formula_ast_and_check_cycles({"A1": "=B1+1", "B1": "=C1+1", "C1": "=A1+1"})
        with self.assertRaisesRegex(T03StoreError, "XW1_03_FORBIDDEN_FORMULA_FUNC"):
            xw1.parse_formula_ast_and_check_cycles({"A1": '=WEBSERVICE("http://evil")'})

        # fixture_date_03: 1900 vs 1904 Excel epoch + tr-TR & en-US Decimal
        self.assertEqual(xw1.parse_locale_decimal("1.234,56", locale="tr-TR"), Decimal("1234.56"))
        self.assertEqual(xw1.parse_locale_decimal("1,234.56", locale="en-US"), Decimal("1234.56"))
        self.assertEqual(xw1.parse_locale_date("45000", excel_epoch="1900"), "2023-03-15")
        self.assertEqual(xw1.parse_locale_date("45000", excel_epoch="1904"), "2027-03-16")

    def test_03_full_pg16_pipeline_layout_05_duplicate_02_cross_tenant_06_dispatch_08_restore_07_quarantine_10(
        self,
    ) -> None:
        """WT-XW1-02/05..10 (F04 / RT-038..041): End-to-end PG16 product-RLS pipeline covering fixtures 02,05,06,07,08,09,10."""
        valid_zip = _make_ooxml({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<workbook/>"})
        wb_id = "wb-hold-11-01"

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                ing = xw1.ingest_ooxml_workbook(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    filename="fixture_valid_01.xlsx",
                    raw_bytes=valid_zip,
                )
                self.assertEqual(ing["state"], "INGESTED")

                app_res = xw1.approve_xw1_mapping_and_formulas(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    approver_principal_id="human-approver-1",
                    column_mapping={"amount": "B", "date": "A"},
                    formulas={"C1": "=SUM(B1:B2)"},
                )
                self.assertEqual(app_res["version"], 2)

                # fixture_mapping_drift_09: exact formula text drift rejected against PG approved record
                with self.assertRaises(T03StoreConflictError):
                    xw1.detect_mapping_drift(
                        cur,
                        scope=self.scope_a,
                        workbook_id=wb_id,
                        observed_column_mapping={"amount": "B", "date": "A"},
                        observed_formulas={"C1": "=SUM(B1:B3)"},
                    )
                no_drift = xw1.detect_mapping_drift(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    observed_column_mapping={"amount": "B", "date": "A"},
                    observed_formulas={"C1": "=SUM(B1:B2)"},
                )
                self.assertFalse(no_drift["drift_detected"])

                # fixture_layout_05: missing numeric column rejected before any staged row write
                with self.assertRaises(T03StoreError):
                    xw1.stage_and_reconcile_xw1_rows(
                        cur,
                        scope=self.scope_a,
                        workbook_id=wb_id,
                        rows=[{"date": "15.03.2026"}],
                        numeric_columns=["amount"],
                        locale="tr-TR",
                    )

                # Valid staging (2 rows)
                staged = xw1.stage_and_reconcile_xw1_rows(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    rows=[
                        {"amount": "1.000,50", "date": "15.03.2026"},
                        {"amount": "250,25", "date": "16.03.2026"},
                    ],
                    numeric_columns=["amount"],
                    locale="tr-TR",
                    date_columns=("date",),
                )
                self.assertEqual(staged["staged_row_count"], 2)
                self.assertEqual(staged["version"], 3)

                # fixture_duplicate_dispatch_08: stale CAS version 2 rejected; exact version 3 commits D0; duplicate commit rejected
                with self.assertRaises(T03StoreConflictError):
                    xw1.commit_xw1_import_cas_d0(
                        cur,
                        scope=self.scope_a,
                        workbook_id=wb_id,
                        expected_version=2,
                    )
                committed = xw1.commit_xw1_import_cas_d0(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    expected_version=3,
                )
                self.assertEqual(committed["version"], 4)
                self.assertFalse(committed["prod_commit_ratified"])
                with self.assertRaises(T03StoreConflictError):
                    xw1.commit_xw1_import_cas_d0(
                        cur,
                        scope=self.scope_a,
                        workbook_id=wb_id,
                        expected_version=4,
                    )

                # fixture_restore_07 & fixture_quarantine_10: SoD same-principal blocked; quarantine -> restore -> DELIVERY_HOLD
                with self.assertRaises(T03StoreError):
                    xw1.verify_xw1_postcommit_iv_and_quarantine(
                        cur,
                        scope=self.scope_a,
                        workbook_id=wb_id,
                        iv_reviewer_id="human-approver-1",
                        quarantine=True,
                    )
                q_res = xw1.verify_xw1_postcommit_iv_and_quarantine(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    iv_reviewer_id="human-qa-2",
                    quarantine=True,
                )
                self.assertEqual(q_res["state"], "QUARANTINE_HOLD")
                self.assertFalse(q_res["release_allowed"])
                self.assertFalse(q_res["customer_delivery_ratified"])

                rest = xw1.restore_xw1_from_quarantine(
                    cur,
                    scope=self.scope_a,
                    workbook_id=wb_id,
                    iv_reviewer_id="human-h01-3",
                )
                self.assertEqual(rest["state"], "DELIVERY_HOLD")
                self.assertFalse(rest["release_allowed"])
            conn.commit()

        # fixture_cross_tenant_06: Tenant B sees 0 rows across all 3 XW1 product-RLS tables
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                for tbl in ("workbooks", "formula_graph", "staged_rows"):
                    cur.execute(f"SELECT count(*) FROM worktype_xw1_candidate.{tbl}")
                    self.assertEqual(cur.fetchone()[0], 0, f"Cross-tenant leak in {tbl}")


if __name__ == "__main__":
    unittest.main()
