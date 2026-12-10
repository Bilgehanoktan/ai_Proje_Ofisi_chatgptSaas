"""Product tests for the connected WorkItem pipeline (E06-04/08 -> E02 -> E03 -> E04 -> E05 -> E08).

Verifies that all existing product engines operate over the SAME WorkItem ID,
canonical plan revision, and scope while strictly preserving all fail-closed HOLD invariants.
"""
import json
from pathlib import Path
import secrets
import tempfile
import unittest

from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionRecord, credential_digest
from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.research_command_review import ResearchCommandError
from app.core.orchestrator.workitem_pipeline import run_connected_workitem_pipeline
from app.engines.memory_engine.snapshot_store import Snapshot
import test_memory_access_0194 as mem_fixture


class ConnectedWorkItemPipelineTests(unittest.TestCase):
    def setUp(self):
        fixtures = Path(__file__).resolve().parents[1] / "fixtures"
        self.plan = json.loads((fixtures / "core.preview.json").read_text(encoding="utf-8"))["plan"]
        self.revision = canonical_plan(self.plan)["revision"]
        self.pub_pkg = (fixtures / "research.worktype.publication_candidate.json").read_bytes()
        self.secret = secrets.token_urlsafe(32)
        rec = SessionRecord(
            "demo-session", credential_digest(self.secret), "demo-person",
            "HUMAN", D0_SCOPE, None, 100, 200,
        )
        self.resolver = D0SessionResolver((rec,), clock=lambda: 150)
        self.body = json.dumps({
            "worktype": "RESEARCH",
            "project_ref": "demo-research-project",
            "plan_ref": self.plan["id"],
            "expected_plan_revision": self.revision,
        }).encode("utf-8")

    def _mem_builder(self, agent_scope):
        """AG-05: Build MemoryEngine Snapshot/Run/Lease directly from the real AgentRun scope."""
        from hashlib import sha256
        from app.core.agent_runtime.lifecycle import ClockSample, LeaseObservation, RunObservation, RunState
        from app.engines.knowledge_engine.provenance import ClaimSpan, SourceVersion
        from app.engines.memory_engine.retrieval import Node, TombstoneView
        from app.engines.memory_engine.runtime_binding import MemoryAclEntry, MemoryAclView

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

    def test_full_connected_pipeline_same_workitem_id(self):
        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            res = run_connected_workitem_pipeline(
                session_resolver=self.resolver,
                human_secret=self.secret,
                raw_command_body=self.body,
                idempotency_key="req-connected-001",
                project_ref="demo-research-project",
                retained_plan=self.plan,
                publication_package_bytes=self.pub_pkg,
                memory_db_path=Path(td) / "memory.d0.sqlite",
                memory_snapshot_builder=self._mem_builder,
            )
            self.assertEqual(res.decision, "HOLD")
            self.assertFalse(res.dispatch_allowed or res.grant_allowed or res.spend_allowed or res.retrieval_allowed)
            self.assertEqual(res.root_task_id, "plan")
            self.assertEqual(res.run_id, f"demo-{res.workitem_id}")
            # Verify every stage carries the EXACT same workitem_id
            for k in ("E06_iam_ceo_command", "E02_physical_workitem", "E03_plan_dag_scheduler", "E04_agentrun_model_gateway", "E05_skill_memory"):
                self.assertEqual(res.stages[k]["workitem_id"], res.workitem_id)
            # E03-02: WorkItem <-> Plan Engine revision & root task linkage
            e03 = res.stages["E03_plan_dag_scheduler"]
            self.assertEqual(e03["plan_revision"], self.revision)
            self.assertEqual(e03["approved_revision"], self.revision)
            self.assertEqual(e03["root_task_id"], res.root_task_id)
            self.assertEqual(e03["ready_tasks"][0], res.root_task_id)
            # E04-02: WorkItem -> Task -> AgentRun lossless identity chain
            chain = res.stages["E04_agentrun_model_gateway"]["task_run_chain"]
            self.assertGreater(len(chain), 1)
            root_entries = []
            child_entries = []
            for entry in chain:
                self.assertEqual(entry["workitem_id"], res.workitem_id)
                self.assertEqual(entry["plan_revision"], self.revision)
                if entry["task_id"] == res.root_task_id:
                    self.assertEqual(entry["run_id"], res.run_id)
                    root_entries.append(entry)
                else:
                    self.assertEqual(entry["run_id"], f"{res.run_id}-{entry['task_id']}")
                    self.assertNotEqual(entry["run_id"], res.run_id)
                    child_entries.append(entry)
            self.assertEqual(len(root_entries), 1)
            self.assertGreaterEqual(len(child_entries), 1)
            # E06-05: Binder & Request contract invariants (fail-closed HOLD)
            e06 = res.stages["E06_iam_ceo_command"]
            self.assertEqual(e06["creation_anchor"], res.creation_anchor)
            self.assertEqual(e06["idempotency_key"], "req-connected-001")
            self.assertTrue(e06["structural_match"])
            self.assertFalse(e06["commit_allowed"])
            self.assertFalse(e06["dispatch_allowed"])
            self.assertTrue(res.evidence_digest.startswith("sha256:"))

    def test_pg_persist_hook_identity_mismatch_rejected(self):
        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            with self.assertRaises(ValueError):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key="req-pg-mismatch",
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    pg_persist_hook=lambda _p: {"workitem_id": "wi-forged"},
                )

    def test_ag03_pg_hook_tenant_or_project_mismatch_rejected(self):
        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            def _forged_tenant(payload):
                out = dict(payload)
                out["tenant_id"] = "forged-tenant"
                return out
            with self.assertRaisesRegex(ValueError, "WORKITEM_PG_INTEGRITY_MISMATCH:tenant_id"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key="req-ag03-tenant",
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                    pg_persist_hook=_forged_tenant,
                )

    def test_ag05_decoupled_memory_scope_rejected(self):
        def _decoupled_mem_builder(_agent_scope):
            mf = mem_fixture.MemoryAccessTests()
            mf.setUp()
            snap = Snapshot(mf.run, mf.nodes, "cache", mf.view, mf.acl, mf.source, mf.span, mf.raw)
            return snap, mf.run, mf.lease, mf.clock

        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            with self.assertRaisesRegex(ValueError, "WORKITEM_MEMORY_SCOPE_MISMATCH"):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=self.body,
                    idempotency_key="req-ag05-decoupled",
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=_decoupled_mem_builder,
                )

    def test_wrong_human_secret_blocks_before_command_and_engines(self):
        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            with self.assertRaises(PermissionError):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=secrets.token_urlsafe(32),
                    raw_command_body=self.body,
                    idempotency_key="req-bad-secret",
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                )

    def test_tampered_command_body_rejected_by_real_binder(self):
        bad_body = json.dumps({
            "worktype": "RESEARCH",
            "project_ref": "demo-research-project",
            "plan_ref": self.plan["id"],
            "expected_plan_revision": self.revision,
            "dispatch_allowed": True,
        }).encode("utf-8")
        with tempfile.TemporaryDirectory(prefix="aios_pipe_") as td:
            with self.assertRaises(ResearchCommandError):
                run_connected_workitem_pipeline(
                    session_resolver=self.resolver,
                    human_secret=self.secret,
                    raw_command_body=bad_body,
                    idempotency_key="req-tampered",
                    project_ref="demo-research-project",
                    retained_plan=self.plan,
                    publication_package_bytes=self.pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=self._mem_builder,
                )


if __name__ == "__main__":
    unittest.main()
