"""Unit & fail-closed security tests for T02 (IAM/ORG) and T05 (CEO POST + same-ID GET)."""
from __future__ import annotations

import base64
import unittest

from app.api.ceo_workitem_service import (
    CommitInterruptedError,
    ceo_get_workitem_same_id,
    ceo_post_workitem,
)
from app.core.iam_session import credential_digest
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    T02StoreError,
    authorize_and_persist_workitem_atomic,
    authorize_human_action_for_write,
    compute_org_membership_digest,
    grant_project_membership,
    issue_server_session,
    protected_authorize_and_persist_workitem,
    register_issuer_root,
    revoke_session_atomic,
    upsert_org_unit,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03IdempotencyConflictError,
    T03Scope,
    T03StoreConflictError,
    T03WorkItemPersistCommand,
)

SHA_A = "sha256:" + "a" * 64
SHA_B = "sha256:" + "b" * 64
SHA_C = "sha256:" + "c" * 64
VALID_CRED = base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii").rstrip("=")
OTHER_CRED = base64.urlsafe_b64encode(b"fedcba9876543210fedcba9876543210").decode("ascii").rstrip("=")


class _FakeT02T05Cursor:
    """In-memory cursor modeling RLS context, FOR SHARE locks, T02 IAM/ORG, and T03 WorkItem tables."""

    def __init__(self, *, rls_user: str = "t02_run_a", is_super: bool = False, bypass_rls: bool = False) -> None:
        self.rls_user = rls_user
        self.is_super = is_super
        self.bypass_rls = bypass_rls
        self.queries: list[str] = []
        self._result: tuple | None = None
        self.issuers: dict[tuple, dict] = {}
        self.sessions: dict[tuple, dict] = {}
        self.revocations: set[tuple] = set()
        self.units: dict[tuple, dict] = {}
        self.memberships: dict[tuple, dict] = {}
        self.projects: dict[tuple, dict] = {
            ("t1", "c1", "d0", "proj-1"): {"current_revision": 1, "status": "ACTIVE"},
        }
        self.bindings: dict[tuple, dict] = {
            ("t1", "c1", "d0", "proj-1", "RESEARCH", "1.0.0"): {
                "binding_revision": "sb-v1",
                "publish_ref": "pub-1",
                "entitlement_ref": "ent-1",
                "active": True,
            },
        }
        self.fences: dict[tuple, dict] = {}
        self.workitems: dict[tuple, dict] = {}
        self.events: list[dict] = []
        self.outbox: list[dict] = []
        self.closed = False

    def execute(self, sql: str, params: tuple = ()) -> None:
        self.queries.append(sql)
        self._result = None

        if "FROM pg_catalog.pg_roles" in sql:
            self._result = (self.rls_user, self.rls_user, self.is_super, self.bypass_rls)
            return

        if "INSERT INTO t02_iam_org_candidate.issuer_roots" in sql:
            t, c, e, iref, rdig, cref, st = params
            self.issuers[(t, c, e, iref)] = {"root_digest": rdig, "custody_ref": cref, "status": st}
            return

        if "INSERT INTO t02_iam_org_candidate.iam_sessions" in sql:
            t, c, e, sid, csha, pid, pkind, aid, iref, issued, exp = params
            self.sessions[(t, c, e, sid)] = {
                "session_id": sid,
                "credential_sha256": csha,
                "principal_id": pid,
                "principal_kind": pkind,
                "agent_instance_id": aid,
                "issuer_ref": iref,
                "issued_at_epoch": issued,
                "expires_at_epoch": exp,
                "authz_revision": 1,
                "revoked": False,
            }
            return

        if "UPDATE t02_iam_org_candidate.iam_sessions" in sql:
            t, c, e, sid, exp_rev = params
            row = self.sessions.get((t, c, e, sid))
            if row and row["authz_revision"] == exp_rev and not row["revoked"]:
                row["revoked"] = True
                row["authz_revision"] += 1
                self._result = (row["authz_revision"],)
            return

        if "INSERT INTO t02_iam_org_candidate.iam_revocations" in sql:
            t, c, e, _seq, sid, _reason, _ts = params
            self.revocations.add((t, c, e, sid))
            return

        if "INSERT INTO t02_iam_org_candidate.org_units" in sql:
            t, c, e, uid, dept, team, st = params
            key = (t, c, e, uid)
            rev = self.units[key]["unit_revision"] + 1 if key in self.units else 1
            self.units[key] = {"department_name": dept, "team_name": team, "unit_revision": rev, "status": st}
            self._result = (rev,)
            return

        if "SELECT department_name, team_name, status FROM t02_iam_org_candidate.org_units" in sql:
            row = self.units.get(params)
            if row:
                self._result = (row["department_name"], row["team_name"], row["status"])
            return

        if "SELECT membership_revision FROM t02_iam_org_candidate.org_memberships" in sql:
            row = self.memberships.get(params)
            if row:
                self._result = (row["membership_revision"],)
            return

        if "INSERT INTO t02_iam_org_candidate.org_memberships" in sql:
            t, c, e, pid, pr, uid, role, can_c, can_r, act, rev, dig = params
            hook = getattr(self, "before_membership_insert", None)
            if hook is not None:
                self.before_membership_insert = None
                hook()
                self._result = None
            key = (t, c, e, pid, pr)
            current = self.memberships.get(key)
            if "RETURNING membership_revision" in sql and current is not None:
                if current["membership_revision"] != rev - 1:
                    return
            self.memberships[key] = {
                "unit_id": uid,
                "role_name": role,
                "can_create_workitem": can_c,
                "can_read_workitem": can_r,
                "active": act,
                "membership_revision": rev,
                "membership_digest": dig,
            }
            if "RETURNING membership_revision" in sql:
                self._result = (rev,)
            return

        if "FROM t02_iam_org_candidate.iam_sessions s" in sql:
            t, c, e, csha = params
            for (st, sc, se, _sid), srow in self.sessions.items():
                if (st, sc, se) == (t, c, e) and srow["credential_sha256"] == csha:
                    irow = self.issuers.get((t, c, e, srow["issuer_ref"]))
                    if irow:
                        self._result = (
                            srow["session_id"], srow["credential_sha256"], srow["principal_id"],
                            srow["principal_kind"], srow["agent_instance_id"], srow["issuer_ref"],
                            srow["issued_at_epoch"], srow["expires_at_epoch"], srow["authz_revision"],
                            srow["revoked"], irow["root_digest"], irow["custody_ref"], irow["status"],
                        )
                    break
            return

        if "FROM t02_iam_org_candidate.iam_revocations" in sql:
            if params in self.revocations:
                self._result = (1,)
            return

        if "FROM t02_iam_org_candidate.org_memberships m" in sql:
            t, c, e, pid, pr = params
            mrow = self.memberships.get((t, c, e, pid, pr))
            if mrow:
                urow = self.units.get((t, c, e, mrow["unit_id"]))
                if urow:
                    self._result = (
                        mrow["unit_id"], urow["department_name"], urow["team_name"], urow["status"],
                        mrow["role_name"], mrow["can_create_workitem"], mrow["can_read_workitem"],
                        mrow["active"], mrow["membership_revision"], mrow["membership_digest"],
                    )
            return

        # T03 store queries
        if "FROM t03_a1_candidate.workitem_fences" in sql:
            row = self.fences.get(params)
            if row:
                self._result = (row["request_digest"], row["fence_digest"], row["workitem_id"])
            return

        if "SELECT current_revision, status FROM t03_a1_candidate.project_heads" in sql:
            row = self.projects.get(params)
            if row:
                self._result = (row["current_revision"], row["status"])
            return

        if "FROM t03_a1_candidate.worktype_scope_bindings" in sql:
            row = self.bindings.get(params)
            if row and row["active"]:
                self._result = (row["binding_revision"], row["publish_ref"], row["entitlement_ref"])
            return

        if "INSERT INTO t03_a1_candidate.workitem_heads" in sql:
            t, c, e, pid, wid, prev_no, _prev_ref, wtid, wtver, brev, *_rest = params
            self.workitems[(t, c, e, pid, wid)] = {
                "workitem_id": wid,
                "project_id": pid,
                "project_revision_no": prev_no,
                "worktype_id": wtid,
                "worktype_version": wtver,
                "binding_revision": brev,
                "requester_principal_id": params[22],
                "version": 1,
            }
            return

        if "INSERT INTO t03_a1_candidate.workitem_events" in sql:
            self.events.append({"key": params[:5], "event_id": params[5], "payload_digest": params[7]})
            return

        if "INSERT INTO t03_a1_candidate.workitem_outbox" in sql:
            self.outbox.append({"key": params[:5], "dispatched": False})
            return

        if "INSERT INTO t03_a1_candidate.workitem_fences" in sql:
            t, c, e, _pid, ikey, rdig, fdig, wid = params
            self.fences[(t, c, e, ikey)] = {
                "workitem_id": wid,
                "request_digest": rdig,
                "fence_digest": fdig,
            }
            return

        if "SELECT version FROM t03_a1_candidate.workitem_heads" in sql:
            wrow = self.workitems.get(params)
            if wrow:
                self._result = (wrow["version"],)
            return

        if "SELECT event_id, payload_digest FROM t03_a1_candidate.workitem_events" in sql:
            for ev in reversed(self.events):
                if ev["key"] == params:
                    self._result = (ev["event_id"], ev["payload_digest"])
                    break
            return

        if "SELECT event_id FROM t03_a1_candidate.workitem_events" in sql:
            for ev in reversed(self.events):
                if ev["key"] == params:
                    self._result = (ev["event_id"],)
                    break
            return

        if "SELECT dispatched FROM t03_a1_candidate.workitem_outbox" in sql:
            for ob in reversed(self.outbox):
                if ob["key"] == params:
                    self._result = (ob["dispatched"],)
                    break
            return

        if "FROM t03_a1_candidate.workitem_heads w" in sql:
            wrow = self.workitems.get(params)
            if wrow:
                t, c, e, pid, _wid = params
                prow = self.projects[(t, c, e, pid)]
                self._result = (
                    wrow["workitem_id"], wrow["project_id"], wrow["project_revision_no"],
                    prow["current_revision"], wrow["worktype_id"], wrow["worktype_version"],
                    wrow["binding_revision"], wrow["requester_principal_id"],
                )
            return

    def fetchone(self) -> tuple | None:
        return self._result

    def close(self) -> None:
        self.closed = True


class _FakeConn:
    def __init__(self, cur: _FakeT02T05Cursor, *, fail_commit: bool = False) -> None:
        self.cur = cur
        self.autocommit = False
        self.fail_commit = fail_commit
        self.committed = 0
        self.rolled_back = 0

    def cursor(self) -> _FakeT02T05Cursor:
        return self.cur

    def commit(self) -> None:
        if self.fail_commit:
            raise CommitInterruptedError("transport reset during commit")
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1


class TestPostgresT02T05IamOrgCeo(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = T03Scope("t1", "c1", "d0")
        self.cur = _FakeT02T05Cursor()
        register_issuer_root(
            self.cur,
            scope=self.scope,
            issuer_ref="issuer-main",
            root_digest=SHA_A,
            custody_ref="custody-hsm-1",
        )
        issue_server_session(
            self.cur,
            scope=self.scope,
            session_id="sess-human-1",
            credential=VALID_CRED,
            principal_id="human-ceo-1",
            principal_kind="HUMAN",
            agent_instance_id=None,
            issuer_ref="issuer-main",
            issued_at_epoch=1000,
            expires_at_epoch=2000,
        )
        upsert_org_unit(
            self.cur,
            scope=self.scope,
            unit_id="unit-exec",
            department_name="Executive",
            team_name="Leadership",
        )
        self.mem = grant_project_membership(
            self.cur,
            scope=self.scope,
            project_id="proj-1",
            principal_id="human-ceo-1",
            unit_id="unit-exec",
            role_name="CEO",
            can_create_workitem=True,
            can_read_workitem=True,
        )

    def _make_cmd(self, *, workitem_id: str = "wi-1", idempotency_key: str = "ikey-1", request_digest: str = SHA_B) -> T03WorkItemPersistCommand:
        return T03WorkItemPersistCommand(
            scope=self.scope,
            project_id="proj-1",
            workitem_id=workitem_id,
            project_revision_no=1,
            project_revision_ref="project-v1",
            worktype_id="RESEARCH",
            worktype_version="1.0.0",
            binding_revision="sb-v1",
            publish_ref="pub-1",
            entitlement_ref="ent-1",
            issuer_ref="issuer-main",
            authz_revision="authz-v1",
            policy_epoch=1,
            witness_epoch=1,
            plan_ref="plan-1",
            plan_revision=SHA_A,
            workowner_ref="owner-1",
            creation_anchor=SHA_A,
            request_digest=request_digest,
            idempotency_key=idempotency_key,
            requester_principal_id="human-ceo-1",
            iam_session_id="sess-human-1",
            org_membership_digest=self.mem["org_membership_digest"],
            event_id="ev-1",
            event_type="WORKITEM_CREATED",
            payload_digest=SHA_B,
            fence_digest=SHA_C,
            tx_id="tx-1",
            audit_digest=SHA_C,
        )

    def test_e10_03_first_membership_race_cas_preserves_winner(self) -> None:
        def grant(role):
            return grant_project_membership(
                self.cur, scope=self.scope, project_id="proj-race",
                principal_id="human-ceo-1", unit_id="unit-exec", role_name=role,
                can_create_workitem=True, can_read_workitem=True,
            )

        winner = []
        self.cur.before_membership_insert = lambda: winner.append(grant("Reviewer"))
        with self.assertRaisesRegex(T03StoreConflictError, "T02_MEMBERSHIP_REVISION_CAS_CONFLICT"):
            grant("CEO")
        key = ("t1", "c1", "d0", "proj-race", "human-ceo-1")
        self.assertEqual(self.cur.memberships[key]["role_name"], "Reviewer")
        self.assertEqual(self.cur.memberships[key]["membership_revision"], 1)
        self.assertEqual(self.cur.memberships[key]["membership_digest"], winner[0]["org_membership_digest"])
        retry = grant("CEO")
        self.assertEqual(retry["membership_revision"], 2)
        self.assertEqual(self.cur.memberships[key]["membership_digest"], retry["org_membership_digest"])

    def test_e10_06_non_exact_action_uniformly_denied_before_sql(self) -> None:
        class ForgedAction(str):
            def __hash__(self):
                return hash("READ")

            def __eq__(self, other):
                return other == "READ"

        for action in ([], {}, None, ForgedAction("FORGED"), "UNKNOWN"):
            with self.subTest(action=action):
                before = len(self.cur.queries)
                with self.assertRaisesRegex(T02AuthzDeniedError, "T02_AUTHZ_DENIED"):
                    authorize_human_action_for_write(
                        self.cur, scope=self.scope, credential=VALID_CRED,
                        project_id="proj-1", action=action, now_epoch=1500,
                        expected_issuer_ref="issuer-main",
                    )
                self.assertEqual(len(self.cur.queries), before)

    def test_e01_01_to_06_authorized_human_for_share_fence(self) -> None:
        ctx = authorize_human_action_for_write(
            self.cur,
            scope=self.scope,
            credential=VALID_CRED,
            project_id="proj-1",
            action="CREATE",
            now_epoch=1500,
            expected_issuer_ref="issuer-main",
        )
        self.assertEqual(ctx.principal_id, "human-ceo-1")
        self.assertEqual(ctx.authz_revision, "authz-v1")
        self.assertEqual(ctx.department_name, "Executive")
        self.assertEqual(ctx.decision, "HOLD")
        self.assertFalse(ctx.grant_allowed)
        self.assertFalse(ctx.dispatch_allowed)
        self.assertTrue(any("FOR SHARE OF s, i" in q for q in self.cur.queries))
        self.assertTrue(any("FOR SHARE OF m, u" in q for q in self.cur.queries))

    def test_e01_02_agent_session_denied_for_human_action(self) -> None:
        issue_server_session(
            self.cur,
            scope=self.scope,
            session_id="sess-agent-1",
            credential=OTHER_CRED,
            principal_id="agent-worker-1",
            principal_kind="AGENT",
            agent_instance_id="agent-inst-1",
            issuer_ref="issuer-main",
            issued_at_epoch=1000,
            expires_at_epoch=2000,
        )
        with self.assertRaises(T02AuthzDeniedError):
            authorize_human_action_for_write(
                self.cur,
                scope=self.scope,
                credential=OTHER_CRED,
                project_id="proj-1",
                action="CREATE",
                now_epoch=1500,
                expected_issuer_ref="issuer-main",
            )
        with self.assertRaises(T02StoreError):
            issue_server_session(
                self.cur,
                scope=self.scope,
                session_id="sess-bad-human",
                credential=OTHER_CRED,
                principal_id="human-bad",
                principal_kind="HUMAN",
                agent_instance_id="must-be-none",
                issuer_ref="issuer-main",
                issued_at_epoch=1000,
                expires_at_epoch=2000,
            )

    def test_e01_03_04_12_expiry_and_atomic_revocation_fence(self) -> None:
        # Expired session denied
        with self.assertRaises(T02AuthzDeniedError):
            authorize_human_action_for_write(
                self.cur,
                scope=self.scope,
                credential=VALID_CRED,
                project_id="proj-1",
                action="CREATE",
                now_epoch=2000,
                expected_issuer_ref="issuer-main",
            )
        # CAS conflict on wrong expected_authz_revision
        with self.assertRaises(T03StoreConflictError):
            revoke_session_atomic(
                self.cur,
                scope=self.scope,
                session_id="sess-human-1",
                expected_authz_revision=99,
                reason="stolen",
                revoked_at_epoch=1501,
            )
        rev = revoke_session_atomic(
            self.cur,
            scope=self.scope,
            session_id="sess-human-1",
            expected_authz_revision=1,
            reason="operator-revoke",
            revoked_at_epoch=1501,
        )
        self.assertEqual(rev["authz_revision"], 2)
        with self.assertRaises(T02AuthzDeniedError):
            authorize_human_action_for_write(
                self.cur,
                scope=self.scope,
                credential=VALID_CRED,
                project_id="proj-1",
                action="CREATE",
                now_epoch=1502,
                expected_issuer_ref="issuer-main",
            )

    def test_e10_06_uniform_denial_no_existence_leak_and_superuser_rejected(self) -> None:
        # Existing project without membership vs nonexistent project -> identical error code
        with self.assertRaises(T02AuthzDeniedError) as cm_nonexistent:
            authorize_human_action_for_write(
                self.cur,
                scope=self.scope,
                credential=VALID_CRED,
                project_id="proj-does-not-exist",
                action="READ",
                now_epoch=1500,
                expected_issuer_ref="issuer-main",
            )
        self.cur.memberships[("t1", "c1", "d0", "proj-1", "human-ceo-1")]["can_read_workitem"] = False
        with self.assertRaises(T02AuthzDeniedError) as cm_forbidden:
            authorize_human_action_for_write(
                self.cur,
                scope=self.scope,
                credential=VALID_CRED,
                project_id="proj-1",
                action="READ",
                now_epoch=1500,
                expected_issuer_ref="issuer-main",
            )
        self.assertEqual(cm_nonexistent.exception.code, cm_forbidden.exception.code)
        self.assertEqual(cm_nonexistent.exception.code, "T02_AUTHZ_DENIED")

        # Superuser context rejected
        super_cur = _FakeT02T05Cursor(rls_user="postgres", is_super=True)
        with self.assertRaises(T02AuthzDeniedError):
            authorize_human_action_for_write(
                super_cur,
                scope=self.scope,
                credential=VALID_CRED,
                project_id="proj-1",
                action="CREATE",
                now_epoch=1500,
                expected_issuer_ref="issuer-main",
            )

    def test_protected_commit_remains_fail_closed_hold(self) -> None:
        with self.assertRaises(Exception):
            protected_authorize_and_persist_workitem()

    def test_e06_04_and_e06_11_ceo_post_same_id_get_conflict_unknown_freshness(self) -> None:
        conn = _FakeConn(self.cur)
        cmd = self._make_cmd()

        # 1. POST create -> 201 CREATED_HOLD
        post_res = ceo_post_workitem(
            conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1500,
            expected_issuer_ref="issuer-main",
            command=cmd,
        )
        self.assertEqual(post_res.status_code, 201)
        self.assertEqual(post_res.outcome, "CREATED_HOLD")
        self.assertTrue(post_res.committed)
        self.assertEqual(post_res.decision, "HOLD")
        self.assertFalse(post_res.dispatch_allowed)

        # 2. Idempotent replay -> 200 REPLAYED
        replay_res = ceo_post_workitem(
            conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1501,
            expected_issuer_ref="issuer-main",
            command=cmd,
        )
        self.assertEqual(replay_res.status_code, 200)
        self.assertTrue(replay_res.idempotent_replay)

        # 3. Idempotency digest conflict -> 409 CONFLICT
        conflict_cmd = self._make_cmd(workitem_id="wi-conflict", request_digest=SHA_C)
        conflict_res = ceo_post_workitem(
            conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1502,
            expected_issuer_ref="issuer-main",
            command=conflict_cmd,
        )
        self.assertEqual(conflict_res.status_code, 409)
        self.assertEqual(conflict_res.outcome, "CONFLICT")
        self.assertFalse(conflict_res.committed)

        # 4. Same-ID GET -> 200 CURRENT
        get_res = ceo_get_workitem_same_id(
            conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1503,
            expected_issuer_ref="issuer-main",
            project_id="proj-1",
            workitem_id="wi-1",
            expected_project_revision_no=1,
        )
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.workitem_id, "wi-1")
        self.assertEqual(get_res.freshness, "CURRENT")
        self.assertEqual(get_res.latest_event_id, "ev-1")
        self.assertFalse(get_res.outbox_dispatched)

        # 5. Freshness drift (project advanced to rev 2) -> STALE_REVISION
        self.cur.projects[("t1", "c1", "d0", "proj-1")]["current_revision"] = 2
        stale_res = ceo_get_workitem_same_id(
            conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1504,
            expected_issuer_ref="issuer-main",
            project_id="proj-1",
            workitem_id="wi-1",
            expected_project_revision_no=1,
        )
        self.assertEqual(stale_res.status_code, 200)
        self.assertEqual(stale_res.freshness, "STALE_REVISION")
        self.assertEqual(stale_res.current_project_revision_no, 2)

        # 6. Commit interruption -> 503 UNKNOWN (never fake success)
        self.cur.projects[("t1", "c1", "d0", "proj-1")]["current_revision"] = 1
        flaky_conn = _FakeConn(self.cur, fail_commit=True)
        unknown_cmd = self._make_cmd(workitem_id="wi-2", idempotency_key="ikey-2")
        unknown_res = ceo_post_workitem(
            flaky_conn,
            scope=self.scope,
            credential=VALID_CRED,
            now_epoch=1505,
            expected_issuer_ref="issuer-main",
            command=unknown_cmd,
        )
        self.assertEqual(unknown_res.status_code, 503)
        self.assertEqual(unknown_res.outcome, "UNKNOWN")
        self.assertFalse(unknown_res.committed)
        self.assertEqual(unknown_res.decision, "HOLD")


if __name__ == "__main__":
    unittest.main()
