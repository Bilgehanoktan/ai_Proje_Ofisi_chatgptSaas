"""Unit tests for CEO Operations Router (live advisor, budget meter & safe controls)."""
from __future__ import annotations

import unittest
from fastapi.testclient import TestClient

from app.main import app


class CeoOperationsRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_get_operations_state_returns_advisor_budget_and_controls(self) -> None:
        res = self.client.get("/api/v1/ceo/operations/state")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["source"], "live_backend")
        self.assertFalse(body["auto_execute"])
        self.assertEqual(body["decision_owner"], "human-ceo-h01")
        self.assertIn("budget_meter", body)
        self.assertIn("controls", body)
        self.assertFalse(body["controls"]["outbound_send_allowed"])
        self.assertTrue(body["controls"]["live_egress_requires_h01"])

    def test_update_controls_validates_ssrf_and_persists_allowed_domains(self) -> None:
        bad = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={"allowed_domains": ["localhost"]},
        )
        self.assertEqual(bad.status_code, 422)
        self.assertIn("SSRF_BLOCKED", bad.json()["reason"])

        bad_wild = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={"allowed_domains": ["*.example.com"]},
        )
        self.assertEqual(bad_wild.status_code, 422)

        ok = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={
                "egress_draft_enabled": True,
                "allowed_domains": ["tuik.gov.tr", "tcmb.gov.tr"],
                "alert_channel": "telegram",
                "cooldown_minutes": 15,
            },
        )
        self.assertEqual(ok.status_code, 200)
        data = ok.json()
        self.assertEqual(data["outcome"], "SAVED_DRAFT")
        self.assertEqual(data["controls"]["alert_channel"], "telegram")
        self.assertEqual(data["controls"]["cooldown_minutes"], 15)
        self.assertFalse(data["controls"]["outbound_send_allowed"])

    def test_proposal_snooze_toggle(self) -> None:
        r1 = self.client.post("/api/v1/ceo/operations/proposals/prop-test-1/snooze")
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["snoozed"])

        r2 = self.client.post("/api/v1/ceo/operations/proposals/prop-test-1/snooze")
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.json()["snoozed"])

    def test_notifier_sync_and_h01_event_helper_default_local_only(self) -> None:
        from app.api import ceo_operations_router as ops

        res = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={"alert_channel": "slack", "cooldown_minutes": 10, "live_notify_draft": True},
        )
        self.assertEqual(res.status_code, 200)
        controls = res.json()["controls"]
        self.assertIn("alert_sender_configured", controls)
        # Without AICOS_H01_LIVE_ALERT_DISPATCH=1 env opt-in, live dispatch stays False
        self.assertFalse(controls["alert_live_dispatch_enabled"])
        self.assertEqual(ops._NOTIFIER.default_channel, "slack")
        self.assertEqual(ops._NOTIFIER.cooldown_seconds, 600)

        msg = ops.notify_h01_event(
            event_type="APPROVAL_PENDING",
            severity="WARNING",
            title="Test Onay Bildirimi",
            detail="H01 incelemesi gerekli",
            now_epoch=9_999_000,
        )
        self.assertIsNotNone(msg)
        self.assertFalse(msg.dispatched_live)

    def test_rag_endpoints_enforce_authorization_department_acl_and_pii_sanitization(self) -> None:
        state_res = self.client.get("/api/v1/ceo/operations/state")
        self.assertEqual(state_res.status_code, 200)
        rag_summary = state_res.json()["rag_summary"]
        self.assertTrue(rag_summary["retrieval_authorization_required"])
        self.assertTrue(rag_summary["tenant_isolated"])
        self.assertTrue(rag_summary["department_acl_enforced"])

        r_fin = self.client.post(
            "/api/v1/ceo/operations/rag/index",
            json={
                "doc_id": "rag-fin-2026",
                "department_slug": "finance",
                "title": "Finans Onay Rehberi",
                "text": "Harcama limiti 500 USD olup iletişim ceo@sirket.com üzerinden yürütülür.",
            },
        )
        self.assertEqual(r_fin.status_code, 201)
        self.assertEqual(r_fin.json()["outcome"], "INDEXED")

        r_leg = self.client.post(
            "/api/v1/ceo/operations/rag/index",
            json={
                "doc_id": "rag-leg-2026",
                "department_slug": "legal",
                "title": "Hukuk Gizlilik Notu",
                "text": "Harcama limiti uyuşmazlıklarında tahkim şartı geçerlidir.",
            },
        )
        self.assertEqual(r_leg.status_code, 201)

        # Fail-closed: retrieval_authorized=False -> 403 HOLD
        unauth = self.client.post(
            "/api/v1/ceo/operations/rag/search",
            json={
                "query": "harcama limiti",
                "allowed_departments": ["finance"],
                "retrieval_authorized": False,
            },
        )
        self.assertEqual(unauth.status_code, 403)
        self.assertEqual(unauth.json()["outcome"], "HOLD")
        self.assertEqual(unauth.json()["reason"], "RAG_RETRIEVAL_NOT_AUTHORIZED_HOLD")

        # Authorized finance-only search must NOT leak legal doc and must mask PII
        auth = self.client.post(
            "/api/v1/ceo/operations/rag/search",
            json={
                "query": "harcama limiti",
                "allowed_departments": ["finance"],
                "retrieval_authorized": True,
            },
        )
        self.assertEqual(auth.status_code, 200)
        data = auth.json()
        self.assertEqual([h["doc_id"] for h in data["hits"]], ["rag-fin-2026"])
        self.assertNotIn("ceo@sirket.com", data["hits"][0]["excerpt"])
        self.assertIn("[MASKELI_EPOSTA]", data["hits"][0]["excerpt"])
        self.assertTrue(data["untrusted_source"])
        self.assertIn("SALT OKUNUR VERİ", data["formatted_context"])

        # GET /rag/documents enforces retrieval_authorized and department ACL
        docs_denied = self.client.get("/api/v1/ceo/operations/rag/documents?departments=finance")
        self.assertEqual(docs_denied.status_code, 403)

        docs_ok = self.client.get(
            "/api/v1/ceo/operations/rag/documents?departments=finance&retrieval_authorized=true"
        )
        self.assertEqual(docs_ok.status_code, 200)
        self.assertEqual([d["doc_id"] for d in docs_ok.json()["documents"]], ["rag-fin-2026"])

    def test_scheduled_company_routines_endpoints_are_fail_closed(self) -> None:
        state_res = self.client.get("/api/v1/ceo/operations/state")
        self.assertEqual(state_res.status_code, 200)
        rs = state_res.json()["routines_summary"]
        self.assertGreaterEqual(rs["total_routines"], 3)
        self.assertFalse(rs["auto_execute"])
        self.assertTrue(rs["h01_approval_required"])
        self.assertFalse(rs["outbound_send_allowed"])

        # Create a custom routine
        created = self.client.post(
            "/api/v1/ceo/operations/routines",
            json={
                "routine_id": "custom-eng-digest",
                "title": "Mühendislik Günlük Özeti",
                "routine_kind": "department_digest",
                "department_slug": "engineering",
                "cadence": "daily",
            },
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["outcome"], "ROUTINE_CREATED")
        self.assertFalse(created.json()["auto_execute"])

        # Manual preview run produces COMPLETED_DRAFT with fail-closed locks
        run_res = self.client.post("/api/v1/ceo/operations/routines/custom-eng-digest/run")
        self.assertEqual(run_res.status_code, 200)
        run_data = run_res.json()["run"]
        self.assertEqual(run_data["status"], "COMPLETED_DRAFT")
        self.assertFalse(run_data["auto_execute"])
        self.assertTrue(run_data["h01_approval_required"])

        # Pause routine -> manual run returns SKIPPED_PAUSED
        pause_res = self.client.post(
            "/api/v1/ceo/operations/routines/custom-eng-digest/pause",
            json={"paused": True},
        )
        self.assertEqual(pause_res.status_code, 200)
        self.assertTrue(pause_res.json()["routine"]["paused"])

        skipped_res = self.client.post("/api/v1/ceo/operations/routines/custom-eng-digest/run")
        self.assertEqual(skipped_res.status_code, 200)
        self.assertEqual(skipped_res.json()["run"]["status"], "SKIPPED_PAUSED")

        # List endpoint includes routines and recent_runs
        list_res = self.client.get("/api/v1/ceo/operations/routines")
        self.assertEqual(list_res.status_code, 200)
        self.assertFalse(list_res.json()["auto_execute"])
        self.assertTrue(any(r["routine_id"] == "custom-eng-digest" for r in list_res.json()["routines"]))

    def test_playbook_builder_and_isolated_python_sandbox_endpoints(self) -> None:
        state_res = self.client.get("/api/v1/ceo/operations/state")
        self.assertEqual(state_res.status_code, 200)
        ps = state_res.json()["playbooks_summary"]
        self.assertGreaterEqual(ps["total_playbooks"], 2)
        self.assertTrue(ps["sandbox_authorization_required"])
        self.assertFalse(ps["network_access"])
        self.assertFalse(ps["filesystem_access"])

        # Direct sandbox eval: unauthorized -> 403 HOLD
        unauth = self.client.post(
            "/api/v1/ceo/operations/sandbox/eval",
            json={"code": "result = 6 * 7", "sandbox_authorized": False},
        )
        self.assertEqual(unauth.status_code, 403)
        self.assertEqual(unauth.json()["outcome"], "HOLD")

        # Direct sandbox eval: unsafe import -> 422 DENY
        unsafe = self.client.post(
            "/api/v1/ceo/operations/sandbox/eval",
            json={"code": "import os\nresult = 1", "sandbox_authorized": True},
        )
        self.assertEqual(unsafe.status_code, 422)
        self.assertEqual(unsafe.json()["outcome"], "DENY")

        # Direct sandbox eval: authorized pure calculation -> 200 OK
        ok_eval = self.client.post(
            "/api/v1/ceo/operations/sandbox/eval",
            json={
                "code": "result = round(inputs['a'] * inputs['b'], 2)",
                "inputs": {"a": 12.5, "b": 4},
                "sandbox_authorized": True,
            },
        )
        self.assertEqual(ok_eval.status_code, 200)
        self.assertEqual(ok_eval.json()["result"], 50.0)
        self.assertFalse(ok_eval.json()["network_access"])

        # Playbook dry-run requires sandbox_authorized=True
        pb_hold = self.client.post(
            "/api/v1/ceo/operations/playbooks/monthly-budget-variance/run",
            json={"inputs": {"planned_usd": 1000, "actual_usd": 800}, "sandbox_authorized": False},
        )
        self.assertEqual(pb_hold.status_code, 403)

        pb_ok = self.client.post(
            "/api/v1/ceo/operations/playbooks/monthly-budget-variance/run",
            json={"inputs": {"planned_usd": 1000, "actual_usd": 800}, "sandbox_authorized": True},
        )
        self.assertEqual(pb_ok.status_code, 200)
        self.assertEqual(pb_ok.json()["status"], "COMPLETED_DRY_RUN")
        self.assertEqual(pb_ok.json()["step_results"][0]["result"]["variance_usd"], 200.0)
        self.assertFalse(pb_ok.json()["auto_execute"])
        self.assertTrue(pb_ok.json()["h01_approval_required"])

    def test_production_readiness_gate_endpoints_fail_closed_by_default(self) -> None:
        res = self.client.get("/api/v1/ceo/operations/readiness")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["verdict"], "HOLD_PRE_PRODUCTION")
        self.assertFalse(body["production_grant"])
        self.assertFalse(body["external_custody_verified"])
        self.assertEqual(body["owner_signoffs_total"], 16)
        self.assertEqual(body["witness_criteria_total"], 4)

        # Premature H01 final signoff must fail closed with 403 HOLD
        premature = self.client.post(
            "/api/v1/ceo/operations/readiness/h01-final",
            json={"h01_principal_id": "human-ceo-h01", "evidence_sha256": "b" * 64},
        )
        self.assertEqual(premature.status_code, 403)
        self.assertEqual(premature.json()["outcome"], "HOLD")

        # Recording 1 valid owner signoff still keeps production_grant=False
        sign = self.client.post(
            "/api/v1/ceo/operations/readiness/signoff",
            json={
                "pin": "KS-C1",
                "owner_principal_id": "owner-kernel-01",
                "evidence_sha256": "c" * 64,
                "note": "KS-C1 kanıtı doğrulandı",
            },
        )
        self.assertEqual(sign.status_code, 200)
        self.assertEqual(sign.json()["outcome"], "SIGNOFF_RECORDED")
        self.assertFalse(sign.json()["production_grant"])


if __name__ == "__main__":
    unittest.main()
