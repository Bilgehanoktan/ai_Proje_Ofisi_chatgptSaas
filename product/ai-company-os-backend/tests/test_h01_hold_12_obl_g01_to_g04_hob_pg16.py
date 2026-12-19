"""Hold Closure 12 — Physical PG 16.16 WT-OBL-01..06 Obligation Engine Oracle Suite (G01–G04 & HOB Fixtures).

Zero test-fixture RLS SQL; covers HOB 2 schemas + 2 positive + 7 negative fixtures,
G01 ERR_R27_APPLICABILITY_UNKNOWN, G02 ERR_TIMEZONE_GAP / ERR_TIMEZONE_FOLD_AMBIGUOUS / DST recurrence,
G03 NO_SPEND/NO_BID + DB clock escalation, G04 Legal SoD + release HOLD, and cross-tenant 0-row RLS.
"""
from __future__ import annotations

import os
import unittest

import psycopg

from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreError,
)
from app.engines.worktypes import postgres_obl_obligation_engine as obl

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold12ObligationG01ToG04HobPG16(unittest.TestCase):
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
                cur.execute("DROP SCHEMA IF EXISTS worktype_obl_candidate CASCADE")
                cur.execute(obl.OBL_ENGINE_DDL)
                cur.execute("GRANT USAGE ON SCHEMA worktype_obl_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA worktype_obl_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-obl-a", "comp-obl-a", "d0")
        cls.scope_b = T03Scope("tenant-obl-b", "comp-obl-b", "d0")

    def test_01_hob_2_schemas_2_positive_7_negative_and_g01_g02_oracles(self) -> None:
        """WT-OBL-01/02/03 (HOB + G01 + G02): 2 schemas, 2 positive, 7 negative fixtures, gap/fold/DST."""
        # 2 Positive HOB Input Fixtures
        pos_1 = {
            "obligation_id": "obl-tr-01",
            "legal_basis_ref": "VUK-MUKERRER-257",
            "jurisdiction": "TR",
            "entity_regime": "CORPORATE",
            "tz_name": "Europe/Istanbul",
            "due_local_iso": "2026-06-15T17:00:00",
            "recurrence_days": 30,
        }
        pos_2 = {
            "obligation_id": "obl-eu-02",
            "legal_basis_ref": "GDPR-ART-33",
            "jurisdiction": "EU",
            "entity_regime": "REGULATED",
            "tz_name": "Europe/Berlin",
            "due_local_iso": "2026-07-01T12:00:00",
            "recurrence_days": 90,
        }
        r1 = obl.validate_hob_input_schema(pos_1)
        r2 = obl.validate_hob_input_schema(pos_2)
        self.assertTrue(r1["valid"] and r2["valid"])
        self.assertFalse(r1["applicability"]["legal_advice_ratified"])

        # 7 Negative HOB / G01 / G02 / G03 / G04 Fixtures
        # Neg 1: G01 unknown jurisdiction -> ERR_R27_APPLICABILITY_UNKNOWN
        with self.assertRaisesRegex(T03StoreError, "ERR_R27_APPLICABILITY_UNKNOWN"):
            obl.validate_hob_input_schema({**pos_1, "jurisdiction": "MARS-99"})
        # Neg 2: G01 unknown entity regime -> ERR_R27_APPLICABILITY_UNKNOWN
        with self.assertRaisesRegex(T03StoreError, "ERR_R27_APPLICABILITY_UNKNOWN"):
            obl.validate_hob_input_schema({**pos_1, "entity_regime": "UNCLASSIFIED"})
        # Neg 3: HOB forbidden external-effect field (spend_amount)
        with self.assertRaisesRegex(T03StoreError, "HOB_INPUT_FORBIDDEN_EFFECT_FIELD"):
            obl.validate_hob_input_schema({**pos_1, "spend_amount": 500})
        # Neg 4: G02 DST spring-forward non-existent local time -> ERR_TIMEZONE_GAP
        with self.assertRaisesRegex(T03StoreError, "ERR_TIMEZONE_GAP"):
            obl.validate_hob_input_schema(
                {**pos_2, "tz_name": "America/New_York", "due_local_iso": "2026-03-08T02:30:00"}
            )
        # Neg 5: G02 DST fall-back ambiguous local time -> ERR_TIMEZONE_FOLD_AMBIGUOUS
        with self.assertRaisesRegex(T03StoreError, "ERR_TIMEZONE_FOLD_AMBIGUOUS"):
            obl.validate_hob_input_schema(
                {**pos_2, "tz_name": "America/New_York", "due_local_iso": "2026-11-01T01:30:00"}
            )
        # Neg 6: HOB output schema rejects non-draft / spend-enabled output (G03)
        with self.assertRaisesRegex(T03StoreError, "HOB_OUTPUT_NO_SPEND_NO_BID_VIOLATION"):
            obl.validate_hob_output_schema(
                {"obligation_id": "obl-tr-01", "draft_mode": "AUTO_PAY_BID", "external_effect_allowed": False, "release_allowed": False}
            )
        # Neg 7: HOB output schema rejects unratified release_allowed=True (G04)
        with self.assertRaisesRegex(T03StoreError, "HOB_OUTPUT_UNRATIFIED_RELEASE_FORBIDDEN"):
            obl.validate_hob_output_schema(
                {"obligation_id": "obl-tr-01", "draft_mode": "NO_SPEND_NO_BID_DRAFT_ONLY", "external_effect_allowed": False, "release_allowed": True}
            )

    def test_02_pg16_obligation_lifecycle_db_clock_draft_sod_and_cross_tenant_rls(self) -> None:
        """WT-OBL-04/05/06 (G03/G04 + AUTO-F5): PG16 record, DB-clock draft, Legal SoD, recurrence, RLS 0-row."""
        obl_id = "obl-hold-12-01"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                rec = obl.register_obligation_record(
                    cur,
                    scope=self.scope_a,
                    obligation_id=obl_id,
                    legal_basis_ref="VUK-MUKERRER-257",
                    jurisdiction="TR",
                    tz_name="Europe/Istanbul",
                    due_local_iso="2027-03-15T17:00:00",
                    recurrence_days=30,
                    created_by_principal_id="human-creator-1",
                )
                self.assertFalse(rec["external_effect_allowed"])

                draft = obl.generate_obligation_notification_draft(
                    cur, scope=self.scope_a, obligation_id=obl_id
                )
                draft_mode = draft.get("policy") or draft.get("draft_mode")
                self.assertEqual(draft_mode, "NO_SPEND_NO_BID_DRAFT_ONLY")
                self.assertFalse(draft["external_effect_allowed"])
                out_check = obl.validate_hob_output_schema(
                    {
                        "obligation_id": obl_id,
                        "draft_mode": draft_mode,
                        "external_effect_allowed": draft["external_effect_allowed"],
                        "release_allowed": draft["release_allowed"],
                    }
                )
                self.assertTrue(out_check["valid"])

                # G04 SoD: same legal and verifier reviewer blocked
                with self.assertRaises(T03StoreError):
                    obl.record_obligation_legal_iv_review(
                        cur,
                        scope=self.scope_a,
                        obligation_id=obl_id,
                        legal_reviewer_id="human-legal-1",
                        iv_reviewer_id="human-legal-1",
                    )
                rev = obl.record_obligation_legal_iv_review(
                    cur,
                    scope=self.scope_a,
                    obligation_id=obl_id,
                    legal_reviewer_id="human-legal-1",
                    iv_reviewer_id="human-qa-2",
                )
                self.assertEqual(rev["state"], "LEGAL_IV_HOLD")
                self.assertFalse(rev["release_allowed"])
                self.assertFalse(rev["external_effect_allowed"])

                # WT-OBL-06 DST-aware recurrence
                nxt = obl.compute_dst_aware_recurrence("2026-03-01T10:00:00", "America/New_York", 14)
                self.assertEqual(nxt["next"]["due_local_iso"], "2026-03-15T10:00:00")
                self.assertTrue(nxt["dst_changed"])
            conn.commit()

        # Cross-tenant product-RLS check: Tenant B sees 0 obligation rows
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM worktype_obl_candidate.obligations")
                self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
