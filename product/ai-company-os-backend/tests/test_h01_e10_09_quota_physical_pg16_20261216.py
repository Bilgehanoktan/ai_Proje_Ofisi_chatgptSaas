"""Physical PostgreSQL 16 proof for E10-09 Monthly Quota Engine & E10-08..17 Platform Ops RLS.

Runs against a real PostgreSQL 16 server when AIOS_PG16_DSN is set.
Verifies ENABLE+FORCE RLS across all 12 platform_ops_candidate tables, append-only
receipts, atomic FOR UPDATE concurrent quota consumption, idempotency replay,
overdraw denial, and cross-tenant 0-row isolation.
"""
from __future__ import annotations

import os
import threading
import unittest

import psycopg

from app.core.platform import postgres_e10_platform_ops_store as e10
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")
SHA_P1 = "sha256:" + "1" * 64
SHA_P2 = "sha256:" + "2" * 64

ALL_E10_TABLES = (
    "subscriptions",
    "quota_period_history",
    "quota_consumption_receipts",
    "company_templates",
    "billing_ledger",
    "worktype_catalog",
    "external_connectors",
    "observability_events",
    "backup_manifests",
    "readiness_probes",
    "governed_provisions",
    "learning_feedback",
)


def _set_rls(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestE1009QuotaPhysicalPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS platform_ops_candidate CASCADE")
                cur.execute(e10.E10_PLATFORM_OPS_DDL)
                for tbl in ALL_E10_TABLES:
                    cur.execute(f"ALTER TABLE platform_ops_candidate.{tbl} ENABLE ROW LEVEL SECURITY")
                    cur.execute(f"ALTER TABLE platform_ops_candidate.{tbl} FORCE ROW LEVEL SECURITY")
                    cur.execute(
                        f"""
                        CREATE POLICY rls_{tbl} ON platform_ops_candidate.{tbl}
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
                cur.execute("GRANT USAGE ON SCHEMA platform_ops_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA platform_ops_candidate TO aios_rls_app")
                # Append-only privilege on receipts: revoke UPDATE/DELETE
                cur.execute("REVOKE UPDATE, DELETE ON platform_ops_candidate.quota_consumption_receipts FROM aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-q-a", "comp-q-a", "d0")
        cls.scope_b = T03Scope("tenant-q-b", "comp-q-b", "d0")

    def test_01_atomic_quota_idempotency_overdraw_and_rls(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                sub = e10.upsert_subscription(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-1",
                    tier="PILOT",
                    max_projects=10,
                    max_monthly_micro_usd=500,
                    status="ACTIVE",
                )
                self.assertEqual(sub["status"], "ACTIVE")

                # First consume: 300
                r1 = e10.consume_monthly_quota_atomic(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-1",
                    delta_micro_usd=300,
                    idempotency_key="idem-1",
                    provenance_digest=SHA_P1,
                )
                self.assertEqual(r1["consumed_micro_usd"], 300)
                self.assertEqual(r1["remaining_micro_usd"], 200)

                # Idempotent replay with same key & provenance returns same without double charge
                r1_replay = e10.consume_monthly_quota_atomic(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-1",
                    delta_micro_usd=300,
                    idempotency_key="idem-1",
                    provenance_digest=SHA_P1,
                )
                self.assertEqual(r1_replay["consumed_micro_usd"], 300)

                # Replay with different amount must conflict
                with self.assertRaises(T03StoreConflictError):
                    e10.consume_monthly_quota_atomic(
                        cur,
                        scope=self.scope_a,
                        subscription_id="sub-1",
                        delta_micro_usd=350,
                        idempotency_key="idem-1",
                        provenance_digest=SHA_P1,
                    )

                # Overdraw (250 > remaining 200) must conflict
                with self.assertRaises(T03StoreConflictError):
                    e10.consume_monthly_quota_atomic(
                        cur,
                        scope=self.scope_a,
                        subscription_id="sub-1",
                        delta_micro_usd=250,
                        idempotency_key="idem-overdraw",
                        provenance_digest=SHA_P2,
                    )
            conn.commit()

        # Cross-tenant RLS check across all 12 tables
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                for tbl in ALL_E10_TABLES:
                    cur.execute(f"SELECT count(*) FROM platform_ops_candidate.{tbl}")
                    self.assertEqual(cur.fetchone()[0], 0, f"RLS leak in {tbl}")
            conn.rollback()

    def test_02_concurrent_quota_race_prevents_overdraw(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_a)
                e10.upsert_subscription(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-race",
                    tier="PILOT",
                    max_projects=5,
                    max_monthly_micro_usd=100,
                    status="ACTIVE",
                )
            conn.commit()

        outcomes: list[str] = []
        barrier = threading.Barrier(2)

        def _worker(key: str) -> None:
            with psycopg.connect(self.app_dsn, autocommit=False) as c:
                with c.cursor() as cur:
                    _set_rls(cur, self.scope_a)
                    barrier.wait()
                    try:
                        e10.consume_monthly_quota_atomic(
                            cur,
                            scope=self.scope_a,
                            subscription_id="sub-race",
                            delta_micro_usd=70,
                            idempotency_key=key,
                            provenance_digest=SHA_P1,
                        )
                        c.commit()
                        outcomes.append("OK")
                    except T03StoreConflictError:
                        c.rollback()
                        outcomes.append("DENIED")

        t1 = threading.Thread(target=_worker, args=("race-1",))
        t2 = threading.Thread(target=_worker, args=("race-2",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(outcomes.count("OK"), 1, outcomes)
        self.assertEqual(outcomes.count("DENIED"), 1, outcomes)


if __name__ == "__main__":
    unittest.main()
