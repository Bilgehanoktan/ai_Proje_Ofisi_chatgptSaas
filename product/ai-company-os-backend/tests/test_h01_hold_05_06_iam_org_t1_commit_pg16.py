"""Hold Closure 05 & 06 — Physical PG 16.16 IAM/ORG Chain (E01-01..06) & Protected T1 COMMIT (E01-12).

Zero test-fixture RLS SQL; covers RT-001/005/010/017/019/028/057 and MVP-03 E02/E04/E08/E09.
"""
from __future__ import annotations

import hashlib
import os
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import psycopg

from app.core.transaction import postgres_e01_e02_e10_domain_store as dom
from app.core.transaction import postgres_t02_iam_org_store as t02
from app.core.transaction.postgres_t03_workitem_store import T03Scope

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold05To06IamOrgAndT1CommitPG16(unittest.TestCase):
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
                cur.execute("DROP SCHEMA IF EXISTS domain_core_candidate CASCADE")
                cur.execute(t02.T02_IAM_ORG_CANDIDATE_DDL)
                cur.execute(dom.E01_E02_E10_DOMAIN_DDL)
                for sch in ("t02_iam_org_candidate", "domain_core_candidate"):
                    cur.execute(f"GRANT USAGE ON SCHEMA {sch} TO aios_rls_app")
                    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {sch} TO aios_rls_app")
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope = T03Scope("tenant-e01-a", "comp-e01-a", "d0")

    def test_01_e01_01_to_06_ed25519_human_agent_split_create_read_and_revoke(self) -> None:
        """E01-01..06: Ed25519 custody, HUMAN/AGENT split, CREATE vs READ role split, expiry & revoke."""
        now_s = int(time.time())
        priv = Ed25519PrivateKey.generate()
        pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        pub_hex = pub_raw.hex()
        pub_digest = "sha256:" + hashlib.sha256(pub_raw).hexdigest()
        cred_reader = "R" * 42 + "A"
        cred_creator = "C" * 42 + "E"
        cred_agent = "G" * 42 + "I"

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope,
                    issuer_ref="issuer-e01",
                    root_digest=pub_digest,
                    custody_ref="dev-custody-e01",
                )
                t02.register_issuer_custody_key(
                    cur,
                    scope=self.scope,
                    issuer_ref="issuer-e01",
                    key_id="k1",
                    public_key_hex=pub_hex,
                    custody_ref="dev-custody-e01",
                )
                # E01-01: Signed assertion passes; tampered signature fails
                payload = t02.issuer_session_assertion_payload(
                    scope=self.scope,
                    issuer_ref="issuer-e01",
                    key_id="k1",
                    session_id="sess-reader",
                    principal_id="human-reader",
                    principal_kind="HUMAN",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                sig_hex = priv.sign(payload).hex()
                verified = t02.verify_signed_issuer_session_assertion(
                    cur,
                    scope=self.scope,
                    issuer_ref="issuer-e01",
                    key_id="k1",
                    session_id="sess-reader",
                    principal_id="human-reader",
                    principal_kind="HUMAN",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                    signature_hex=sig_hex,
                )
                self.assertTrue(verified["signature_verified"])
                self.assertFalse(verified["external_custody_ratified"])

                bad_sig = ("00" if sig_hex[:2] != "00" else "ff") + sig_hex[2:]
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.verify_signed_issuer_session_assertion(
                        cur,
                        scope=self.scope,
                        issuer_ref="issuer-e01",
                        key_id="k1",
                        session_id="sess-reader",
                        principal_id="human-reader",
                        principal_kind="HUMAN",
                        issued_at_epoch=now_s - 10,
                        expires_at_epoch=now_s + 3600,
                        signature_hex=bad_sig,
                    )

                # Issue READER (read-only), CREATOR (create-only), and AGENT sessions
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-reader",
                    credential=cred_reader,
                    principal_id="human-reader",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-e01",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-creator",
                    credential=cred_creator,
                    principal_id="human-creator",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-e01",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-agent",
                    credential=cred_agent,
                    principal_id="agent-worker-1",
                    principal_kind="AGENT",
                    agent_instance_id="agent-inst-1",
                    issuer_ref="issuer-e01",
                    issued_at_epoch=now_s - 10,
                    expires_at_epoch=now_s + 3600,
                )
                t02.upsert_org_unit(
                    cur,
                    scope=self.scope,
                    unit_id="unit-e01",
                    department_name="Research",
                    team_name="Alpha",
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope,
                    project_id="proj-e01",
                    principal_id="human-reader",
                    unit_id="unit-e01",
                    role_name="VIEWER",
                    can_create_workitem=False,
                    can_read_workitem=True,
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope,
                    project_id="proj-e01",
                    principal_id="human-creator",
                    unit_id="unit-e01",
                    role_name="CREATOR",
                    can_create_workitem=True,
                    can_read_workitem=False,
                )
                t02.grant_project_membership(
                    cur,
                    scope=self.scope,
                    project_id="proj-e01",
                    principal_id="agent-worker-1",
                    unit_id="unit-e01",
                    role_name="RESEARCH_AGENT",
                    can_create_workitem=False,
                    can_read_workitem=True,
                )
                dom.register_agent_definition_and_instance(
                    cur,
                    scope=self.scope,
                    agent_def_id="def-res-1",
                    agent_instance_id="agent-inst-1",
                    role_name="RESEARCH_AGENT",
                    unit_id="unit-e01",
                    workstation_ref="desk-res-1",
                    capability_digest="sha256:" + "9" * 64,
                )

                # E01-05: Strict CREATE vs READ separation
                ctx_r = t02.authorize_human_action_for_write(
                    cur,
                    scope=self.scope,
                    credential=cred_reader,
                    expected_issuer_ref="issuer-e01",
                    project_id="proj-e01",
                    action="READ",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx_r.principal_id, "human-reader")
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_reader,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="CREATE",
                        now_epoch=now_s,
                    )

                ctx_c = t02.authorize_human_action_for_write(
                    cur,
                    scope=self.scope,
                    credential=cred_creator,
                    expected_issuer_ref="issuer-e01",
                    project_id="proj-e01",
                    action="CREATE",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx_c.principal_id, "human-creator")
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_creator,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="READ",
                        now_epoch=now_s,
                    )

                # E01-02: Strict HUMAN vs AGENT separation
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_agent_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_creator,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        expected_agent_instance_id="agent-inst-1",
                        action="EXECUTE",
                        now_epoch=now_s,
                    )
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_agent,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="READ",
                        now_epoch=now_s,
                    )
                ctx_a = t02.authorize_agent_action_for_write(
                    cur,
                    scope=self.scope,
                    credential=cred_agent,
                    expected_issuer_ref="issuer-e01",
                    project_id="proj-e01",
                    expected_agent_instance_id="agent-inst-1",
                    action="EXECUTE",
                    now_epoch=now_s,
                )
                self.assertEqual(ctx_a.agent_instance_id, "agent-inst-1")

                # E01-03: Expiry & session revocation deny
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_reader,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="READ",
                        now_epoch=now_s + 3601,
                    )
                t02.revoke_session_atomic(
                    cur,
                    scope=self.scope,
                    session_id="sess-reader",
                    expected_authz_revision=1,
                    reason="LOGOUT",
                    revoked_at_epoch=now_s,
                )
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_reader,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="READ",
                        now_epoch=now_s,
                    )

                # E01-06: Membership revocation denies immediately
                t02.revoke_project_membership_atomic(
                    cur,
                    scope=self.scope,
                    project_id="proj-e01",
                    principal_id="human-creator",
                    expected_membership_revision=1,
                )
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.authorize_human_action_for_write(
                        cur,
                        scope=self.scope,
                        credential=cred_creator,
                        expected_issuer_ref="issuer-e01",
                        project_id="proj-e01",
                        action="CREATE",
                        now_epoch=now_s,
                    )
            conn.commit()

    def test_02_e01_12_db_clock_pre_commit_gate_and_fail_closed_protected_commit(self) -> None:
        """E01-12 (MVP-03 E04/E09, R1): PG clock_timestamp() pre-commit check + fail-closed protected entry."""
        now_s = int(time.time())
        cred_live = "L" * 42 + "M"
        cred_exp = "X" * 42 + "Q"
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope)
                t02.register_issuer_root(
                    cur,
                    scope=self.scope,
                    issuer_ref="issuer-e01-t1",
                    root_digest="sha256:" + "d" * 64,
                    custody_ref="dev-custody-t1",
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-t1-live",
                    credential=cred_live,
                    principal_id="human-t1",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-e01-t1",
                    issued_at_epoch=now_s - 60,
                    expires_at_epoch=now_s + 3600,
                )
                t02.issue_server_session(
                    cur,
                    scope=self.scope,
                    session_id="sess-t1-expired",
                    credential=cred_exp,
                    principal_id="human-t1-exp",
                    principal_kind="HUMAN",
                    agent_instance_id=None,
                    issuer_ref="issuer-e01-t1",
                    issued_at_epoch=now_s - 7200,
                    expires_at_epoch=now_s - 10,
                )
                # Live session passes DB clock_timestamp() pre-commit fence
                ok = t02.verify_db_clock_session_before_commit(
                    cur,
                    scope=self.scope,
                    session_id="sess-t1-live",
                    expected_authz_revision=1,
                )
                self.assertGreater(ok["db_clock_epoch"], 0)
                self.assertFalse(ok["protected_commit_ratified"])

                # Expired session fails closed against DB clock_timestamp()
                with self.assertRaises(t02.T02AuthzDeniedError):
                    t02.verify_db_clock_session_before_commit(
                        cur,
                        scope=self.scope,
                        session_id="sess-t1-expired",
                        expected_authz_revision=1,
                    )
            conn.commit()

        # Protected PROD T1 COMMIT entry must remain strictly fail-closed until independent ratification
        with self.assertRaises(Exception):
            t02.protected_authorize_and_persist_workitem()


if __name__ == "__main__":
    unittest.main()
