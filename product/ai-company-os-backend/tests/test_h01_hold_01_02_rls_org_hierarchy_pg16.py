"""Hold Closure 01 & 02 — Physical PG 16.16 Product-DDL RLS (E10-06) & ORG Hierarchy/CAS (E10-03).

Zero test-fixture RLS SQL: all 7 schemas / 36 tables rely strictly on the product DDLs'
own embedded ENABLE + FORCE ROW LEVEL SECURITY and fail-closed product_rls_* policies.
"""
from __future__ import annotations

import os
import unittest

import psycopg
from psycopg.errors import InsufficientPrivilege

from app.api.postgres_e05_e08_projection_qa_service import E05_E08_QA_SKILL_DDL
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import E03_E04_E09_EXECUTION_DDL
from app.core.platform.postgres_e10_platform_ops_store import E10_PLATFORM_OPS_DDL
from app.core.transaction import postgres_t02_iam_org_store as t02
from app.core.transaction.postgres_e01_e02_e10_domain_store import E01_E02_E10_DOMAIN_DDL
from app.core.transaction.postgres_product_rls import (
    PRODUCT_RLS_CATALOG,
    verify_product_rls_catalog,
)
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreConflictError
from app.engines.office_engine.postgres_multi_floor_store import OFFICE_ENGINE_MULTI_FLOOR_DDL
from app.engines.worktypes.postgres_obl_obligation_engine import OBL_ENGINE_DDL
from app.engines.worktypes.postgres_xw1_excel_engine import XW1_EXCEL_DDL

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")

ALL_PRODUCT_DDLS = (
    ("t02_iam_org_candidate", t02.T02_IAM_ORG_CANDIDATE_DDL),
    ("domain_core_candidate", E01_E02_E10_DOMAIN_DDL),
    ("execution_candidate", E03_E04_E09_EXECUTION_DDL),
    ("qa_skill_candidate", E05_E08_QA_SKILL_DDL),
    ("platform_ops_candidate", E10_PLATFORM_OPS_DDL),
    ("worktype_xw1_candidate", XW1_EXCEL_DDL),
    ("worktype_obl_candidate", OBL_ENGINE_DDL),
    ("office_engine_candidate", OFFICE_ENGINE_MULTI_FLOOR_DDL),
)


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold01To02ProductRlsAndOrgHierarchyPG16(unittest.TestCase):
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
                for schema, ddl in ALL_PRODUCT_DDLS:
                    cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
                    # Strictly product DDL only — zero test-fixture RLS or policy SQL!
                    cur.execute(ddl)
                    cur.execute(f"GRANT USAGE ON SCHEMA {schema} TO aios_rls_app")
                    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-rls-a", "comp-rls-a", "d0")
        cls.scope_b = T03Scope("tenant-rls-b", "comp-rls-b", "d0")

    def test_01_product_ddl_embeds_enable_force_rls_and_policies_on_all_36_tables(self) -> None:
        """E10-06: Verify all 7 schemas / 36 product tables have product_rls_* and non-superuser role."""
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                audit = verify_product_rls_catalog(cur)
        self.assertTrue(audit["ok"], f"Product RLS failures: {audit['failures']}")
        expected_total = sum(len(tbls) for tbls in PRODUCT_RLS_CATALOG.values())
        self.assertEqual(audit["table_count"], expected_total)
        self.assertGreaterEqual(expected_total, 36)
        self.assertEqual(audit["role"]["current_user"], "aios_rls_app")
        self.assertFalse(audit["role"]["rolsuper"])
        self.assertFalse(audit["role"]["rolbypassrls"])

    def test_02_fail_closed_unset_and_cross_tenant_read_write_denial_and_uniform_existence(self) -> None:
        """E10-06 (RT-005/028/045, MVP-03 E08): Unset scope, cross-tenant read/write/insert, uniform 403."""
        # Seed Tenant A issuer + session + org unit + membership
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-a",
                    root_digest="sha256:" + "a" * 64,
                    custody_ref="custody-a",
                )
                cred_a = "A" * 42 + "A"
                t02.issue_server_session(
                    cur,
                    scope=self.scope_a,
                    session_id="sess-a-1",
                    credential=cred_a,
                    principal_id="human-a-1",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-a",
                    issued_at_epoch=1700000000,
                    expires_at_epoch=1900000000,
                )
                t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="unit-a-root",
                    department_name="Engineering",
                    team_name="Core",
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-secret-a",
                    principal_id="human-a-1",
                    unit_id="unit-a-root",
                    role_name="CEO",
                    can_create_workitem=True,
                    can_read_workitem=True,
                )
            conn.commit()

        # 1) Unset / empty tenant setting must fail closed (0 rows + insert rejected)
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM t02_iam_org_candidate.org_units")
                self.assertEqual(cur.fetchone()[0], 0)
                with self.assertRaises(InsufficientPrivilege):
                    cur.execute(
                        "INSERT INTO t02_iam_org_candidate.org_units "
                        "(tenant_id, company_id, environment_id, unit_id, department_name, team_name, status) "
                        "VALUES ('', '', '', 'u-empty', 'D', 'T', 'ACTIVE')"
                    )
            conn.rollback()

        # 2) Tenant B sees 0 rows, updates 0 rows, deletes 0 rows, cannot insert Tenant A row
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM t02_iam_org_candidate.org_units")
                self.assertEqual(cur.fetchone()[0], 0)
                cur.execute(
                    "UPDATE t02_iam_org_candidate.org_units SET status = 'ARCHIVED' WHERE unit_id = 'unit-a-root'"
                )
                self.assertEqual(cur.rowcount, 0)
                cur.execute(
                    "DELETE FROM t02_iam_org_candidate.org_units WHERE unit_id = 'unit-a-root'"
                )
                self.assertEqual(cur.rowcount, 0)
                with self.assertRaises(InsufficientPrivilege):
                    cur.execute(
                        "INSERT INTO t02_iam_org_candidate.org_units "
                        "(tenant_id, company_id, environment_id, unit_id, department_name, team_name, status) "
                        "VALUES (%s, %s, %s, 'u-forged', 'D', 'T', 'ACTIVE')",
                        (self.scope_a.tenant_id, self.scope_a.company_id, self.scope_a.environment_id),
                    )
            conn.rollback()

        # 3) Uniform existence-leak denial: existing cross-tenant project vs non-existent project
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope_b,
                    issuer_ref="issuer-b",
                    root_digest="sha256:" + "b" * 64,
                    custody_ref="custody-b",
                )
                cred_b = "B" * 42 + "E"
                t02.issue_server_session(
                    cur,
                    scope=self.scope_b,
                    session_id="sess-b-1",
                    credential=cred_b,
                    principal_id="human-b-1",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-b",
                    issued_at_epoch=1700000000,
                    expires_at_epoch=1900000000,
                )
                err_existing = None
                err_missing = None
                try:
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope_b,
                        credential=cred_b,
                        expected_issuer_ref="issuer-b",
                        project_id="proj-secret-a",
                        action="READ",
                        now_epoch=1750000000,
                    )
                except t02.T02AuthzDeniedError as exc:
                    err_existing = (type(exc).__name__, exc.code, str(exc))
                try:
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope_b,
                        credential=cred_b,
                        expected_issuer_ref="issuer-b",
                        project_id="proj-does-not-exist-999",
                        action="READ",
                        now_epoch=1750000000,
                    )
                except t02.T02AuthzDeniedError as exc:
                    err_missing = (type(exc).__name__, exc.code, str(exc))
                self.assertIsNotNone(err_existing)
                self.assertEqual(err_existing, err_missing)
                self.assertEqual(err_existing[1], "T02_AUTHZ_DENIED")
            conn.commit()

    def test_03_org_hierarchy_cycle_cross_tenant_cas_and_current_revision_readback(self) -> None:
        """E10-03 (MVP-02 / RT-048): Multi-level dept/team hierarchy, cycle/cross-tenant/CAS guards, readback."""
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                root = t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="dept-exec",
                    department_name="Executive",
                    team_name="Leadership",
                )
                self.assertEqual(root["unit_revision"], 1)
                self.assertIsNone(root["parent_unit_id"])

                team = t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="team-eng",
                    department_name="Engineering",
                    team_name="Platform",
                    parent_unit_id="dept-exec",
                )
                self.assertEqual(team["parent_unit_id"], "dept-exec")

                sub = t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="subteam-ai",
                    department_name="Engineering",
                    team_name="AI-Runtime",
                    parent_unit_id="team-eng",
                )
                self.assertEqual(sub["parent_unit_id"], "team-eng")

                # Self-cycle denied
                with self.assertRaisesRegex(t02.T02StoreError, "T02_ORG_SELF_CYCLE_FORBIDDEN"):
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_a,
                        unit_id="dept-exec",
                        department_name="Executive",
                        team_name="Leadership",
                        parent_unit_id="dept-exec",
                    )

                # Multi-hop cycle denied (dept-exec -> subteam-ai -> team-eng -> dept-exec)
                with self.assertRaisesRegex(t02.T02StoreError, "T02_ORG_HIERARCHY_CYCLE_FORBIDDEN"):
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_a,
                        unit_id="dept-exec",
                        department_name="Executive",
                        team_name="Leadership",
                        parent_unit_id="subteam-ai",
                    )

                # CAS expected_revision: advance 1 -> 2, then reject stale revision 1
                adv = t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="team-eng",
                    department_name="Engineering",
                    team_name="Platform-V2",
                    parent_unit_id="dept-exec",
                    expected_revision=1,
                )
                self.assertEqual(adv["unit_revision"], 2)

                with self.assertRaisesRegex(T03StoreConflictError, "T02_ORG_UNIT_REVISION_MISMATCH"):
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_a,
                        unit_id="team-eng",
                        department_name="Engineering",
                        team_name="Platform-Stale",
                        parent_unit_id="dept-exec",
                        expected_revision=1,
                    )

                # Archived unit cannot be used as parent
                t02.upsert_org_unit(
                    cur,
                    scope=self.scope_a,
                    unit_id="dept-legacy",
                    department_name="Legacy",
                    team_name="Old",
                    status="ARCHIVED",
                )
                with self.assertRaisesRegex(t02.T02StoreError, "T02_ORG_PARENT_NOT_ACTIVE"):
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_a,
                        unit_id="team-orphan",
                        department_name="Legacy",
                        team_name="Child",
                        parent_unit_id="dept-legacy",
                    )

                # Authoritative current-revision hierarchy readback excludes archived units
                snap1 = t02.list_org_hierarchy_current_revision(cur, scope=self.scope_a)
                unit_ids = [u["unit_id"] for u in snap1["units"]]
                self.assertIn("dept-exec", unit_ids)
                self.assertIn("team-eng", unit_ids)
                self.assertIn("subteam-ai", unit_ids)
                self.assertNotIn("dept-legacy", unit_ids)
                self.assertTrue(snap1["hierarchy_revision_digest"].startswith("sha256:"))
            conn.commit()

        # Cross-tenant parent reference denied by RLS + parent check
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                with self.assertRaisesRegex(t02.T02StoreError, "T02_ORG_PARENT_NOT_FOUND"):
                    t02.upsert_org_unit(
                        cur,
                        scope=self.scope_b,
                        unit_id="team-b-hijack",
                        department_name="B",
                        team_name="Hijack",
                        parent_unit_id="dept-exec",
                    )
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
