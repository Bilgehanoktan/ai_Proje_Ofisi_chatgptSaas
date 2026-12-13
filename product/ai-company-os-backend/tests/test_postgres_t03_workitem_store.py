"""Unit tests for T03 (E02-01..05) & T04 PostgreSQL physical store bindings."""
from __future__ import annotations

from dataclasses import replace
import unittest

from app.core.transaction.postgres_t03_workitem_store import (
    T03IdempotencyConflictError,
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    T03WorkItemPersistCommand,
    activate_worktype_scope_binding,
    advance_project_revision,
    create_project_head_and_revision,
    persist_workitem_atomic,
    protected_persist_workitem,
    publish_worktype_version,
    verify_t03_rls_context,
)

DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
DIGEST_C = "sha256:" + "c" * 64
DIGEST_D = "sha256:" + "d" * 64
DIGEST_E = "sha256:" + "e" * 64
DIGEST_F = "sha256:" + "f" * 64


class _QueueCursor:
    def __init__(self, fetchone_queue=None):
        self.executed: list[tuple[str, tuple]] = []
        self._queue = list(fetchone_queue or [])

    def execute(self, sql: str, params=()):
        self.executed.append((sql, tuple(params)))

    def fetchone(self):
        return self._queue.pop(0) if self._queue else None


class PostgresT03WorkItemStoreTests(unittest.TestCase):
    def _scope(self) -> T03Scope:
        return T03Scope("ten_a", "cmp_a", "DEV")

    def _cmd(self) -> T03WorkItemPersistCommand:
        return T03WorkItemPersistCommand(
            scope=self._scope(),
            project_id="proj-research-1",
            workitem_id="wi-1234567890ab",
            project_revision_no=1,
            project_revision_ref="project-v1",
            worktype_id="RESEARCH",
            worktype_version="1.0.0",
            binding_revision="sb-rev-1",
            publish_ref="pub-ref-1",
            entitlement_ref="ent-ref-1",
            issuer_ref="issuer-ref-1",
            authz_revision="authz-v1",
            policy_epoch=1,
            witness_epoch=2,
            plan_ref="demo-plan-research",
            plan_revision=DIGEST_A,
            workowner_ref="owner-ref-1",
            creation_anchor=DIGEST_B,
            request_digest=DIGEST_C,
            idempotency_key="idem-001",
            requester_principal_id="person-1",
            iam_session_id="sess-1",
            org_membership_digest=DIGEST_D,
            event_id="evt-001",
            event_type="WORKITEM_CREATED",
            payload_digest=DIGEST_E,
            fence_digest=DIGEST_F,
            tx_id="tx-001",
            audit_digest=DIGEST_A,
        )

    def test_e02_01_project_create_and_cas_revision_advance(self) -> None:
        cur = _QueueCursor()
        res = create_project_head_and_revision(
            cur,
            scope=self._scope(),
            project_id="proj-research-1",
            revision_ref="project-v1",
            content_digest=DIGEST_A,
            owner_principal_id="person-1",
            workowner_ref="owner-ref-1",
        )
        self.assertEqual(res["current_revision"], 1)
        self.assertEqual(len(cur.executed), 2)
        self.assertIn("project_heads", cur.executed[0][0])
        self.assertIn("project_revisions", cur.executed[1][0])

        ok_cur = _QueueCursor(fetchone_queue=[(2, 2)])
        adv = advance_project_revision(
            ok_cur,
            scope=self._scope(),
            project_id="proj-research-1",
            expected_revision_no=1,
            new_revision_ref="project-v2",
            content_digest=DIGEST_B,
            author_principal_id="person-1",
        )
        self.assertEqual(adv["current_revision"], 2)
        self.assertEqual(adv["version"], 2)

        conflict_cur = _QueueCursor(fetchone_queue=[None])
        with self.assertRaisesRegex(T03StoreConflictError, "T03_PROJECT_REVISION_CAS_CONFLICT"):
            advance_project_revision(
                conflict_cur,
                scope=self._scope(),
                project_id="proj-research-1",
                expected_revision_no=1,
                new_revision_ref="project-v2",
                content_digest=DIGEST_B,
                author_principal_id="person-1",
            )

    def test_e02_02_worktype_publish_and_scope_binding_activation(self) -> None:
        cur = _QueueCursor()
        pub = publish_worktype_version(
            cur,
            worktype_id="RESEARCH",
            worktype_version="1.0.0",
            plan_digest=DIGEST_A,
            content_digest=DIGEST_B,
            provenance_digest=DIGEST_C,
            publish_ref="pub-ref-1",
            publication_owner_id="owner-1",
        )
        self.assertEqual(pub["status"], "PUBLISHED")
        self.assertIn("worktype_versions", cur.executed[0][0])

        act = activate_worktype_scope_binding(
            cur,
            scope=self._scope(),
            project_id="proj-research-1",
            worktype_id="RESEARCH",
            worktype_version="1.0.0",
            content_digest=DIGEST_B,
            binding_revision="sb-rev-2",
            binding_digest=DIGEST_D,
            publish_ref="pub-ref-1",
            entitlement_ref="ent-ref-1",
            bound_by="admin-1",
            activation_ref="act-ref-2",
        )
        self.assertTrue(act["active"])
        self.assertIn("SET active = FALSE", cur.executed[1][0])
        self.assertIn("INSERT INTO t03_a1_candidate.worktype_scope_bindings", cur.executed[2][0])

    def test_e02_03_04_persist_workitem_atomic_replay_and_conflict(self) -> None:
        cmd = self._cmd()
        rls_ok = ("t03_run_a", "t03_run_a", False, False)
        # Fresh write: rls_ok, fence=None, project=(1, ACTIVE), binding matches
        cur = _QueueCursor(fetchone_queue=[rls_ok, None, (1, "ACTIVE"), ("sb-rev-1", "pub-ref-1", "ent-ref-1")])
        receipt = persist_workitem_atomic(cur, cmd)
        self.assertFalse(receipt.idempotent_replay)
        self.assertEqual(receipt.decision, "HOLD")
        self.assertFalse(receipt.dispatch_allowed)
        self.assertFalse(receipt.protected_commit_ratified)
        # 1 RLS SELECT + 3 SELECT checks (2 with FOR SHARE) + 5 atomic INSERTs
        self.assertEqual(len(cur.executed), 9)
        self.assertIn("FOR SHARE", cur.executed[2][0])
        self.assertIn("FOR SHARE", cur.executed[3][0])
        self.assertIn("workitem_outbox", cur.executed[6][0])
        self.assertIn("FALSE", cur.executed[6][0])

        # Idempotent replay returns persisted event_id and version from DB (not caller cmd)
        replay_cur = _QueueCursor(
            fetchone_queue=[
                rls_ok,
                (cmd.request_digest, cmd.fence_digest, cmd.workitem_id),
                (3,),
                ("evt-persisted-orig", cmd.payload_digest),
            ]
        )
        replay = persist_workitem_atomic(replay_cur, replace(cmd, event_id="evt-caller-new"))
        self.assertTrue(replay.idempotent_replay)
        self.assertEqual(replay.event_id, "evt-persisted-orig")
        self.assertEqual(replay.version, 3)

        # Replay with tampered event payload_digest rejected
        bad_evt_cur = _QueueCursor(
            fetchone_queue=[
                rls_ok,
                (cmd.request_digest, cmd.fence_digest, cmd.workitem_id),
                (1,),
                ("evt-persisted-orig", DIGEST_A),
            ]
        )
        with self.assertRaisesRegex(T03IdempotencyConflictError, "T03_IDEMPOTENCY_EVENT_DIGEST_CONFLICT"):
            persist_workitem_atomic(bad_evt_cur, cmd)

        # Conflict: same idempotency_key with different request_digest
        conflict_cur = _QueueCursor(fetchone_queue=[rls_ok, (DIGEST_A, cmd.fence_digest, cmd.workitem_id)])
        with self.assertRaisesRegex(T03IdempotencyConflictError, "T03_IDEMPOTENCY_DIGEST_CONFLICT"):
            persist_workitem_atomic(conflict_cur, cmd)

        # Stale project revision rejected
        stale_cur = _QueueCursor(fetchone_queue=[rls_ok, None, (2, "ACTIVE")])
        with self.assertRaisesRegex(T03StoreConflictError, "T03_PROJECT_HEAD_REVISION_OR_STATUS_HOLD"):
            persist_workitem_atomic(stale_cur, cmd)

        # Mismatched active ScopeBinding rejected
        bad_bind_cur = _QueueCursor(fetchone_queue=[rls_ok, None, (1, "ACTIVE"), ("sb-rev-99", "pub-ref-1", "ent-ref-1")])
        with self.assertRaisesRegex(T03StoreConflictError, "T03_ACTIVE_SCOPE_BINDING_MISMATCH_HOLD"):
            persist_workitem_atomic(bad_bind_cur, cmd)

        # Superuser RLS context denied at entry before any fence/write query
        super_cur = _QueueCursor(fetchone_queue=[("postgres", "postgres", True, True)])
        with self.assertRaisesRegex(T03StoreError, "T03_RLS_NON_SUPERUSER_DIRECT_LOGIN_REQUIRED"):
            persist_workitem_atomic(super_cur, cmd)
        self.assertEqual(len(super_cur.executed), 1)

    def test_pipeline_persist_hook_commits_on_success_and_rolls_back_on_partial_write(self) -> None:
        from app.core.transaction.postgres_t03_workitem_store import build_t03_pipeline_persist_hook

        cmd = self._cmd()
        rls_ok = ("t03_run_a", "t03_run_a", False, False)

        class _TxConn:
            def __init__(self, cur):
                self.autocommit = False
                self._cur = cur
                self.log: list[str] = []

            def cursor(self):
                class _Ctx:
                    def __enter__(_s):
                        return self._cur

                    def __exit__(_s, *a):
                        return False

                return _Ctx()

            def commit(self):
                self.log.append("commit")

            def rollback(self):
                self.log.append("rollback")

            def close(self):
                self.log.append("close")

        ok_conn = _TxConn(_QueueCursor(fetchone_queue=[rls_ok, None, (1, "ACTIVE"), ("sb-rev-1", "pub-ref-1", "ent-ref-1")]))
        hook = build_t03_pipeline_persist_hook(lambda: ok_conn, command_builder=lambda _p: cmd)
        out = hook({"workitem_id": cmd.workitem_id})
        self.assertEqual(out["workitem_id"], cmd.workitem_id)
        self.assertEqual(out["decision"], "HOLD")
        self.assertFalse(out["dispatch_allowed"])
        self.assertEqual(ok_conn.log, ["commit", "close"])

        # Partial write failure during INSERT must rollback and close
        class _FailOnInsertCursor(_QueueCursor):
            def execute(self, sql: str, params=()):
                super().execute(sql, params)
                if "INSERT INTO t03_a1_candidate.workitem_outbox" in sql:
                    raise RuntimeError("SIMULATED_PARTIAL_WRITE_FAILURE")

        fail_conn = _TxConn(_FailOnInsertCursor(fetchone_queue=[rls_ok, None, (1, "ACTIVE"), ("sb-rev-1", "pub-ref-1", "ent-ref-1")]))
        fail_hook = build_t03_pipeline_persist_hook(lambda: fail_conn, command_builder=lambda _p: cmd)
        with self.assertRaisesRegex(RuntimeError, "SIMULATED_PARTIAL_WRITE_FAILURE"):
            fail_hook({"workitem_id": cmd.workitem_id})
        self.assertEqual(fail_conn.log, ["rollback", "close"])

    def test_e02_05_rls_context_and_t04_protected_commit_fail_closed(self) -> None:
        ok_cur = _QueueCursor(fetchone_queue=[("t03_run_a", "t03_run_a", False, False)])
        ctx = verify_t03_rls_context(ok_cur)
        self.assertEqual(ctx["current_user"], "t03_run_a")

        super_cur = _QueueCursor(fetchone_queue=[("postgres", "postgres", True, True)])
        with self.assertRaisesRegex(T03StoreError, "T03_RLS_NON_SUPERUSER_DIRECT_LOGIN_REQUIRED"):
            verify_t03_rls_context(super_cur)

        mismatch_cur = _QueueCursor(fetchone_queue=[("t03_run_a", "t03_run_b", False, False)])
        with self.assertRaisesRegex(T03StoreError, "T03_RLS_NON_SUPERUSER_DIRECT_LOGIN_REQUIRED"):
            verify_t03_rls_context(mismatch_cur)

        def forbidden_connect():
            self.fail("protected_persist_workitem must deny before connect()")

        with self.assertRaisesRegex(PermissionError, "T1_STRICT_COMMIT_EXPIRY_UNPROVEN_HOLD"):
            protected_persist_workitem(forbidden_connect, self._cmd())

        with self.assertRaisesRegex(T03StoreError, "T03_CMD_REQUEST_DIGEST_INVALID"):
            replace(self._cmd(), request_digest="not-a-sha256")


if __name__ == "__main__":
    unittest.main(verbosity=2)
