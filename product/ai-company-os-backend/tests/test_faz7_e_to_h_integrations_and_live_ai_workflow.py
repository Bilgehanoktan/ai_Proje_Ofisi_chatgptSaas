"""Faz 7E-7I Tests: GitHub Read-Only, Signed Webhook, Google Drive Read-Only & 3-Agent Live Local Ollama Workflow."""
from __future__ import annotations

import os
import unittest

from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.local_ai_workflow import run_multi_agent_local_ai_workflow
from app.engines.integrations.gdrive_readonly_adapter import (
    GoogleDriveConnection,
    GoogleDriveReadOnlyAdapter,
)
from app.engines.integrations.github_readonly_adapter import (
    GitHubConnection,
    GitHubReadOnlyAdapter,
    IntegrationError,
)
from app.engines.integrations.webhook_dispatcher import (
    WebhookDispatcher,
    WebhookSubscription,
    verify_webhook_signature,
)
from app.engines.model_gateway.local_adapters import (
    LocalModelGatewayRouter,
    MockModelAdapter,
    OllamaLocalAdapter,
)

RUN_LIVE_OLLAMA = os.environ.get("AIOS_LIVE_OLLAMA_TEST") == "1"


class Faz7IntegrationsUnitTests(unittest.TestCase):
    def test_7e_github_readonly_scope_write_denial_and_revocation(self) -> None:
        conn = GitHubConnection("gh-1", "ten-a", frozenset({"Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas"}))

        # No transport -> external egress HOLD
        blocked = GitHubReadOnlyAdapter(conn)
        with self.assertRaisesRegex(IntegrationError, "EXTERNAL_EGRESS_HOLD:GITHUB"):
            blocked.request_operation(repo="Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas", operation="READ_REPO")

        adapter = GitHubReadOnlyAdapter(conn, transport=lambda repo, op: {"repo": repo, "op": op, "stars": 1})
        res = adapter.request_operation(repo="Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas", operation="READ_REPO")
        self.assertTrue(res["read_only"])
        self.assertTrue(res["audit_digest"].startswith("sha256:"))

        # Write operation forbidden
        with self.assertRaisesRegex(IntegrationError, "GITHUB_WRITE_FORBIDDEN_HOLD:PUSH"):
            adapter.request_operation(repo="Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas", operation="PUSH")

        # Out-of-scope repo denied
        with self.assertRaisesRegex(IntegrationError, "GITHUB_REPO_SCOPE_DENY"):
            adapter.request_operation(repo="other/repo", operation="READ_REPO")

        # Revocation stops access immediately
        adapter.revoke(reason="USER_DISCONNECT")
        with self.assertRaisesRegex(IntegrationError, "INTEGRATION_REVOKED_DENY"):
            adapter.request_operation(repo="Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas", operation="READ_REPO")

    def test_7f_webhook_hmac_signature_replay_and_loopback_guard(self) -> None:
        captured: list[tuple[str, bytes, dict[str, str]]] = []

        def fake_sender(url: str, body: bytes, headers: dict[str, str]) -> int:
            captured.append((url, body, headers))
            return 200

        disp = WebhookDispatcher(sender=fake_sender)
        # External URL blocked
        with self.assertRaisesRegex(IntegrationError, "WEBHOOK_EXTERNAL_EGRESS_HOLD"):
            disp.register(WebhookSubscription("s-ext", "ten-a", "https://evil.example.com/hook", "sec-1"))

        disp.register(WebhookSubscription("s-1", "ten-a", "http://127.0.0.1:19001/hook", "top-secret"))
        rec = disp.deliver(
            subscription_id="s-1",
            delivery_id="del-1",
            event_type="workitem.completed",
            payload={"workitem_id": "wi-1"},
            now_epoch=1700000000,
        )
        self.assertEqual(rec["status_code"], 200)
        self.assertFalse(rec["idempotent_replay"])

        # Verify HMAC signature on delivered payload
        _, raw_body, hdrs = captured[0]
        self.assertTrue(
            verify_webhook_signature(
                secret="top-secret",
                timestamp=int(hdrs["X-AIOS-Timestamp"]),
                payload_bytes=raw_body,
                signature=hdrs["X-AIOS-Signature"],
                now_epoch=1700000010,
            )
        )
        self.assertFalse(
            verify_webhook_signature(
                secret="wrong-secret",
                timestamp=int(hdrs["X-AIOS-Timestamp"]),
                payload_bytes=raw_body,
                signature=hdrs["X-AIOS-Signature"],
                now_epoch=1700000010,
            )
        )

        # Replay ignored idempotently
        dup = disp.deliver(
            subscription_id="s-1",
            delivery_id="del-1",
            event_type="workitem.completed",
            payload={"workitem_id": "wi-1"},
            now_epoch=1700000005,
        )
        self.assertTrue(dup["idempotent_replay"])
        self.assertEqual(len(captured), 1)

        # Revocation blocks future delivery
        disp.revoke("s-1")
        with self.assertRaisesRegex(IntegrationError, "INTEGRATION_REVOKED_DENY"):
            disp.deliver(subscription_id="s-1", delivery_id="del-2", event_type="x", payload={})

    def test_7g_gdrive_readonly_scope_egress_and_revocation(self) -> None:
        conn = GoogleDriveConnection("gd-1", "ten-a", frozenset({"folder-allowed"}))
        blocked = GoogleDriveReadOnlyAdapter(conn)
        with self.assertRaisesRegex(IntegrationError, "EXTERNAL_EGRESS_HOLD:GOOGLE_DRIVE"):
            blocked.read_file(folder_id="folder-allowed", file_id="f1")

        adapter = GoogleDriveReadOnlyAdapter(conn, transport=lambda folder, fid: {"folder": folder, "file": fid})
        out = adapter.read_file(folder_id="folder-allowed", file_id="doc-1")
        self.assertTrue(out["read_only"])

        with self.assertRaisesRegex(IntegrationError, "GDRIVE_FOLDER_SCOPE_DENY"):
            adapter.read_file(folder_id="folder-secret", file_id="doc-1")
        with self.assertRaisesRegex(IntegrationError, "GDRIVE_WRITE_FORBIDDEN_HOLD"):
            adapter.read_file(folder_id="folder-allowed", file_id="doc-1", operation="DELETE")

        adapter.revoke(reason="USER_DISCONNECT")
        with self.assertRaisesRegex(IntegrationError, "INTEGRATION_REVOKED_DENY"):
            adapter.read_file(folder_id="folder-allowed", file_id="doc-1")

    def test_7h_workflow_mock_honest_flags_and_qa_sod(self) -> None:
        router = LocalModelGatewayRouter(primary=MockModelAdapter())
        # Producer cannot QA own output
        with self.assertRaisesRegex(ExecutionCoordinatorError, "QA_SEPARATION_OF_DUTIES_DENY"):
            run_multi_agent_local_ai_workflow(
                tenant_id="ten-a",
                project_id="proj-a",
                workitem_id="wi-sod",
                user_request="Market overview",
                router=router,
                model_name="mock-v1",
                qa_reviewer_id="agent-reporter-1",
            )

        res = run_multi_agent_local_ai_workflow(
            tenant_id="ten-a",
            project_id="proj-a",
            workitem_id="wi-mock-3agent",
            user_request="AI project management tools in Turkey",
            router=router,
            model_name="mock-v1",
            qa_reviewer_id="qa-independent-1",
        )
        self.assertEqual(len(res["stages"]), 3)
        self.assertEqual(res["qa_verdict"]["verdict"], "PASS")
        self.assertTrue(res["any_mock_used"])
        self.assertFalse(res["all_real_local_model"])
        self.assertFalse(res["spend_allowed"])
        self.assertFalse(res["external_egress"])


@unittest.skipUnless(RUN_LIVE_OLLAMA, "AIOS_LIVE_OLLAMA_TEST!=1")
class Faz7HLiveLocalAIMultiAgentWorkflowTests(unittest.TestCase):
    def test_7h_three_agent_real_local_ollama_end_to_end_workflow(self) -> None:
        ollama = OllamaLocalAdapter(base_url="http://127.0.0.1:11434")
        models = ollama.list_local_models()
        chosen = "qwen2.5-coder:3b" if "qwen2.5-coder:3b" in models else models[0]
        router = LocalModelGatewayRouter(primary=ollama)

        res = run_multi_agent_local_ai_workflow(
            tenant_id="ten-live",
            project_id="proj-live",
            workitem_id="wi-live-ollama-research",
            user_request="AI-assisted project management software market in Turkey",
            router=router,
            model_name=chosen,
            qa_reviewer_id="qa-independent-1",
            total_budget_micro_usd=20000,
            max_output_tokens_per_stage=64,
            timeout_seconds=60.0,
        )
        self.assertEqual(len(res["stages"]), 3)
        self.assertTrue(res["all_real_local_model"])
        self.assertFalse(res["any_mock_used"])
        self.assertFalse(res["spend_allowed"])
        self.assertFalse(res["external_egress"])
        self.assertEqual(res["qa_verdict"]["verdict"], "PASS")
        self.assertTrue(res["qa_verdict"]["human_approval_required"])
        self.assertGreater(res["total_tokens"], 20)
        self.assertGreater(len(res["final_report"]), 20)


if __name__ == "__main__":
    unittest.main()
