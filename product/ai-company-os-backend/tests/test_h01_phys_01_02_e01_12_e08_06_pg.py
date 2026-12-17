"""Physical Goal 01 & 02 — E01-12 Protected Physical T1 COMMIT/Fencing/Expiry & E08-06 Witness/Custody/Restore Security.

Runs on physical PostgreSQL with non-superuser aios_rls_app and product-embedded ENABLE+FORCE RLS.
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
from app.core.transaction.postgres_t03_workitem_store import T03Scope

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestPhys01To02E0112AndE0806PG(unittest.TestCase):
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
                cur.execute("DROP SCHEMA IF EXISTS t02_iam_org_candidate CASCADE")
                cur.execute(t02.T02_IAM_ORG_CANDIDATE_DDL)
                cur.execute("GRANT USAGE ON SCHEMA t02_iam_org_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA t02_iam_org_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-p01-a", "comp-p01-a", "d0")
        cls.scope_b = T03Scope("tenant-p01-b", "comp-p01-b", "d0")

    def test_01_e01_12_physical_two_connection_commit_fence_and_db_clock_expiry(self) -> None:
        """E01-12: Real 2-connection FOR SHARE vs FOR UPDATE session revocation serialization + DB clock expiry."""
        now_s = int(time.time())
        cred = "P" * 42 + "A"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-t1",
                    root_digest="sha256:" + "a" * 64,
                    custody_ref="dev-custody-t1",
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope_a,
                    session_id="sess-t1-race",
                    credential=cred,
                    principal_id="human-t1-race",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-t1",
                    issued_at_epoch=now_s - 30,
                    expires_at_epoch=now_s + 3600,
                )
                t02.upsert_org_unit(
                    cur, scope=self.scope_a, unit_id="unit-t1", department_name="Ops", team_name="Core"
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope_a,
                    project_id="proj-t1",
                    principal_id="human-t1-race",
                    unit_id="unit-t1",
                    role_name="CEO",
                    can_create_workitem=True,
                    can_read_workitem=True,
                )
            conn.commit()

        locked_evt = threading.Event()
        revoke_elapsed_ms: list[float] = []

        def revoker() -> None:
            locked_evt.wait(timeout=5)
            t0 = time.monotonic()
            with psycopg.connect(self.app_dsn) as c2:
                with c2.cursor() as cur2:
                    _set_scope(cur2, self.scope_a)
                    t02.revoke_session_atomic(
                        cur2,
                        scope=self.scope_a,
                        session_id="sess-t1-race",
                        expected_authz_revision=1,
                        reason="CONCURRENT_REVOKE",
                        revoked_at_epoch=now_s,
                    )
                c2.commit()
            revoke_elapsed_ms.append((time.monotonic() - t0) * 1000.0)

        thr = threading.Thread(target=revoker)
        thr.start()

        with psycopg.connect(self.app_dsn) as c1:
            with c1.cursor() as cur1:
                _set_scope(cur1, self.scope_a)
                ctx = t02.authorize_human_action_for_write(
                    cur1,
                    scope=self.scope_a,
                    credential=cred,
                    expected_issuer_ref="issuer-t1",
                    project_id="proj-t1",
                    action="CREATE",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx.session_id, "sess-t1-race")
                locked_evt.set()
                time.sleep(0.20)
                gate = t02.verify_db_clock_session_before_commit(
                    cur1,
                    scope=self.scope_a,
                    session_id="sess-t1-race",
                    expected_authz_revision=1,
                )
                self.assertFalse(gate["protected_commit_ratified"])
            c1.commit()

        thr.join(timeout=10)
        self.assertEqual(len(revoke_elapsed_ms), 1)
        # Revoker must have been blocked by c1's FOR SHARE lock until c1 committed
        self.assertGreaterEqual(revoke_elapsed_ms[0], 150.0)

        # Post-revoke attempt must fail closed
        with psycopg.connect(self.app_dsn) as c3:
            with c3.cursor() as cur3:
                _set_scope(cur3, self.scope_a)
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.verify_db_clock_session_before_commit(
                        cur3,
                        scope=self.scope_a,
                        session_id="sess-t1-race",
                        expected_authz_revision=1,
                    )

        # Protected PROD T1 COMMIT remains fail-closed HOLD
        with self.assertRaises(Exception):
            t02.protected_authorize_and_persist_workitem()

    def test_02_e08_06_ed25519_custody_rotation_anti_replay_and_cross_tenant_isolation(self) -> None:
        """E08-06: Ed25519 custody key rotation (epoch 1->2), old-key replay rejection, cross-tenant 0-row."""
        now_s = int(time.time())
        priv1 = Ed25519PrivateKey.generate()
        pub1_raw = priv1.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        pub1_hex = pub1_raw.hex()
        pub1_dig = "sha256:" + hashlib.sha256(pub1_raw).hexdigest()

        priv2 = Ed25519PrivateKey.generate()
        pub2_raw = priv2.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        pub2_hex = pub2_raw.hex()

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    root_digest=pub1_dig,
                    custody_ref="dev-custody-w1",
                )
                t02.register_issuer_custody_key(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    key_id="k1",
                    public_key_hex=pub1_hex,
                    custody_ref="dev-custody-w1",
                )
                # Rotate k1 -> k2 (epoch 1 -> 2)
                rot = t02.rotate_issuer_custody_key_atomic(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    expected_key_id="k1",
                    new_key_id="k2",
                    new_public_key_hex=pub2_hex,
                    new_custody_ref="dev-custody-w2",
                    expected_key_epoch=1,
                )
                self.assertEqual(rot["key_epoch"], 2)

                # Old rotated key k1 is rejected (anti-replay)
                p_old = t02.issuer_session_assertion_payload(
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    key_id="k1",
                    session_id="sess-w1",
                    principal_id="human-w1",
                    principal_kind="HUMAN",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 600,
                )
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.verify_signed_issuer_session_assertion(
                        cur,
                        scope=self.scope_a,
                        issuer_ref="issuer-witness",
                        key_id="k1",
                        session_id="sess-w1",
                        principal_id="human-w1",
                        principal_kind="HUMAN",
                        issued_at_epoch=now_s - 10,
                        expires_at_epoch=now_s + 600,
                        signature_hex=priv1.sign(p_old).hex(),
                    )

                # New active key k2 passes
                p_new = t02.issuer_session_assertion_payload(
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    key_id="k2",
                    session_id="sess-w2",
                    principal_id="human-w1",
                    principal_kind="HUMAN",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 600,
                )
                ok = t02.verify_signed_issuer_session_assertion(
                    cur,
                    scope=self.scope_a,
                    issuer_ref="issuer-witness",
                    key_id="k2",
                    session_id="sess-w2",
                    principal_id="human-w1",
                    principal_kind="HUMAN",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 600,
                    signature_hex=priv2.sign(p_new).hex(),
                )
                self.assertTrue(ok["signature_verified"])
                self.assertEqual(ok["key_epoch"], 2)
                self.assertFalse(ok["external_custody_ratified"])
            conn.commit()

        # Cross-tenant custody keys table sees 0 rows
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM t02_iam_org_candidate.issuer_custody_keys")
                self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
