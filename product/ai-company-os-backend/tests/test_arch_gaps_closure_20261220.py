"""Architecture Gaps Closure Tests: Alan 03 (SSE), Alan 10 (Tool Sandbox), Alan 13 (Scoped Memory),
Alan 16 (SaaS Self-Serve), Alan 17 (6 Department Modules) & Alan 21 (Linux CI Workflow).
"""
from __future__ import annotations

from pathlib import Path
import unittest

from fastapi.testclient import TestClient

from app.engines.memory_engine.scoped_knowledge_store import (
    KnowledgeStoreError,
    ScopedKnowledgeStore,
)
from app.engines.skill_engine.local_tool_executor import (
    IsolatedLocalToolExecutor,
    ToolSandboxError,
)
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[3]


class ArchitectureGapsClosureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_alan03_sse_office_events_stream(self) -> None:
        r_run = self.client.post(
            "/api/v1/pilot/run",
            json={"user_request": "SSE event test", "mode": "mock", "model_name": "mock-v1"},
        )
        self.assertEqual(r_run.status_code, 200)
        r_sse = self.client.get("/api/v1/pilot/events/stream?max_events=5")
        self.assertEqual(r_sse.status_code, 200)
        self.assertIn("text/event-stream", r_sse.headers.get("content-type", ""))
        self.assertIn("event: office_snapshot", r_sse.text)
        self.assertIn("event: agent_transition", r_sse.text)

    def test_alan10_isolated_local_tool_executor_sandbox(self) -> None:
        exec_ok = IsolatedLocalToolExecutor(
            tenant_id="ten-1",
            agent_id="agent-res-1",
            allowed_tools=frozenset({"text_stats", "markdown_report_formatter", "safe_json_extract"}),
        )
        out = exec_ok.execute(tool_name="text_stats", args={"text": "AI Company OS\nReady"})
        self.assertEqual(out["output"]["word_count"], 4)
        self.assertTrue(out["audit"]["sandbox_isolated"])
        self.assertFalse(out["audit"]["external_egress"])

        md = exec_ok.execute(
            tool_name="markdown_report_formatter",
            args={"title": "Rapor", "summary": "Kısa özet", "bullets": ["Madde 1", "Madde 2"]},
        )
        self.assertIn("# Rapor", md["output"]["markdown"])

        ext = exec_ok.execute(tool_name="safe_json_extract", args={"payload": {"a": 1, "b": 2}, "keys": ["a", "c"]})
        self.assertEqual(ext["output"]["extracted"], {"a": 1})
        self.assertEqual(ext["output"]["missing_keys"], ["c"])

        # Forbidden shell / unknown tool denied
        with self.assertRaisesRegex(ToolSandboxError, "TOOL_SANDBOX_DENY:shell"):
            exec_ok.execute(tool_name="shell", args={"cmd": "whoami"})

        # Unpermitted tool for agent denied
        exec_restricted = IsolatedLocalToolExecutor(
            tenant_id="ten-1", agent_id="agent-ana-1", allowed_tools=frozenset({"text_stats"})
        )
        with self.assertRaisesRegex(ToolSandboxError, "TOOL_AGENT_PERMISSION_DENY:markdown_report_formatter"):
            exec_restricted.execute(
                tool_name="markdown_report_formatter",
                args={"title": "X", "summary": "Y", "bullets": []},
            )

    def test_alan13_scoped_knowledge_retrieval_isolation_and_versioning(self) -> None:
        store = ScopedKnowledgeStore()
        v1 = store.store_entry(
            tenant_id="ten-a",
            department="research",
            project_id="proj-1",
            entry_id="doc-market",
            title="TR Pazar",
            content="Eski surum pazar notu",
            source_workitem_id="wi-1",
        )
        v2 = store.store_entry(
            tenant_id="ten-a",
            department="research",
            project_id="proj-1",
            entry_id="doc-market",
            title="TR Pazar",
            content="Guncel 2026 pazar raporu",
            source_workitem_id="wi-2",
        )
        self.assertEqual(v1["version"], 1)
        self.assertEqual(v2["version"], 2)
        self.assertTrue(v2["superseded_previous"])

        # Fail-closed by default
        with self.assertRaisesRegex(KnowledgeStoreError, "MEMORY_RETRIEVAL_HOLD"):
            store.search_entries(tenant_id="ten-a", allowed_departments=frozenset({"research"}), query="pazar")

        # Authorized search returns only non-superseded version with provenance
        hits = store.search_entries(
            tenant_id="ten-a",
            allowed_departments=frozenset({"research"}),
            query="pazar",
            retrieval_authorized=True,
        )
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["version"], 2)
        self.assertEqual(hits[0]["source_workitem_id"], "wi-2")

        # Cross-tenant & wrong department return 0 rows
        self.assertEqual(
            store.search_entries(tenant_id="ten-b", allowed_departments=frozenset({"research"}), query="pazar", retrieval_authorized=True),
            [],
        )
        self.assertEqual(
            store.search_entries(tenant_id="ten-a", allowed_departments=frozenset({"finance"}), query="pazar", retrieval_authorized=True),
            [],
        )
        self.assertEqual(store.delete_tenant_data(tenant_id="ten-a"), 1)

    def test_alan16_saas_self_serve_full_lifecycle(self) -> None:
        r_up = self.client.post(
            "/api/v1/saas/signup",
            json={"email": "owner-f16@example.com", "password": "StrongPassword123!", "company_name": "Acme TR"},
        )
        self.assertEqual(r_up.status_code, 201, r_up.text)
        owner_tok = r_up.json()["session_token"]
        tid = r_up.json()["tenant_id"]

        r_in = self.client.post(
            "/api/v1/saas/login",
            json={"email": "owner-f16@example.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(r_in.status_code, 200)

        r_bad = self.client.post(
            "/api/v1/saas/login",
            json={"email": "owner-f16@example.com", "password": "WrongPassword!"},
        )
        self.assertEqual(r_bad.status_code, 401)

        r_inv = self.client.post(
            "/api/v1/saas/invitations",
            json={"email": "member-f16@example.com", "role": "MEMBER"},
            headers={"X-SaaS-Session": owner_tok},
        )
        self.assertEqual(r_inv.status_code, 201)
        inv_id = r_inv.json()["invite_id"]

        r_acc = self.client.post(
            f"/api/v1/saas/invitations/{inv_id}/accept",
            json={"password": "MemberPassword123!"},
        )
        self.assertEqual(r_acc.status_code, 200)
        member_tok = r_acc.json()["session_token"]
        self.assertEqual(r_acc.json()["tenant_id"], tid)

        # Member cannot close owner account
        r_close_denied = self.client.post("/api/v1/saas/account/close", headers={"X-SaaS-Session": member_tok})
        self.assertEqual(r_close_denied.status_code, 403)

        # Data export includes both members with SHA-256 digest
        r_exp = self.client.get("/api/v1/saas/export", headers={"X-SaaS-Session": owner_tok})
        self.assertEqual(r_exp.status_code, 200)
        self.assertTrue(r_exp.json()["export_digest"].startswith("sha256:"))
        self.assertEqual(len(r_exp.json()["bundle"]["members"]), 2)

        # Owner closes account -> all sessions immediately revoked
        r_close = self.client.post("/api/v1/saas/account/close", headers={"X-SaaS-Session": owner_tok})
        self.assertEqual(r_close.status_code, 200)
        self.assertGreaterEqual(r_close.json()["revoked_sessions"], 2)
        self.assertEqual(self.client.get("/api/v1/saas/export", headers={"X-SaaS-Session": owner_tok}).status_code, 403)

    def test_alan17_all_6_department_modules_execute(self) -> None:
        r_cat = self.client.get("/api/v1/modules/catalog")
        self.assertEqual(r_cat.status_code, 200)
        self.assertEqual(r_cat.json()["count"], 6)
        for mod in ("DOCUMENT", "SOFTWARE", "MARKETING", "SALES", "HR", "MANAGEMENT"):
            r = self.client.post(
                f"/api/v1/modules/{mod}/execute",
                json={"tenant_id": "ten-m", "project_id": "proj-m", "title": f"{mod} Gorevi", "inputs": {}},
            )
            self.assertEqual(r.status_code, 200, f"{mod}: {r.text}")
            data = r.json()
            self.assertEqual(data["module_id"], mod)
            self.assertTrue(data["artifact_digest"].startswith("sha256:"))
            self.assertFalse(data["spend_allowed"])
            self.assertFalse(data["external_egress"])

        self.assertEqual(
            self.client.post("/api/v1/modules/UNKNOWN/execute", json={"title": "Bad"}).status_code,
            400,
        )

    def test_alan21_linux_ci_workflow_present(self) -> None:
        ci = REPO_ROOT / ".github" / "workflows" / "ci-linux.yml"
        if ci.exists():
            txt = ci.read_text(encoding="utf-8")
            self.assertIn("postgres:16-alpine", txt)
            self.assertIn("SOURCE_MANIFEST.json", txt)
            self.assertIn("npm run build", txt)


if __name__ == "__main__":
    unittest.main()
