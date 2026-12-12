"""Unit tests for server-side ScopeBinding and WorkItem HEAD/EVENT PostgreSQL readback readers.

Verifies fail-closed HOLD semantics, isolated DEV context guards, current-revision enforcement,
active ScopeBinding enforcement, persistent event/outbox matching, and pipeline wiring via
workitem_pipeline.run_connected_workitem_pipeline(authority_readback_provider=...).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import tempfile
import unittest

from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionRecord, credential_digest
from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.postgres_scope_binding_reader import (
    ScopeBindingReadbackError,
    read_scope_binding_snapshot,
)
from app.core.orchestrator.workitem_pipeline import run_connected_workitem_pipeline
from app.core.transaction.postgres_workitem_readback import (
    WorkItemReadbackContext,
    WorkItemReadbackError,
    build_postgres_authority_readback_provider,
    read_workitem_authority_snapshot,
)


def _sha256_prefixed(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


class _FakeInfo:
    def __init__(self, transaction_status: int = 0):
        self.transaction_status = transaction_status


class _FakeCursor:
    def __init__(self, conn: "_FakeConnection"):
        self._conn = conn
        self._rows: list[tuple] = []
        self._idx = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=None):
        self._conn.executed.append((sql, params))
        self._idx = 0
        if sql.startswith("SET "):
            self._rows = []
            return
        if "pg_catalog.pg_roles" in sql:
            self._rows = [self._conn.context_row]
            return
        if "SELECT pg_backend_pid()" in sql:
            self._rows = [(self._conn.backend_pid,)]
            return
        if "t03_a1_candidate.project_heads" in sql:
            row = self._conn.tables.get("project_current_rev")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.worktype_versions" in sql:
            row = self._conn.tables.get("worktype_versions")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.worktype_scope_bindings" in sql:
            row = self._conn.tables.get("worktype_scope_bindings")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.workitem_heads" in sql:
            row = self._conn.tables.get("workitem_heads")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.workitem_events" in sql:
            row = self._conn.tables.get("workitem_events")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.workitem_outbox" in sql:
            row = self._conn.tables.get("workitem_outbox")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.workitem_fences" in sql:
            row = self._conn.tables.get("workitem_fences")
            self._rows = [row] if row is not None else []
            return
        if "t03_a1_candidate.workitem_audit" in sql:
            row = self._conn.tables.get("workitem_audit")
            self._rows = [row] if row is not None else []
            return
        raise AssertionError(f"Unexpected SQL: {sql}")

    def fetchone(self):
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row


class _FakeConnection:
    def __init__(
        self,
        tables: dict[str, tuple | None],
        *,
        context_row=("aicos_d0_unit", "repeatable read", "on", False, False),
        autocommit: bool = False,
        transaction_status: int = 0,
        backend_pid: int = 4242,
    ):
        self.tables = tables
        self.context_row = context_row
        self.autocommit = autocommit
        self.info = _FakeInfo(transaction_status)
        self.backend_pid = backend_pid
        self.executed: list[tuple[str, object]] = []
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return _FakeCursor(self)

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class PostgresWorkItemReadbackUnitTests(unittest.TestCase):
    def setUp(self):
        fixtures = Path(__file__).resolve().parents[1] / "fixtures"
        self.plan = json.loads((fixtures / "core.preview.json").read_text(encoding="utf-8"))["plan"]
        self.revision = canonical_plan(self.plan)["revision"]
        self.pub_pkg = (fixtures / "research.worktype.publication_candidate.json").read_bytes()
        pub_doc = json.loads(self.pub_pkg.decode("utf-8"))
        self.wt_content_digest = "sha256:" + pub_doc["content_digest"]
        self.wt_provenance_digest = "sha256:" + pub_doc["provenance_digest"]
        self.secret = secrets.token_urlsafe(32)
        rec = SessionRecord(
            "demo-session",
            credential_digest(self.secret),
            "demo-person",
            "HUMAN",
            D0_SCOPE,
            None,
            100,
            200,
        )
        self.resolver = D0SessionResolver((rec,), clock=lambda: 150)
        self.body = json.dumps(
            {
                "worktype": "RESEARCH",
                "project_ref": "demo-research-project",
                "plan_ref": self.plan["id"],
                "expected_plan_revision": self.revision,
            }
        ).encode("utf-8")
        self.idem_key = "req-unit-rb-001"
        self.creation_anchor = _sha256_prefixed(
            f"{D0_SCOPE[0]}:{D0_SCOPE[1]}:{D0_SCOPE[2]}:demo-research-project:"
            f"{self.revision}:{self.idem_key}:demo-person"
        )
        self.workitem_id = f"wi-{self.creation_anchor[7:19]}"
        self.event_id = f"ev-{self.workitem_id}-1"
        self.tx_id = f"tx-{self.workitem_id}-1"
        self.req_digest = _sha256_prefixed(f"req:{self.workitem_id}")
        self.event_digest = _sha256_prefixed(f"ev:{self.event_id}")

    def _mem_builder(self, agent_scope):
        from hashlib import sha256
        from app.core.agent_runtime.lifecycle import ClockSample, LeaseObservation, RunObservation, RunState
        from app.engines.knowledge_engine.provenance import ClaimSpan, SourceVersion
        from app.engines.memory_engine.retrieval import Node, TombstoneView
        from app.engines.memory_engine.runtime_binding import MemoryAclEntry, MemoryAclView
        from app.engines.memory_engine.snapshot_store import Snapshot

        run = RunObservation(agent_scope, RunState.RUNNING, 3, 1)
        lease = LeaseObservation(agent_scope, "lease", "grant", 1, 1, 1, 2, 4, 100, 80)
        clock = ClockSample(85, 2, 4, 10)
        raw = "açık kaynak".encode("utf-8")
        source = SourceVersion(agent_scope, "source", "v1", sha256(raw).hexdigest())
        span = ClaimSpan(source, 1, 3, sha256(raw[1:3]).hexdigest())
        nodes = (
            Node(agent_scope, "source", "v1", source.raw_digest, ()),
            Node(agent_scope, "cache", "v2", "b" * 64, ("source",)),
            Node(agent_scope, "other", "v1", "c" * 64, ()),
        )
        view = TombstoneView(agent_scope, 5, 9, (), True)
        entries = tuple(MemoryAclEntry(n.node_id, n.revision, n.digest, "ALLOW_READ") for n in nodes[:2])
        acl = MemoryAclView(agent_scope, 3, 1, 2, 4, 5, 9, 7, True, entries)
        snap = Snapshot(run, nodes, "cache", view, acl, source, span, raw)
        return snap, run, lease, clock

    def _valid_tables(
        self,
        *,
        project_rev_no=2,
        project_rev_ref="project-v2",
        binding_revision="sb-rev-2",
        binding_active=True,
        dispatched=False,
    ):
        return {
            "project_current_rev": (
                project_rev_no,
                "demo-owner",
                "ACTIVE",
                project_rev_no,
                project_rev_ref,
                _sha256_prefixed(f"proj:{project_rev_ref}"),
            ),
            "worktype_versions": (
                "RESEARCH",
                "mvp03-request-1-rc1",
                self.revision,
                self.wt_content_digest,
                self.wt_provenance_digest,
                "pub-h01-1",
                "H01",
                "PUBLISHED",
            ),
            "worktype_scope_bindings": (
                self.wt_content_digest,
                binding_revision,
                _sha256_prefixed("bind:RESEARCH:mvp03-request-1-rc1"),
                "pub-h01-1",
                "ent-d0-1",
                "act-d0-1",
                binding_active,
                "demo-owner",
            ),
            "workitem_heads": (
                self.workitem_id,
                project_rev_no,
                project_rev_ref,
                "RESEARCH",
                "mvp03-request-1-rc1",
                binding_revision,
                "pub-h01-1",
                "ent-d0-1",
                "issuer-d0-1",
                "authz-d0-1",
                2,
                3,
                self.plan["id"],
                self.revision,
                "demo-owner",
                "HUMAN_WORKITEM_REQUEST",
                "T1_PROTECTED_MUTATION",
                self.creation_anchor,
                self.req_digest,
                self.idem_key,
                "demo-person",
                "demo-session",
                "HOLD",
                1,
            ),
            "workitem_events": (1, self.event_id, "HUMAN_WORKITEM_CREATED", self.event_digest),
            "workitem_outbox": (self.event_id, self.event_digest, dispatched),
            "workitem_fences": (
                self.idem_key,
                "T1_PROTECTED_MUTATION",
                self.req_digest,
                _sha256_prefixed(f"fence:{self.workitem_id}"),
                self.workitem_id,
            ),
            "workitem_audit": (
                self.tx_id,
                "demo-person",
                "demo-session",
                "HUMAN_WORKITEM_CREATE",
                _sha256_prefixed(f"audit:{self.tx_id}"),
            ),
        }

    def _context(self) -> WorkItemReadbackContext:
        return WorkItemReadbackContext(
            publish_ref="pub-h01-1",
            entitlement_ref="ent-d0-1",
            binding_revision="sb-rev-2",
            issuer_ref="issuer-d0-1",
            session_ref="demo-session",
            authz_revision="authz-d0-1",
            policy_epoch=2,
            witness_epoch=3,
            activation_ref="act-d0-1",
            expected_workitem_id=self.workitem_id,
            expected_event_id=self.event_id,
        )

    def test_pipeline_wires_server_side_reader_and_stays_hold(self):
        conns: list[_FakeConnection] = []
        snapshots = []

        def connect():
            c = _FakeConnection(self._valid_tables())
            conns.append(c)
            return c

        provider = build_postgres_authority_readback_provider(
            connect,
            self._context(),
            on_snapshot=snapshots.append,
        )
        with tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
            res = run_connected_workitem_pipeline(
                session_resolver=self.resolver,
                human_secret=self.secret,
                raw_command_body=self.body,
                idempotency_key=self.idem_key,
                project_ref="demo-research-project",
                retained_plan=self.plan,
                publication_package_bytes=self.pub_pkg,
                memory_db_path=Path(td) / "memory.d0.sqlite",
                memory_snapshot_builder=self._mem_builder,
                authority_readback_provider=provider,
                project_revision="project-v2",
            )
        self.assertEqual(len(conns), 1)
        self.assertTrue(conns[0].rolled_back and conns[0].closed)
        self.assertEqual(len(snapshots), 1)
        snap = snapshots[0]
        self.assertEqual(snap.decision, "HOLD")
        self.assertFalse(snap.authoritative)
        self.assertFalse(snap.commit_allowed)
        self.assertEqual(snap.classification, "ISOLATED_DEV_CANDIDATE_READBACK_ONLY")
        self.assertEqual(snap.workitem_id, res.workitem_id)
        self.assertEqual(snap.persistent_event_id, self.event_id)
        self.assertEqual(snap.current_project_revision_no, 2)
        self.assertEqual(snap.current_project_revision_ref, "project-v2")
        self.assertEqual(res.decision, "HOLD")
        self.assertFalse(res.dispatch_allowed or res.grant_allowed or res.spend_allowed or res.retrieval_allowed)
        e06 = res.stages["E06_iam_ceo_command"]
        self.assertEqual(e06["authority_readback_reason"], "D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD")
        self.assertEqual(e06["authority_readback_workitem_id"], res.workitem_id)
        self.assertEqual(e06["authority_readback_event_id"], self.event_id)
        self.assertEqual(e06["authority_readback_project_revision"], "project-v2")
        self.assertEqual(e06["authority_readback_scope_binding_revision"], "sb-rev-2")
        # Root AgentRun match
        self.assertEqual(res.run_id, f"demo-{res.workitem_id}")
        self.assertEqual(res.stages["E04_agentrun_model_gateway"]["run_id"], res.run_id)

    def test_stale_project_revision_fails_closed(self):
        # DB current revision is project-v2, caller asks for stale project-v1
        provider = build_postgres_authority_readback_provider(
            lambda: _FakeConnection(self._valid_tables(project_rev_no=2, project_rev_ref="project-v2")),
            self._context(),
        )
        with tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
            with self.assertRaisesRegex(ScopeBindingReadbackError, "PROJECT_REVISION_NOT_CURRENT_HOLD"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key=self.idem_key,
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    authority_readback_provider=provider,
                    project_revision="project-v1",
                )

    def test_inactive_scope_binding_fails_closed(self):
        provider = build_postgres_authority_readback_provider(
            lambda: _FakeConnection(self._valid_tables(binding_active=False)),
            self._context(),
        )
        with tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
            with self.assertRaisesRegex(ScopeBindingReadbackError, "SCOPE_BINDING_INACTIVE_HOLD"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key=self.idem_key,
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    authority_readback_provider=provider,
                    project_revision="project-v2",
                )

    def test_outbox_event_id_mismatch_and_dispatched_true_fail_closed(self):
        tables_mismatch = self._valid_tables()
        tables_mismatch["workitem_outbox"] = ("ev-other", self.event_digest, False)
        tables_dispatched = self._valid_tables(dispatched=True)
        for name, tbls in (("outbox_mismatch", tables_mismatch), ("outbox_dispatched", tables_dispatched)):
            with self.subTest(case=name), tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
                provider = build_postgres_authority_readback_provider(
                    lambda t=tbls: _FakeConnection(t),
                    self._context(),
                )
                with self.assertRaisesRegex(WorkItemReadbackError, "WORKITEM_EVENT_OUTBOX_LINK_HOLD"):
                    run_connected_workitem_pipeline(
                        session_resolver=self.resolver,
                        human_secret=self.secret,
                        raw_command_body=self.body,
                        idempotency_key=self.idem_key,
                        project_ref="demo-research-project",
                        retained_plan=self.plan,
                        publication_package_bytes=self.pub_pkg,
                        memory_db_path=Path(td) / "memory.d0.sqlite",
                        memory_snapshot_builder=self._mem_builder,
                        authority_readback_provider=provider,
                        project_revision="project-v2",
                    )

    def test_non_d0_database_or_superuser_context_fails_closed(self):
        bad_contexts = (
            ("prod_db_name", ("aicos_prod", "repeatable read", "on", False, False)),
            ("superuser_role", ("aicos_d0_unit", "repeatable read", "on", True, False)),
            ("bypassrls_role", ("aicos_d0_unit", "repeatable read", "on", False, True)),
            ("read_write_tx", ("aicos_d0_unit", "repeatable read", "off", False, False)),
        )
        for name, ctx_row in bad_contexts:
            with self.subTest(case=name), tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
                conn = _FakeConnection(self._valid_tables(), context_row=ctx_row)
                provider = build_postgres_authority_readback_provider(lambda c=conn: c, self._context())
                with self.assertRaisesRegex(ScopeBindingReadbackError, "D0_PG_SCOPE_BINDING_CONTEXT_HOLD"):
                    run_connected_workitem_pipeline(
                        session_resolver=self.resolver,
                        human_secret=self.secret,
                        raw_command_body=self.body,
                        idempotency_key=self.idem_key,
                        project_ref="demo-research-project",
                        retained_plan=self.plan,
                        publication_package_bytes=self.pub_pkg,
                        memory_db_path=Path(td) / "memory.d0.sqlite",
                        memory_snapshot_builder=self._mem_builder,
                        authority_readback_provider=provider,
                        project_revision="project-v2",
                    )
                self.assertTrue(conn.rolled_back and conn.closed)

    def test_standalone_scope_binding_reader_returns_hold(self):
        from app.core.orchestrator.research_command_review import (
            bind_research_command,
            bind_research_publication_draft,
        )
        from app.core.transaction.review import WorkItemScopeDraft

        cmd = bind_research_command(
            self.body,
            self.idem_key,
            max_body_bytes=4096,
            project_ref="demo-research-project",
            approved_revision=self.revision,
            retained_plan=self.plan,
            d0_review_only=True,
        )
        scope_draft = WorkItemScopeDraft(D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], "demo-research-project", "demo-person")
        _, draft = bind_research_publication_draft(
            cmd, self.pub_pkg, self.plan, scope_draft, project_revision="project-v2", workowner_ref="demo-owner"
        )
        conn = _FakeConnection(self._valid_tables())
        rec = read_scope_binding_snapshot(lambda: conn, draft)
        self.assertTrue(conn.rolled_back and conn.closed)
        self.assertEqual(rec.decision, "HOLD")
        self.assertFalse(rec.authoritative)
        self.assertFalse(rec.commit_allowed)
        self.assertEqual(rec.current_revision_no, 2)
        self.assertEqual(rec.current_revision_ref, "project-v2")
        self.assertEqual(rec.binding_revision, "sb-rev-2")
        self.assertEqual(rec.publish_ref, "pub-h01-1")
        self.assertEqual(rec.entitlement_ref, "ent-d0-1")
        self.assertEqual(rec.activation_ref, "act-d0-1")
        self.assertTrue(rec.binding_active)

    def test_db_binding_revision_mismatch_against_expected_fails_closed(self):
        # DB has sb-rev-2; caller expects stale sb-rev-1 -> must fail closed (zero caller pin substitution)
        from dataclasses import replace

        stale_ctx = replace(self._context(), binding_revision="sb-rev-1")
        provider = build_postgres_authority_readback_provider(
            lambda: _FakeConnection(self._valid_tables(binding_revision="sb-rev-2")),
            stale_ctx,
        )
        with tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
            with self.assertRaisesRegex(WorkItemReadbackError, "WORKITEM_READBACK_PIN_MISMATCH_HOLD"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key=self.idem_key,
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    authority_readback_provider=provider,
                    project_revision="project-v2",
                )


    def test_caller_and_all_six_roles_on_stale_binding_revision_rejected_when_db_current_differs(self):
        # Caller context AND workitem_heads (all 6 roles) agree on stale sb-rev-1,
        # while DB worktype_scope_bindings current record is sb-rev-2 -> must fail closed.
        from dataclasses import replace

        tables = self._valid_tables(binding_revision="sb-rev-2")
        head_row = list(tables["workitem_heads"])
        head_row[5] = "sb-rev-1"  # binding_revision on workitem_heads (old rev)
        tables["workitem_heads"] = tuple(head_row)

        stale_ctx = replace(self._context(), binding_revision="sb-rev-1")
        provider = build_postgres_authority_readback_provider(
            lambda: _FakeConnection(tables),
            stale_ctx,
        )
        with tempfile.TemporaryDirectory(prefix="aios_pg_rb_") as td:
            with self.assertRaisesRegex(WorkItemReadbackError, "WORKITEM_HEAD_INVARIANT_MISMATCH_HOLD"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key=self.idem_key,
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    authority_readback_provider=provider,
                    project_revision="project-v2",
                )


if __name__ == "__main__":
    unittest.main()
