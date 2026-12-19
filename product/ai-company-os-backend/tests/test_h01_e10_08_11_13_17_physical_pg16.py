"""Physical PostgreSQL 16 oracle suite for E10-08, E10-11, E10-13, and E10-17.

Runs against physical PostgreSQL with non-superuser aios_rls_app and product-embedded ENABLE+FORCE RLS.
"""
from __future__ import annotations

import hashlib
import os
import unittest

import psycopg

from app.core.platform import postgres_e10_platform_ops_store as e10
from app.core.transaction.postgres_product_rls import verify_product_rls_catalog
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestH01E10_08_11_13_17PhysicalPG16(unittest.TestCase):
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
                cur.execute("DROP SCHEMA IF EXISTS platform_ops_candidate CASCADE")
                cur.execute(e10.E10_PLATFORM_OPS_DDL)
                cur.execute("GRANT USAGE ON SCHEMA platform_ops_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA platform_ops_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-ops4-a", "comp-ops4-a", "d0")
        cls.scope_b = T03Scope("tenant-ops4-b", "comp-ops4-b", "d0")

    def test_01_rls_catalog_verified_for_all_15_platform_ops_tables(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                res = verify_product_rls_catalog(cur, schemas=("platform_ops_candidate",))
                self.assertEqual(res["table_count"], 15)
                self.assertTrue(res["ok"])

    def test_02_e10_08_subscription_lifecycle_and_server_principal_oracle(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                e10.upsert_subscription(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-life-1",
                    tier="ENTERPRISE",
                    max_projects=5,
                    max_monthly_micro_usd=500000,
                )
                # Empty principal rejected
                with self.assertRaises(T03StoreError):
                    e10.transition_subscription_lifecycle(
                        cur,
                        scope=self.scope_a,
                        event_id="ev-bad-1",
                        subscription_id="sub-life-1",
                        target_status="SUSPENDED",
                        actor_principal_id="   ",
                        reason="missing principal",
                    )
                # Same-state transition rejected
                with self.assertRaises(T03StoreConflictError):
                    e10.transition_subscription_lifecycle(
                        cur,
                        scope=self.scope_a,
                        event_id="ev-bad-2",
                        subscription_id="sub-life-1",
                        target_status="ACTIVE",
                        actor_principal_id="human-ceo-a",
                        reason="noop",
                    )
                # Valid ACTIVE -> SUSPENDED -> ACTIVE
                ev1 = e10.transition_subscription_lifecycle(
                    cur,
                    scope=self.scope_a,
                    event_id="ev-1",
                    subscription_id="sub-life-1",
                    target_status="SUSPENDED",
                    actor_principal_id="human-ceo-a",
                    reason="scheduled maintenance",
                )
                self.assertEqual(ev1["from_status"], "ACTIVE")
                self.assertEqual(ev1["to_status"], "SUSPENDED")
                self.assertGreater(ev1["recorded_at_epoch"], 0)

                revised = e10.upsert_subscription(
                    cur, scope=self.scope_a, subscription_id="sub-life-1",
                    tier="ENTERPRISE", max_projects=6, max_monthly_micro_usd=600000,
                )
                self.assertEqual(revised["status"], "SUSPENDED")

                ev2 = e10.transition_subscription_lifecycle(
                    cur,
                    scope=self.scope_a,
                    event_id="ev-2",
                    subscription_id="sub-life-1",
                    target_status="ACTIVE",
                    actor_principal_id="human-ceo-a",
                    reason="maintenance complete",
                )
                self.assertEqual(ev2["from_status"], "SUSPENDED")
                self.assertEqual(ev2["to_status"], "ACTIVE")
            conn.commit()

        # Cross-tenant RLS isolation: scope_b sees 0 lifecycle events
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT COUNT(*) FROM platform_ops_candidate.subscription_lifecycle_events")
                self.assertEqual(cur.fetchone()[0], 0)

    def test_03_e10_11_canonical_worktype_publish_entitlement_and_engine_binding(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                e10.upsert_subscription(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-wt-1",
                    tier="PILOT",
                    max_projects=3,
                    max_monthly_micro_usd=200000,
                )
                e10.register_worktype_module(
                    cur,
                    scope=self.scope_a,
                    worktype_id="EXCEL_XW1",
                    version="1.0.0",
                    module_ref="app.engines.worktypes.postgres_xw1_excel_engine",
                    status="ACTIVE_D0",
                )
                e10.register_worktype_module(
                    cur,
                    scope=self.scope_a,
                    worktype_id="OBLIGATION",
                    version="1.0.0",
                    module_ref="app.engines.worktypes.postgres_obl_obligation_engine",
                    status="QUARANTINED",
                )
                e10.register_worktype_module(
                    cur,
                    scope=self.scope_a,
                    worktype_id="UNTRUSTED_WT",
                    version="1.0.0",
                    module_ref="os",
                    status="ACTIVE_D0",
                )
                # Quarantined worktype rejected
                with self.assertRaises(T03StoreConflictError):
                    e10.publish_worktype_entitlement(
                        cur,
                        scope=self.scope_a,
                        entitlement_id="ent-q",
                        subscription_id="sub-wt-1",
                        worktype_id="OBLIGATION",
                        version="1.0.0",
                        granted_by_principal_id="human-ceo-a",
                    )
                # Untrusted module_ref rejected
                with self.assertRaises(T03StoreError):
                    e10.publish_worktype_entitlement(
                        cur,
                        scope=self.scope_a,
                        entitlement_id="ent-u",
                        subscription_id="sub-wt-1",
                        worktype_id="UNTRUSTED_WT",
                        version="1.0.0",
                        granted_by_principal_id="human-ceo-a",
                    )
                # Canonical ACTIVE_D0 engine publishes and verifies
                pub = e10.publish_worktype_entitlement(
                    cur,
                    scope=self.scope_a,
                    entitlement_id="ent-xw1-1",
                    subscription_id="sub-wt-1",
                    worktype_id="EXCEL_XW1",
                    version="1.0.0",
                    granted_by_principal_id="human-ceo-a",
                )
                self.assertEqual(pub["status"], "PUBLISHED_D0")
                ver = e10.verify_worktype_entitlement(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-wt-1",
                    worktype_id="EXCEL_XW1",
                    version="1.0.0",
                )
                self.assertTrue(ver["entitled"])
                self.assertEqual(ver["module_ref"], "app.engines.worktypes.postgres_xw1_excel_engine")
            conn.commit()

        # Cross-tenant RLS isolation
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                ver_b = e10.verify_worktype_entitlement(
                    cur,
                    scope=self.scope_b,
                    subscription_id="sub-wt-1",
                    worktype_id="EXCEL_XW1",
                    version="1.0.0",
                )
                self.assertFalse(ver_b["entitled"])

    def test_04_e10_13_real_telemetry_authorized_read_and_alert_evaluation(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                for idx, val in enumerate((12, 18, 25, 40, 220), start=1):
                    rec = e10.record_observability_metric_server_clock(
                        cur,
                        scope=self.scope_a,
                        event_id=f"obs-ev-{idx}",
                        component="workitem_router",
                        metric_name="latency_ms",
                        metric_value=val,
                    )
                    self.assertGreater(rec["recorded_at_epoch"], 0)
                # Empty reader principal rejected
                with self.assertRaises(T03StoreError):
                    e10.query_observability_and_evaluate_alerts(
                        cur,
                        scope=self.scope_a,
                        reader_principal_id="",
                        component="workitem_router",
                        metric_name="latency_ms",
                        alert_threshold=100,
                    )
                # Alert triggered when p95 > threshold
                alert = e10.query_observability_and_evaluate_alerts(
                    cur,
                    scope=self.scope_a,
                    reader_principal_id="human-ops-a",
                    component="workitem_router",
                    metric_name="latency_ms",
                    alert_threshold=100,
                )
                self.assertEqual(alert["count"], 5)
                self.assertEqual(alert["p95_value"], 220)
                self.assertEqual(alert["alert_state"], "ALERT_TRIGGERED")
                self.assertFalse(alert["external_alert_egress_allowed"])

                # OK when p95 <= threshold
                ok = e10.query_observability_and_evaluate_alerts(
                    cur,
                    scope=self.scope_a,
                    reader_principal_id="human-ops-a",
                    component="workitem_router",
                    metric_name="latency_ms",
                    alert_threshold=250,
                )
                self.assertEqual(ok["alert_state"], "OK")
            conn.commit()

        # Cross-tenant RLS isolation: scope_b sees NO_DATA
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                empty = e10.query_observability_and_evaluate_alerts(
                    cur,
                    scope=self.scope_b,
                    reader_principal_id="human-ops-b",
                    component="workitem_router",
                    metric_name="latency_ms",
                    alert_threshold=100,
                )
                self.assertEqual(empty["count"], 0)
                self.assertEqual(empty["alert_state"], "NO_DATA")

    def test_05_e10_17_feedback_provenance_sod_promotion_and_rollback(self) -> None:
        prov = "sha256:" + hashlib.sha256(b"feedback-evidence-v1").hexdigest()
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                e10.record_learning_feedback(
                    cur,
                    scope=self.scope_a,
                    feedback_id="fb-1",
                    workitem_id="wi-1",
                    kpi_name="qa_pass_rate_bps",
                    score_bps=9400,
                    recommendation="tighten prompt rubric v2",
                )
                # Invalid provenance rejected
                with self.assertRaises(T03StoreError):
                    e10.propose_learning_promotion(
                        cur,
                        scope=self.scope_a,
                        proposal_id="prop-bad",
                        feedback_id="fb-1",
                        target_policy_key="rubric.research.v1",
                        previous_revision_id="rev-1",
                        candidate_revision_id="rev-2",
                        provenance_digest="not-a-sha256",
                        proposer_principal_id="human-qa-a",
                    )
                prop = e10.propose_learning_promotion(
                    cur,
                    scope=self.scope_a,
                    proposal_id="prop-1",
                    feedback_id="fb-1",
                    target_policy_key="rubric.research.v1",
                    previous_revision_id="rev-1",
                    candidate_revision_id="rev-2",
                    provenance_digest=prov,
                    proposer_principal_id="human-qa-a",
                )
                self.assertEqual(prop["status"], "PROPOSED")
                self.assertFalse(prop["auto_mutate_policy"])

                # SoD: proposer cannot self-approve
                with self.assertRaises(T03StoreConflictError):
                    e10.decide_learning_promotion(
                        cur,
                        scope=self.scope_a,
                        proposal_id="prop-1",
                        decision="PROMOTED_D0",
                        reviewer_principal_id="human-qa-a",
                    )
                # Independent reviewer promotes to rev-2
                promoted = e10.decide_learning_promotion(
                    cur,
                    scope=self.scope_a,
                    proposal_id="prop-1",
                    decision="PROMOTED_D0",
                    reviewer_principal_id="human-iv-a",
                )
                self.assertEqual(promoted["status"], "PROMOTED_D0")
                self.assertEqual(promoted["active_revision_id"], "rev-2")
                self.assertFalse(promoted["auto_mutate_policy"])

                # Controlled rollback restores rev-1
                rolled = e10.decide_learning_promotion(
                    cur,
                    scope=self.scope_a,
                    proposal_id="prop-1",
                    decision="ROLLED_BACK",
                    reviewer_principal_id="human-ceo-a",
                )
                self.assertEqual(rolled["status"], "ROLLED_BACK")
                self.assertEqual(rolled["active_revision_id"], "rev-1")
            conn.commit()

        # Cross-tenant RLS isolation
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT COUNT(*) FROM platform_ops_candidate.learning_policy_proposals")
                self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
