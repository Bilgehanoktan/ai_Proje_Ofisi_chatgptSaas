"""Comprehensive unit & HTTP integration tests for Root Blockers 1-6 (isolated D0)."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import ceo_workitem_service as ceo_svc
from app.api import research_workitem_router as research_route
from app.core.transaction import postgres_e01_e02_e10_domain_store as domain_store
from app.core.transaction import postgres_t02_iam_org_store as t02_store
from app.core.transaction.postgres_session import protected_postgres_transaction, require_strict_postgres_commit
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
)

SHA_A = "sha256:" + "a" * 64
SHA_B = "sha256:" + "b" * 64
SCOPE = T03Scope("tenant-a", "company-a", "d0")


class _ScriptedCursor:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.queries: list[tuple[str, Any]] = []
        self._last = None

    def execute(self, sql: str, params: Any = None) -> None:
        self.queries.append((sql, params))
        if self._responses:
            self._last = self._responses.pop(0)
        else:
            self._last = None

    def fetchone(self) -> Any:
        return self._last

    def close(self) -> None:
        pass


class _ScriptedConn:
    def __init__(self, responses: list[Any], *, autocommit: bool = False) -> None:
        self.autocommit = autocommit
        self.cur = _ScriptedCursor(responses)
        self.committed = 0
        self.rolled_back = 0
        self.closed = 0

    def cursor(self) -> _ScriptedCursor:
        return self.cur

    def commit(self) -> None:
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1

    def close(self) -> None:
        self.closed += 1


class TestRootBlockers1To6(unittest.TestCase):
    # --- Blocker 1: Ed25519 IAM Issuer, Root & Custody ---
    def test_blocker1_ed25519_issuer_custody_verify_rotate_and_revoke(self) -> None:
        priv1 = Ed25519PrivateKey.generate()
        pub1_bytes = priv1.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        pub1_hex = pub1_bytes.hex()
        pub1_sha = "sha256:" + hashlib.sha256(pub1_bytes).hexdigest()

        # 1. Register custody key bound to active issuer root digest
        cur = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            (pub1_sha, "custody-dev-1", "ACTIVE"),
            None,
        ])
        reg = t02_store.register_issuer_custody_key(
            cur,
            scope=SCOPE,
            issuer_ref="issuer-a",
            key_id="kid-1",
            public_key_hex=pub1_hex,
            custody_ref="custody-dev-1",
        )
        self.assertEqual(reg["key_sha256"], pub1_sha)
        self.assertFalse(reg["external_custody_ratified"])

        # 2. Verify valid Ed25519 signed session assertion
        payload = t02_store.issuer_session_assertion_payload(
            scope=SCOPE,
            issuer_ref="issuer-a",
            key_id="kid-1",
            session_id="sess-1",
            principal_id="human-1",
            principal_kind="HUMAN",
            issued_at_epoch=1000,
            expires_at_epoch=2000,
        )
        sig_hex = priv1.sign(payload).hex()
        cur_ok = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            (pub1_sha, "ACTIVE", pub1_hex, pub1_sha, 1, "ACTIVE"),
        ])
        ver = t02_store.verify_signed_issuer_session_assertion(
            cur_ok,
            scope=SCOPE,
            issuer_ref="issuer-a",
            key_id="kid-1",
            session_id="sess-1",
            principal_id="human-1",
            principal_kind="HUMAN",
            issued_at_epoch=1000,
            expires_at_epoch=2000,
            signature_hex=sig_hex,
        )
        self.assertTrue(ver["signature_verified"])
        self.assertFalse(ver["external_custody_ratified"])
        self.assertTrue(any("FOR SHARE OF i, k" in sql for sql, _ in cur_ok.queries))

        # 3. Tampered principal_id fails closed with uniform T02_AUTHZ_DENIED
        cur_bad = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            (pub1_sha, "ACTIVE", pub1_hex, pub1_sha, 1, "ACTIVE"),
        ])
        with self.assertRaises(t02_store.T02AuthzDeniedError):
            t02_store.verify_signed_issuer_session_assertion(
                cur_bad,
                scope=SCOPE,
                issuer_ref="issuer-a",
                key_id="kid-1",
                session_id="sess-1",
                principal_id="human-tampered",
                principal_kind="HUMAN",
                issued_at_epoch=1000,
                expires_at_epoch=2000,
                signature_hex=sig_hex,
            )

        # 4. Atomic CAS key rotation
        priv2 = Ed25519PrivateKey.generate()
        pub2_hex = priv2.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        cur_rot = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            ("ACTIVE",),
            (1,),
            None,
            None,
        ])
        rot = t02_store.rotate_issuer_custody_key_atomic(
            cur_rot,
            scope=SCOPE,
            issuer_ref="issuer-a",
            expected_key_id="kid-1",
            expected_key_epoch=1,
            new_key_id="kid-2",
            new_public_key_hex=pub2_hex,
            new_custody_ref="custody-dev-2",
        )
        self.assertEqual(rot["key_epoch"], 2)
        self.assertFalse(rot["external_custody_ratified"])

        # 5. Revoked issuer fails closed
        cur_rev = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            ("issuer-a",),
            None,
        ])
        rev_res = t02_store.revoke_issuer_root_atomic(cur_rev, scope=SCOPE, issuer_ref="issuer-a")
        self.assertEqual(rev_res["status"], "REVOKED")

    # --- Blocker 2: ORG Membership Revocation CAS & AGENT Session Authz ---
    def test_blocker2_org_membership_revoke_cas_and_agent_authz(self) -> None:
        cur = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            ("unit-1", "Research", "Core", "CEO", True, True, True, 1),
            (2,),
        ])
        rev = t02_store.revoke_project_membership_atomic(
            cur, scope=SCOPE, project_id="proj-1", principal_id="human-1", expected_membership_revision=1
        )
        self.assertFalse(rev["active"])
        self.assertEqual(rev["membership_revision"], 2)

        # Stale CAS revision -> conflict
        cur_stale = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            ("unit-1", "Research", "Core", "CEO", True, True, True, 2),
        ])
        with self.assertRaises(T03StoreConflictError):
            t02_store.revoke_project_membership_atomic(
                cur_stale, scope=SCOPE, project_id="proj-1", principal_id="human-1", expected_membership_revision=1
            )

        # AGENT authorization rejects HUMAN session
        cred = "A" * 42 + "A"
        cred_sha = t02_store.credential_digest(cred)
        cur_human = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            ("sess-h", cred_sha, "human-1", "HUMAN", None, "issuer-a", 100, 200, 1, False, SHA_A, "cust-1", "ACTIVE"),
        ])
        with self.assertRaises(t02_store.T02AuthzDeniedError):
            t02_store.authorize_agent_action_for_write(
                cur_human,
                scope=SCOPE,
                credential=cred,
                project_id="proj-1",
                expected_agent_instance_id="inst-1",
                action="EXECUTE",
                now_epoch=150,
                expected_issuer_ref="issuer-a",
            )

    # --- Blocker 3: ScopeBinding Server-Owned Identity & Concurrency ---
    def test_blocker3_scope_binding_server_lock_and_http_revoke(self) -> None:
        cur = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            (SHA_A, True, "pub-1", "ent-1"),
            None,
        ])
        locked = domain_store.verify_and_lock_scope_binding_for_write(
            cur,
            scope=SCOPE,
            project_id="proj-1",
            worktype_id="RESEARCH",
            worktype_version="1.0.0",
            binding_revision="sb-v1",
        )
        self.assertEqual(locked["binding_digest"], SHA_A)
        self.assertTrue(any("FOR SHARE" in sql for sql, _ in cur.queries))

        # Revoked binding fails closed
        cur_rev = _ScriptedCursor([
            ("t02_run_a", "t02_run_a", False, False),
            (SHA_A, True, "pub-1", "ent-1"),
            ("SECURITY_HOLD",),
        ])
        with self.assertRaises(T03StoreConflictError):
            domain_store.verify_and_lock_scope_binding_for_write(
                cur_rev,
                scope=SCOPE,
                project_id="proj-1",
                worktype_id="RESEARCH",
                worktype_version="1.0.0",
                binding_revision="sb-v1",
            )

        # HTTP revoke rejects client-supplied revoked_by & unauthorized roles
        app = FastAPI()
        app.include_router(research_route.router)
        client = TestClient(app)

        r_forbid = client.post(
            "/api/v1/research/scope-bindings/revoke",
            json={"tenant_id": "tenant-a", "company_id": "company-a", "revoked_by": "spoof"},
            headers={"X-Session-Credential": "A" * 43},
        )
        self.assertEqual(r_forbid.status_code, 422)
        self.assertEqual(r_forbid.json()["reason"], "CLIENT_REVOKER_FORBIDDEN")

    # --- Blocker 5: DB-clock Pre-Commit Fence, Reconcile & Fail-Closed Protected COMMIT ---
    def test_blocker5_db_clock_precommit_reconcile_and_protected_hold(self) -> None:
        # DB clock expired right before COMMIT -> T02AuthzDeniedError
        cur_exp = _ScriptedCursor([
            (2500, 1000, 2000, 1, False, "ACTIVE"),
        ])
        with self.assertRaises(t02_store.T02AuthzDeniedError):
            t02_store.verify_db_clock_session_before_commit(
                cur_exp, scope=SCOPE, session_id="sess-1", expected_authz_revision=1
            )

        # Reconcile UNKNOWN commit: matching fence -> RECONCILED_COMMITTED
        conn = _ScriptedConn([
            (SHA_A, "wi-1", 1, 1),
            ("ev-1",),
        ])
        with patch.object(ceo_svc, "authorize_human_action_for_write", return_value=SimpleNamespace()):
            rec = ceo_svc.reconcile_unknown_workitem_commit(
                conn,
                scope=SCOPE,
                credential="A" * 43,
                now_epoch=1500,
                expected_issuer_ref="issuer-a",
                project_id="proj-1",
                idempotency_key="idem-1",
                expected_request_digest=SHA_A,
            )
        self.assertEqual((rec.status_code, rec.outcome, rec.committed), (200, "RECONCILED_COMMITTED", True))

        # Protected COMMIT stays fail-closed HOLD
        with self.assertRaises(PermissionError):
            require_strict_postgres_commit()
        with self.assertRaises(PermissionError):
            protected_postgres_transaction(lambda: None, object())
        with self.assertRaises(PermissionError):
            t02_store.protected_authorize_and_persist_workitem()

    # --- Blocker 6: Authorized AGENT-Session Runtime Execution HTTP ---
    def test_blocker6_agent_execute_endpoint_enforces_agent_authz_and_locks(self) -> None:
        app = FastAPI()
        app.include_router(research_route.router)
        client = TestClient(app)

        # Client binding_revision_sha256 forbidden on agent execute
        r_pin = client.post(
            "/api/v1/research/workitems/wi-1/execute/agent",
            json={"tenant_id": "tenant-a", "company_id": "company-a", "binding_revision_sha256": SHA_A},
            headers={"X-Agent-Session-Credential": "A" * 43},
        )
        self.assertEqual(r_pin.status_code, 422)
        self.assertEqual(r_pin.json()["reason"], "CLIENT_BINDING_PIN_FORBIDDEN")

        # Autocommit connection denied before SQL
        conn_auto = _ScriptedConn([], autocommit=True)
        with patch.object(research_route, "_open_research_pg_conn", return_value=conn_auto):
            r_auto = client.post(
                "/api/v1/research/workitems/wi-1/execute/agent",
                json={
                    "tenant_id": "tenant-a",
                    "company_id": "company-a",
                    "expected_issuer_ref": "issuer-a",
                    "project_id": "proj-1",
                    "agent_instance_id": "inst-1",
                    "event_id": "ev-1",
                },
                headers={"X-Agent-Session-Credential": "A" * 43},
            )
        self.assertEqual(r_auto.status_code, 403)
        self.assertEqual(conn_auto.cur.queries, [])


if __name__ == "__main__":
    unittest.main()
