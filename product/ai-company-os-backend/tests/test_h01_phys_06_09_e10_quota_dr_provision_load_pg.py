"""Physical Goal 06–09 — E10-09 Quota/Migration, E10-14 Real pg_dump/pg_restore DR, E10-16 Atomic Provisioning, E10-15 Load/Scale.

Runs against physical PostgreSQL with non-superuser aios_rls_app and product-embedded ENABLE+FORCE RLS.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
import unittest

import psycopg

from app.core.platform import postgres_e10_platform_ops_store as e10
from app.core.transaction import postgres_e01_e02_e10_domain_store as dom
from app.core.transaction import postgres_t02_iam_org_store as t02
from app.core.transaction.postgres_product_rls import verify_product_rls_catalog
from app.core.transaction.postgres_t03_workitem_store import T03Scope

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestPhys06To09E10QuotaDrProvisionLoadPG(unittest.TestCase):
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
                for sch, ddl in (
                    ("t02_iam_org_candidate", t02.T02_IAM_ORG_CANDIDATE_DDL),
                    ("domain_core_candidate", dom.E01_E02_E10_DOMAIN_DDL),
                    ("platform_ops_candidate", e10.E10_PLATFORM_OPS_DDL),
                ):
                    cur.execute(f"DROP SCHEMA IF EXISTS {sch} CASCADE")
                    cur.execute(ddl)
                    cur.execute(f"GRANT USAGE ON SCHEMA {sch} TO aios_rls_app")
                    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {sch} TO aios_rls_app")
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-e10-a", "comp-e10-a", "d0")
        cls.scope_b = T03Scope("tenant-e10-b", "comp-e10-b", "d0")

    def test_01_e10_16_atomic_company_team_project_provisioning_and_rollback(self) -> None:
        """E10-16: Single-transaction company + org hierarchy + project membership + quota; rollback leaves 0 orphans."""
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                e10.upsert_subscription(
                    cur,
                    scope=self.scope_a,
                    subscription_id="sub-e10-a",
                    tier="ENTERPRISE",
                    max_projects=2,
                    max_monthly_micro_usd=100000,
                )
                dom.register_company(
                    cur,
                    scope=self.scope_a,
                    company_name="Acme-AI-D0",
                    owner_principal_id="human-ceo-a",
                )
                t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="dept-eng",
                    department_name="Engineering",
                    team_name="Core",
                )
                t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="team-platform",
                    department_name="Engineering",
                    team_name="Platform",
                    parent_unit_id="dept-eng",
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-prov-1",
                    principal_id="human-ceo-a",
                    unit_id="team-platform",
                    role_name="CEO",
                    can_create_workitem=True,
                    can_read_workitem=True,
                )
                e10.record_governed_team_project_provision(
                    cur,
                    scope=self.scope_a,
                    provision_id="prov-1",
                    project_id="proj-prov-1",
                    unit_id="team-platform",
                    approved_by_principal_id="human-ceo-a",
                    created_at_epoch=int(time.time()),
                )
            conn.commit()

        # Simulated mid-transaction failure touching ALL 3 schemas rolls back atomically (0 orphans across all 3 schemas)
        with psycopg.connect(self.app_dsn) as conn:
            try:
                with conn.cursor() as cur:
                    _set_scope(cur, self.scope_a)
                    # Schema 1: domain_core_candidate
                    dom.upsert_tenant_entitlement(
                        cur,
                        scope=self.scope_a,
                        entitlement_ref="ent-orphan-rb",
                        worktype_id="WT_ORPHAN_RB",
                        worktype_version="v1",
                        status="ACTIVE",
                    )
                    # Schema 2: t02_iam_org_candidate (unit + project membership)
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_a,
                        unit_id="team-orphan-rb",
                        department_name="Engineering",
                        team_name="Orphan",
                        parent_unit_id="dept-eng",
                    )
                    t02.grant_project_membership(
                        cur,
                        scope=self.scope_a,
                        project_id="proj-orphan-rb",
                        principal_id="human-ceo-a",
                        unit_id="team-orphan-rb",
                        role_name="CEO",
                        can_create_workitem=True,
                        can_read_workitem=True,
                    )
                    # Schema 3: platform_ops_candidate
                    e10.record_governed_team_project_provision(
                        cur,
                        scope=self.scope_a,
                        provision_id="prov-orphan-rb",
                        project_id="proj-orphan-rb",
                        unit_id="team-orphan-rb",
                        approved_by_principal_id="human-ceo-a",
                        created_at_epoch=int(time.time()),
                    )
                    raise RuntimeError("SIMULATED_PROVISION_FAILURE_ALL_3_SCHEMAS")
            except RuntimeError:
                conn.rollback()

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                # Verify 0 orphans across ALL 3 schemas
                cur.execute(
                    "SELECT count(*) FROM domain_core_candidate.tenant_entitlements WHERE worktype_id = 'WT_ORPHAN_RB'"
                )
                self.assertEqual(cur.fetchone()[0], 0)
                cur.execute(
                    "SELECT count(*) FROM t02_iam_org_candidate.org_units WHERE unit_id = 'team-orphan-rb'"
                )
                self.assertEqual(cur.fetchone()[0], 0)
                cur.execute(
                    "SELECT count(*) FROM t02_iam_org_candidate.org_memberships WHERE project_id = 'proj-orphan-rb'"
                )
                self.assertEqual(cur.fetchone()[0], 0)
                cur.execute(
                    "SELECT count(*) FROM platform_ops_candidate.governed_provisions WHERE provision_id = 'prov-orphan-rb'"
                )
                self.assertEqual(cur.fetchone()[0], 0)
                # Prior committed provision remains intact
                cur.execute(
                    "SELECT count(*) FROM platform_ops_candidate.governed_provisions WHERE provision_id = 'prov-1'"
                )
                self.assertEqual(cur.fetchone()[0], 1)

        # Cross-tenant isolation on provisioned records
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM platform_ops_candidate.governed_provisions")
                self.assertEqual(cur.fetchone()[0], 0)

    def test_02_e10_14_physical_pg_dump_sha256_tamper_and_pg_restore_dr_rls(self) -> None:
        """E10-14: Real pg_dump --format=custom -> SHA-256 -> tamper check -> pg_restore to fresh DB -> RLS readback."""
        pg_dump = shutil.which("pg_dump")
        pg_restore = shutil.which("pg_restore")
        if not pg_dump or not pg_restore:
            self.skipTest("pg_dump/pg_restore not in PATH")

        dr_db = "aios_phys_dr_restore"
        dr_dsn = PG_DSN.rsplit("/", 1)[0] + "/" + dr_db
        dr_app_dsn = dr_dsn.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")

        with tempfile.TemporaryDirectory() as td:
            dump_file = os.path.join(td, "backup.dump")
            subprocess.run(
                [pg_dump, "--format=custom", "--no-owner", "--file", dump_file, PG_DSN],
                check=True,
                capture_output=True,
            )
            raw_bytes = open(dump_file, "rb").read()
            self.assertGreater(len(raw_bytes), 500)
            art_sha = hashlib.sha256(raw_bytes).hexdigest()

            # Tamper detection: flipping 1 byte changes SHA-256
            tampered_sha = hashlib.sha256(bytes([raw_bytes[0] ^ 0xFF]) + raw_bytes[1:]).hexdigest()
            self.assertNotEqual(art_sha, tampered_sha)

            # Create fresh DR target DB and restore
            admin_dsn = PG_DSN.rsplit("/", 1)[0] + "/postgres"
            with psycopg.connect(admin_dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(f"DROP DATABASE IF EXISTS {dr_db}")
                    cur.execute(f"CREATE DATABASE {dr_db} OWNER aios")

            try:
                subprocess.run(
                    [pg_restore, "--no-owner", "--dbname", dr_dsn, dump_file],
                    check=True,
                    capture_output=True,
                )
                # Verify product RLS catalog + Tenant A data + Tenant B 0-row isolation on restored DB
                with psycopg.connect(dr_app_dsn) as conn:
                    with conn.cursor() as cur:
                        audit = verify_product_rls_catalog(
                            cur,
                            schemas=("t02_iam_org_candidate", "domain_core_candidate", "platform_ops_candidate"),
                        )
                        self.assertTrue(audit["ok"], f"Restored DB RLS failure: {audit['failures']}")
                        _set_scope(cur, self.scope_a)
                        cur.execute("SELECT count(*) FROM platform_ops_candidate.governed_provisions")
                        self.assertGreaterEqual(cur.fetchone()[0], 1)
                with psycopg.connect(dr_app_dsn) as conn:
                    with conn.cursor() as cur:
                        _set_scope(cur, self.scope_b)
                        cur.execute("SELECT count(*) FROM platform_ops_candidate.governed_provisions")
                        self.assertEqual(cur.fetchone()[0], 0)
            finally:
                with psycopg.connect(admin_dsn, autocommit=True) as conn:
                    with conn.cursor() as cur:
                        cur.execute(f"DROP DATABASE IF EXISTS {dr_db}")

    def test_03_e10_15_physical_concurrent_load_and_scale_benchmark(self) -> None:
        """E10-15: 8 concurrent workers x 25 physical PG RLS transactions = 200 ops; measure real RPS & p95."""
        workers = 8
        ops_per_worker = 25
        latencies_ms: list[float] = []
        errors: list[str] = []
        lock = threading.Lock()

        t_start = time.monotonic()

        def worker(wid: int) -> None:
            try:
                with psycopg.connect(self.app_dsn) as conn:
                    for i in range(ops_per_worker):
                        t0 = time.monotonic()
                        with conn.cursor() as cur:
                            _set_scope(cur, self.scope_a)
                            cur.execute(
                                "SELECT count(*) FROM t02_iam_org_candidate.org_units WHERE status = 'ACTIVE'"
                            )
                            _ = cur.fetchone()
                        conn.commit()
                        dt = (time.monotonic() - t0) * 1000.0
                        with lock:
                            latencies_ms.append(dt)
            except Exception as exc:
                with lock:
                    errors.append(f"w{wid}:{exc}")

        threads = [threading.Thread(target=worker, args=(w,)) for w in range(workers)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=30)

        total_s = max(time.monotonic() - t_start, 1e-6)
        self.assertEqual(errors, [], f"Load test errors: {errors}")
        self.assertEqual(len(latencies_ms), workers * ops_per_worker)
        latencies_ms.sort()
        p95_ms = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
        rps = len(latencies_ms) / total_s
        self.assertGreater(rps, 20.0)
        self.assertLess(p95_ms, 500.0)
        print(
            f"\n[E10-15 PHYSICAL PG LOAD] ops={len(latencies_ms)} workers={workers} "
            f"rps={rps:.1f} p50={statistics.median(latencies_ms):.2f}ms p95={p95_ms:.2f}ms errors=0"
        )


if __name__ == "__main__":
    unittest.main()
