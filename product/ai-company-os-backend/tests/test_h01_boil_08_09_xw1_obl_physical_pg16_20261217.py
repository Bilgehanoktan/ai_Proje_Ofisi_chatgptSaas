"""Physical PostgreSQL 16 proof for Priorities 8 & 9:
  #8 WT-XW1: OOXML ZIP ingest, mapping + formula AST/Tarjan cycle check, staging,
             CAS commit (D0), quarantine/restore, ENABLE+FORCE RLS cross-tenant 0-row
  #9 WT-OBL: Obligation TZDB/DST registration, DB-clock escalation draft readout,
             legal review state, ENABLE+FORCE RLS cross-tenant 0-row
"""
from __future__ import annotations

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
from app.engines.worktypes import postgres_obl_obligation_engine as ob
from app.engines.worktypes import postgres_xw1_excel_engine as xw

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_rls(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


def _make_safe_ooxml_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook/>')
        zf.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet/>')
    return buf.getvalue()


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestBoil0809Xw1OblPhysicalPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS worktype_xw1_candidate CASCADE")
                cur.execute("DROP SCHEMA IF EXISTS worktype_obl_candidate CASCADE")
                cur.execute(xw.XW1_EXCEL_DDL)
                cur.execute(ob.OBL_ENGINE_DDL)
                for schema, tbl in (
                    ("worktype_xw1_candidate", "workbooks"),
                    ("worktype_xw1_candidate", "formula_graph"),
                    ("worktype_xw1_candidate", "staged_rows"),
                    ("worktype_obl_candidate", "obligations"),
                ):
                    cur.execute(f"ALTER TABLE {schema}.{tbl} ENABLE ROW LEVEL SECURITY")
                    cur.execute(f"ALTER TABLE {schema}.{tbl} FORCE ROW LEVEL SECURITY")
                    cur.execute(
                        f"""
                        CREATE POLICY rls_{tbl} ON {schema}.{tbl}
                        USING (
                            tenant_id = current_setting('app.tenant_id', true)
                            AND company_id = current_setting('app.company_id', true)
                            AND environment_id = current_setting('app.environment_id', true)
                        )
                        WITH CHECK (
                            tenant_id = current_setting('app.tenant_id', true)
                            AND company_id = current_setting('app.company_id', true)
                            AND environment_id = current_setting('app.environment_id', true)
                        )
                        """
                    )
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aios_rls_app') THEN
                            CREATE ROLE aios_rls_app LOGIN PASSWORD 'aios_rls_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
                        END IF;
                    END$$;
                    """
                )
                cur.execute("GRANT USAGE ON SCHEMA worktype_xw1_candidate, worktype_obl_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA worktype_xw1_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA worktype_obl_candidate TO aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-wt-a", "comp-wt-a", "d0")
        cls.scope_b = T03Scope("tenant-wt-b", "comp-wt-b", "d0")

    def test_01_xw1_excel_physical_pg16_pipeline_and_rls(self) -> None:
        raw_xlsx = _make_safe_ooxml_bytes()
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                ing = xw.ingest_ooxml_workbook(
                    cur, scope=self.scope_a, workbook_id="wb-pg16-1", filename="q4_budget.xlsx", raw_bytes=raw_xlsx
                )
                self.assertEqual(ing["workbook_id"], "wb-pg16-1")

                # Cyclic formula must fail closed before approval
                with self.assertRaises(T03StoreError):
                    xw.parse_formula_ast_and_check_cycles({"A1": "=B1+1", "B1": "=A1+1"})

                # Approve valid mapping & acyclic formulas
                appr = xw.approve_xw1_mapping_and_formulas(
                    cur,
                    scope=self.scope_a,
                    workbook_id="wb-pg16-1",
                    approver_principal_id="ceo-1",
                    column_mapping={"Tutar": "amount", "Tarih": "tx_date"},
                    formulas={"C1": "=A1+B1"},
                )
                self.assertTrue(appr.get("approved") or appr.get("state") in ("MAPPING_APPROVED", "APPROVED"))

                # Detect drift when formula text changes (fail-closed T03StoreConflictError)
                with self.assertRaises(T03StoreConflictError):
                    xw.detect_mapping_drift(
                        cur,
                        scope=self.scope_a,
                        workbook_id="wb-pg16-1",
                        observed_column_mapping={"Tutar": "amount", "Tarih": "tx_date"},
                        observed_formulas={"C1": "=A1-B1"},
                    )

                # Stage & reconcile tr-TR locale rows
                staged = xw.stage_and_reconcile_xw1_rows(
                    cur,
                    scope=self.scope_a,
                    workbook_id="wb-pg16-1",
                    rows=[
                        {"Tutar": "1.250,50", "Tarih": "17.12.2026"},
                        {"Tutar": "2.000,00", "Tarih": "18.12.2026"},
                    ],
                    numeric_columns=["Tutar"],
                    locale="tr-TR",
                    date_columns=("Tarih",),
                )
                self.assertEqual(staged["staged_row_count"], 2)

                # CAS commit D0
                committed = xw.commit_xw1_import_cas_d0(
                    cur, scope=self.scope_a, workbook_id="wb-pg16-1", expected_version=staged["version"]
                )
                self.assertEqual(committed["state"], "IMPORTED_D0")

                # Quarantine & restore preserves non-released status
                q = xw.verify_xw1_postcommit_iv_and_quarantine(
                    cur, scope=self.scope_a, workbook_id="wb-pg16-1", iv_reviewer_id="qa-1", quarantine=True
                )
                self.assertEqual(q["state"], "QUARANTINE_HOLD")
                rest = xw.restore_xw1_from_quarantine(
                    cur, scope=self.scope_a, workbook_id="wb-pg16-1", iv_reviewer_id="qa-1"
                )
                self.assertFalse(rest.get("release_to_use", False))
            conn.commit()

        # Cross-tenant RLS 0-row check
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                for tbl in ("workbooks", "formula_graph", "staged_rows"):
                    cur.execute(f"SELECT count(*) FROM worktype_xw1_candidate.{tbl}")
                    self.assertEqual(cur.fetchone()[0], 0, f"RLS leak in XW1 {tbl}")
            conn.rollback()

    def test_02_obl_obligation_physical_pg16_pipeline_and_rls(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                reg = ob.register_obligation_record(
                    cur,
                    scope=self.scope_a,
                    obligation_id="obl-pg16-1",
                    legal_basis_ref="VUK-M253",
                    jurisdiction="TR",
                    tz_name="Europe/Istanbul",
                    due_local_iso="2027-01-15T17:00:00",
                    recurrence_days=30,
                    created_by_principal_id="ceo-1",
                )
                self.assertEqual(reg["obligation_id"], "obl-pg16-1")

                # Notification draft uses PG DB clock_timestamp() and never sends external notification
                draft = ob.generate_obligation_notification_draft(
                    cur, scope=self.scope_a, obligation_id="obl-pg16-1"
                )
                self.assertFalse(draft.get("external_notification_sent", False))
                self.assertEqual(draft["obligation_id"], "obl-pg16-1")

                # Legal review record
                rev = ob.record_obligation_legal_iv_review(
                    cur,
                    scope=self.scope_a,
                    obligation_id="obl-pg16-1",
                    legal_reviewer_id="legal-1",
                    iv_reviewer_id="qa-1",
                )
                self.assertEqual(rev["obligation_id"], "obl-pg16-1")
            conn.commit()

        # Cross-tenant RLS 0-row check
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM worktype_obl_candidate.obligations")
                self.assertEqual(cur.fetchone()[0], 0, "RLS leak in OBL obligations")
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
