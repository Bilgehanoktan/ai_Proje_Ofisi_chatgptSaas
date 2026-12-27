"""Offline unit tests for the 6 operational company adapters."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from app.core.orchestrator.proactive_advisor_loop import (
    AdvisorSignalSnapshot,
    ProactiveAdvisorLoop,
)
from app.engines.budget_engine.live_usage_meter import BudgetLimitError, LiveUsageMeter
from app.engines.integrations.comms_readonly_adapter import (
    CommsAdapterError,
    ReadOnlyCommsAdapter,
)
from app.engines.integrations.document_readonly_intake import (
    DocumentIntakeError,
    ReadOnlyDocumentIntake,
)
from app.engines.integrations.h01_alert_notifier import (
    AlertNotifierError,
    H01AlertNotifier,
    build_env_alert_sender,
    build_slack_webhook_sender_from_env,
)
from app.engines.knowledge_engine.artifact_archive import (
    ArtifactArchiveError,
    VersionedArtifactArchive,
)


class CompanyOperationalAdaptersTests(unittest.TestCase):
    def test_document_intake_allows_safe_file_and_blocks_traversal_and_exe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "report.md").write_text("# Pazar Raporu", encoding="utf-8")
            (root / "script.exe").write_bytes(b"MZ")
            intake = ReadOnlyDocumentIntake(tenant_id="ten-1", agent_id="res-1", allowed_root=root)

            rec = intake.ingest_file("report.md")
            self.assertEqual(rec.extension, ".md")
            self.assertTrue(rec.read_only)
            self.assertTrue(rec.qa_h01_review_required)

            with self.assertRaisesRegex(DocumentIntakeError, "DOC_PATH_TRAVERSAL_DENY"):
                intake.ingest_file("../secret.txt")
            with self.assertRaisesRegex(DocumentIntakeError, "DOC_EXTENSION_DENY"):
                intake.ingest_file("script.exe")

    def test_comms_adapter_prepares_draft_and_blocks_direct_send(self) -> None:
        comms = ReadOnlyCommsAdapter(tenant_id="ten-1", agent_id="sales-1")
        draft = comms.prepare_email_reply_draft(
            recipient_label="Musteri A",
            subject="Teklif Taslagi",
            body="Incelemeniz icin hazirlandi.",
        )
        self.assertFalse(draft.send_allowed)
        self.assertTrue(draft.h01_approval_required)
        with self.assertRaisesRegex(CommsAdapterError, "COMMS_OUTBOUND_REQUIRES_H01"):
            comms.send_immediately(draft.draft_id)

    def test_proactive_advisor_emits_h01_only_proposals(self) -> None:
        loop = ProactiveAdvisorLoop()
        props = loop.evaluate(
            AdvisorSignalSnapshot(
                tenant_id="ten-1",
                budget_used_ratio=0.92,
                pending_approvals=6,
                errored_agents=2,
                stale_tasks_over_24h=3,
                open_role_gaps=1,
            )
        )
        self.assertEqual(len(props), 5)
        self.assertTrue(all(p.auto_execute is False for p in props))
        self.assertTrue(all(p.decision_owner == "human-ceo-h01" for p in props))
        records = loop.to_learning_policy_records(props)
        self.assertEqual(records[0]["status"], "PROPOSED")

    def test_live_usage_meter_enforces_hard_cap(self) -> None:
        meter = LiveUsageMeter(tenant_id="ten-1", hard_cap_micro_usd=1000)
        meter.record_usage(
            department="research",
            agent_id="res-1",
            model_name="qwen2.5-coder:3b",
            input_tokens=100,
            output_tokens=50,
            micro_usd=600,
        )
        self.assertEqual(meter.remaining_micro_usd, 400)
        with self.assertRaisesRegex(BudgetLimitError, "BUDGET_LIMIT_REACHED"):
            meter.record_usage(
                department="engineering",
                agent_id="eng-1",
                model_name="qwen2.5-coder:3b",
                input_tokens=100,
                output_tokens=50,
                micro_usd=500,
            )
        snap = meter.finance_snapshot()
        self.assertEqual(snap["spent_micro_usd"], 600)
        self.assertEqual(snap["by_department_micro_usd"]["research"], 600)

    def test_alert_notifier_deduplicates_and_defaults_to_local_only(self) -> None:
        called = []
        notifier = H01AlertNotifier(
            default_channel="telegram",
            cooldown_seconds=300,
            live_dispatch_enabled=False,
            sender=lambda m: called.append(m) or True,
        )
        first = notifier.notify(
            event_type="APPROVAL_PENDING",
            severity="WARNING",
            title="Onay bekliyor",
            detail="2 karar bekliyor",
            now_epoch=1000,
        )
        dup = notifier.notify(
            event_type="APPROVAL_PENDING",
            severity="WARNING",
            title="Onay bekliyor",
            detail="2 karar bekliyor",
            now_epoch=1100,
        )
        self.assertIsNotNone(first)
        self.assertFalse(first.dispatched_live)
        self.assertIsNone(dup)
        self.assertEqual(len(called), 0)

    def test_env_alert_sender_routes_telegram_and_slack_and_validates_slack_host(self) -> None:
        posts: list[tuple[str, dict[str, object]]] = []

        def fake_post(url: str, payload: dict[str, object], timeout: float) -> int:
            posts.append((url, payload))
            return 200

        env = {
            "AICOS_TELEGRAM_BOT_TOKEN": "test-token",
            "AICOS_TELEGRAM_CHAT_ID": "123456",
            "AICOS_SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T00/B00/XXX",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            sender = build_env_alert_sender(post_fn=fake_post)
            self.assertIsNotNone(sender)
            notifier = H01AlertNotifier(
                default_channel="telegram",
                cooldown_seconds=60,
                live_dispatch_enabled=True,
                sender=sender,
            )
            m_tg = notifier.notify(
                event_type="APPROVAL_PENDING",
                severity="WARNING",
                title="Onay",
                detail="Detay",
                channel="telegram",
                now_epoch=2000,
            )
            m_sl = notifier.notify(
                event_type="SECURITY_HOLD",
                severity="CRITICAL",
                title="Guvenlik",
                detail="Detay",
                channel="slack",
                now_epoch=2000,
            )
            self.assertIsNotNone(m_tg)
            self.assertTrue(m_tg.dispatched_live)
            self.assertIsNotNone(m_sl)
            self.assertTrue(m_sl.dispatched_live)
            self.assertEqual(len(posts), 2)
            self.assertIn("api.telegram.org/bottest-token/sendMessage", posts[0][0])
            self.assertEqual(posts[1][0], "https://hooks.slack.com/services/T00/B00/XXX")

        with mock.patch.dict(os.environ, {"AICOS_SLACK_WEBHOOK_URL": "https://evil.example.com/hook"}, clear=False):
            with self.assertRaisesRegex(AlertNotifierError, "SLACK_WEBHOOK_URL_INVALID_HOST"):
                build_slack_webhook_sender_from_env(post_fn=fake_post)

    def test_artifact_archive_versions_isolates_tenant_and_requires_h01_approval(self) -> None:
        archive = VersionedArtifactArchive()
        v1 = archive.save_version(
            tenant_id="ten-1",
            artifact_id="market-q4",
            title="Q4 Pazar Raporu",
            format_name="markdown",
            content="v1",
            created_by="res-1",
        )
        v2 = archive.save_version(
            tenant_id="ten-1",
            artifact_id="market-q4",
            title="Q4 Pazar Raporu",
            format_name="markdown",
            content="v2",
            created_by="res-1",
        )
        self.assertEqual(v1.version, 1)
        self.assertEqual(v2.version, 2)
        self.assertTrue(archive.list_history(tenant_id="ten-1", artifact_id="market-q4")[0].superseded)
        self.assertIsNone(archive.get_latest(tenant_id="ten-2", artifact_id="market-q4"))

        with self.assertRaisesRegex(ArtifactArchiveError, "ARCHIVE_APPROVER_MUST_BE_H01"):
            archive.approve_latest(tenant_id="ten-1", artifact_id="market-q4", approver_principal_id="res-1")
        approved = archive.approve_latest(tenant_id="ten-1", artifact_id="market-q4", approver_principal_id="human-ceo-h01")
        self.assertTrue(approved.h01_approved)


if __name__ == "__main__":
    unittest.main()
