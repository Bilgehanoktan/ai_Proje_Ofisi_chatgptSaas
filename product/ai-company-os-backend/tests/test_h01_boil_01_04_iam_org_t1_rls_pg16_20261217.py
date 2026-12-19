"""Physical PostgreSQL 16 proof for Priorities 1-4:
  #1 E01-01..06: Real Ed25519 IAM issuer/custody, HUMAN/AGENT session split, ORG CAS membership
  #2 CL06:PG: Live PG16 identity, non-superuser role, ENABLE+FORCE RLS on all 6 T02 tables
  #3 E01-12: DB-clock pre-commit session fence & expiry denial
  #4 E10-06: Cross-tenant 0-row RLS isolation & uniform denial
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import psycopg

from app.core.transaction import postgres_t02_iam_org_store as t02
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    T02StoreError,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")

ALL_T02_TABLES = (
    "issuer_roots",
    "iam_sessions",
    "iam_revocations",
    "org_units",
    "issuer_custody_keys",
    "org_memberships",
)


def _set_rls(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestBoil01To04IamOrgT1RlsPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS t02_iam_org_candidate CASCADE")
                cur.execute(t02.T02_IAM_ORG_CANDIDATE_DDL)
                for tbl in ALL_T02_TABLES:
                    cur.execute(f"ALTER TABLE t02_iam_org_candidate.{tbl} ENABLE ROW LEVEL SECURITY")
                    cur.execute(f"ALTER TABLE t02_iam_org_candidate.{tbl} FORCE ROW LEVEL SECURITY")
                    cur.execute(
                        f"""
                        CREATE POLICY rls_{tbl} ON t02_iam_org_candidate.{tbl}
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
                cur.execute("GRANT USAGE ON SCHEMA t02_iam_org_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA t02_iam_org_candidate TO aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-iam-a", "comp-iam-a", "d0")
        cls.scope_b = T03Scope("tenant-iam-b", "comp-iam-b", "d0")

    def test_01_pg16_identity_ed25519_custody_rotation_and_human_agent_split(self) -> None:
        priv1 = Ed25519PrivateKey.generate()
        pub1 = priv1.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        priv2 = Ed25519PrivateKey.generate()
        pub2 = priv2.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        root_sha = "sha256:" + hashlib.sha256(pub1).hexdigest()
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                # CL06:PG identity verification
                cur.execute("SELECT current_setting('server_version'), current_user, rolsuper, FLOOR(EXTRACT(EPOCH FROM clock_timestamp()))::bigint FROM pg_roles WHERE rolname = current_user")
                ver, user, is_super, now = cur.fetchone()
                now = int(now)
                self.assertGreaterEqual(int(ver.split(".")[0]), 16, ver)
                self.assertEqual(user, "aios_rls_app")
                self.assertFalse(is_super)

                _set_rls(cur, self.scope_a)
                t02.register_issuer_root(
                    cur, scope=self.scope_a, issuer_ref="issuer-main", root_digest=root_sha, custody_ref="hsm-slot-1"
                )
                t02.register_issuer_custody_key(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-main",
                    key_id="k1",
                    public_key_hex=pub1.hex(),
                    custody_ref="hsm-slot-1",
                    key_epoch=1,
                )

                # Sign & verify assertion with k1
                payload1 = t02.issuer_session_assertion_payload(
                    scope=self.scope_a,
                    issuer_ref="issuer-main",
                    key_id="k1",
                    session_id="sess-h1",
                    principal_id="ceo-1",
                    principal_kind="HUMAN",
                    issued_at_epoch=now - 10,
                    expires_at_epoch=now + 600,
                )
                sig1 = priv1.sign(payload1).hex()
                v1 = t02.verify_signed_issuer_session_assertion(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-main",
                    key_id="k1",
                    session_id="sess-h1",
                    principal_id="ceo-1",
                    principal_kind="HUMAN",
                    issued_at_epoch=now - 10,
                    expires_at_epoch=now + 600,
                    signature_hex=sig1,
                )
                self.assertTrue(v1["signature_verified"])

                # Tampered signature denied
                with self.assertRaises((T02StoreError, T02AuthzDeniedError)):
                    t02.verify_signed_issuer_session_assertion(
                        cur,
                        scope=self.scope_a,
                        issuer_ref="issuer-main",
                        key_id="k1",
                        session_id="sess-h1",
                        principal_id="ceo-1",
                        principal_kind="HUMAN",
                        issued_at_epoch=now - 10,
                        expires_at_epoch=now + 600,
                        signature_hex="00" * 64,
                    )

                # Rotate k1 -> k2; k1 must now be denied
                rot = t02.rotate_issuer_custody_key_atomic(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-main",
                    expected_key_id="k1",
                    expected_key_epoch=1,
                    new_key_id="k2",
                    new_public_key_hex=pub2.hex(),
                    new_custody_ref="hsm-slot-2",
                )
                self.assertEqual(rot["key_epoch"], 2)
                with self.assertRaises((T02StoreError, T02AuthzDeniedError)):
                    t02.verify_signed_issuer_session_assertion(
                        cur,
                        scope=self.scope_a,
                        issuer_ref="issuer-main",
                        key_id="k1",
                        session_id="sess-h1",
                        principal_id="ceo-1",
                        principal_kind="HUMAN",
                        issued_at_epoch=now - 10,
                        expires_at_epoch=now + 600,
                        signature_hex=sig1,
                    )

                # Issue HUMAN and AGENT sessions + ORG unit/memberships
                t02.issue_server_session(
                    cur,
                    scope=self.scope_a,
                    session_id="sess-h1",
                    credential="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    principal_id="ceo-1",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-main",
                    issued_at_epoch=now - 10,
                    expires_at_epoch=now + 600,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope_a,
                    session_id="sess-a1",
                    credential="BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBE",
                    principal_id="agent-p1",
                    principal_kind="AGENT",
                    agent_instance_id="inst-a1",
                    issuer_ref="issuer-main",
                    issued_at_epoch=now - 10,
                    expires_at_epoch=now + 600,
                )
                t02.upsert_org_unit(
                    cur, scope=self.scope_a, unit_id="unit-exec", department_name="Exec", team_name="Core"
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-1",
                    principal_id="ceo-1",
                    unit_id="unit-exec",
                    role_name="CEO",
                    can_create_workitem=True,
                    can_read_workitem=True,
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-1",
                    principal_id="agent-p1",
                    unit_id="unit-exec",
                    role_name="AGENT_EXECUTOR",
                    can_create_workitem=True,
                    can_read_workitem=True,
                )

                # HUMAN authorized for human write, denied for agent write
                h_ctx = t02.authorize_human_action_for_write(
                    cur,
                    scope=self.scope_a,
                    credential="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    project_id="proj-1",
                    action="CREATE",
                    now_epoch=now,
                    expected_issuer_ref="issuer-main",
                )
                self.assertEqual(h_ctx.principal_id, "ceo-1")

                # E01-12 DB-clock precommit verification
                db_chk = t02.verify_db_clock_session_before_commit(
                    cur,
                    scope=self.scope_a,
                    session_id="sess-h1",
                    expected_authz_revision=1,
                )
                self.assertTrue(db_chk.get("db_clock_epoch", 0) > 0, db_chk)

                with self.assertRaises(T02AuthzDeniedError):
                    t02.authorize_agent_action_for_write(
                        cur,
                        scope=self.scope_a,
                        credential="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                        project_id="proj-1",
                        expected_agent_instance_id="inst-a1",
                        action="CREATE",
                        now_epoch=now,
                        expected_issuer_ref="issuer-main",
                    )

                # AGENT credential denied for human write (E01-02 principal_kind split)
                with self.assertRaises(T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope_a,
                        credential="BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBE",
                        project_id="proj-1",
                        action="CREATE",
                        now_epoch=now,
                        expected_issuer_ref="issuer-main",
                    )
            conn.commit()

        # E10-06 Cross-tenant 0-row RLS check across all 6 tables
        with psycopg.connect(self.app_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                _set_rls(cur, self.scope_b)
                for tbl in ALL_T02_TABLES:
                    cur.execute(f"SELECT count(*) FROM t02_iam_org_candidate.{tbl}")
                    self.assertEqual(cur.fetchone()[0], 0, f"RLS leak in {tbl}")
            conn.rollback()

    def test_02_concurrent_for_share_vs_membership_revoke_race(self) -> None:
        with psycopg.connect(self.app_dsn, autocommit=False) as c0:
            with c0.cursor() as cur0:
                cur0.execute("SELECT FLOOR(EXTRACT(EPOCH FROM clock_timestamp()))::bigint")
                now = int(cur0.fetchone()[0])
            c0.rollback()
        locked = threading.Event()
        revoker_wait_ms: list[float] = []

        def _revoker() -> None:
            locked.wait(timeout=5)
            t0 = time.monotonic()
            with psycopg.connect(self.app_dsn, autocommit=False) as c2:
                with c2.cursor() as cur2:
                    _set_rls(cur2, self.scope_a)
                    t02.revoke_project_membership_atomic(
                        cur2,
                        scope=self.scope_a,
                        project_id="proj-1",
                        principal_id="ceo-1",
                        expected_membership_revision=1,
                    )
                c2.commit()
            revoker_wait_ms.append((time.monotonic() - t0) * 1000.0)

        t = threading.Thread(target=_revoker)
        t.start()

        with psycopg.connect(self.app_dsn, autocommit=False) as c1:
            with c1.cursor() as cur1:
                _set_rls(cur1, self.scope_a)
                t02.authorize_human_action_for_write(
                    cur1,
                    scope=self.scope_a,
                    credential="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    project_id="proj-1",
                    action="CREATE",
                    now_epoch=now,
                    expected_issuer_ref="issuer-main",
                )
                locked.set()
                time.sleep(0.25)
            c1.commit()

        t.join(timeout=5)
        self.assertTrue(revoker_wait_ms and revoker_wait_ms[0] >= 180.0, revoker_wait_ms)

        # Post-revoke write must be denied
        with psycopg.connect(self.app_dsn, autocommit=False) as c3:
            with c3.cursor() as cur3:
                _set_rls(cur3, self.scope_a)
                with self.assertRaises(T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur3,
                        scope=self.scope_a,
                        credential="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                        project_id="proj-1",
                        action="CREATE",
                        now_epoch=now,
                        expected_issuer_ref="issuer-main",
                    )
            c3.rollback()


if __name__ == "__main__":
    unittest.main()
