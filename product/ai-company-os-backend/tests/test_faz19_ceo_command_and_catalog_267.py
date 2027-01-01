"""Faz 19 Tests: Strengthened CEO Command Center, 18-Department / 267-Agent Catalog & CEO-03 Decision Box."""
from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient

from app.api.ceo_command_router import reset_ceo_service_for_tests
from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.core.orchestrator.agent_catalog_267 import DEPARTMENTS_18, MASTER_AGENT_CATALOG_267
from app.main import app


class Faz19CeoCommandAndCatalog267Tests(unittest.TestCase):
    def setUp(self) -> None:
        reset_world_service_for_tests()
        reset_ceo_service_for_tests()
        from app.api.company_session import company_session, CompanySession
        from app.api.ceo_command_router import get_ceo_service
        from unittest.mock import patch
        fixture = CompanySession(get_ceo_service(), "human-ceo-h01", 8, 256)
        self.enterContext(patch.dict(app.dependency_overrides, {company_session: lambda: fixture}))
        self.client = TestClient(app)

    def test_01_exact_267_agents_across_18_departments_and_ceo_summary(self) -> None:
        self.assertEqual(len(MASTER_AGENT_CATALOG_267), 267)
        self.assertEqual(len(DEPARTMENTS_18), 18)
        self.assertEqual(len({a["catalog_id"] for a in MASTER_AGENT_CATALOG_267}), 267)

        r = self.client.get("/api/v1/ceo/summary")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["catalog_agents_total"], 267)
        self.assertEqual(data["departments_total"], 18)
        self.assertEqual(data["active_office_agents"], 8)
        self.assertEqual(data["active_floors"], 3)
        self.assertEqual(data["pending_decisions_count"], 2)
        self.assertFalse(data["spend_allowed"])
        self.assertFalse(data["external_egress"])

        dept_counts = {d["slug"]: d["catalog_count"] for d in data["departments"]}
        self.assertEqual(dept_counts["engineering"], 65)
        self.assertEqual(dept_counts["marketing"], 37)
        self.assertEqual(dept_counts["sales"], 9)
        self.assertEqual(dept_counts["design"], 10)
        self.assertEqual(dept_counts["support"], 6)
        self.assertEqual(dept_counts["finance"], 5)
        self.assertEqual(sum(dept_counts.values()), 267)

    def test_02_catalog_search_department_filter_pagination_and_dec22a_hire(self) -> None:
        r_eng = self.client.get("/api/v1/ceo/catalog/agents", params={"department": "engineering", "page": 1, "page_size": 24})
        self.assertEqual(r_eng.status_code, 200)
        d_eng = r_eng.json()
        self.assertEqual(d_eng["filtered_total"], 65)
        self.assertEqual(len(d_eng["items"]), 24)
        self.assertEqual(d_eng["total_pages"], 3)

        r_kvkk = self.client.get("/api/v1/ceo/catalog/agents", params={"q": "KVKK"})
        self.assertEqual(r_kvkk.status_code, 200)
        self.assertGreaterEqual(r_kvkk.json()["filtered_total"], 1)
        kvkk_id = r_kvkk.json()["items"][0]["catalog_id"]

        # Hiring onto PLANNED floor-3 rejected fail-closed (409)
        r_bad_floor = self.client.post(
            f"/api/v1/ceo/catalog/agents/{kvkk_id}/hire",
            json={"target_floor_id": "floor-3", "approver_principal_id": "human-ceo-h01"},
        )
        self.assertEqual(r_bad_floor.status_code, 409)
        self.assertEqual(r_bad_floor.json()["reason"], "TARGET_FLOOR_NOT_ACTIVE_DENY")

        # Hiring without approver rejected (403)
        r_no_app = self.client.post(
            f"/api/v1/ceo/catalog/agents/{kvkk_id}/hire",
            json={"target_floor_id": "floor-2", "approver_principal_id": ""},
        )
        self.assertEqual(r_no_app.status_code, 403)

        # Valid DEC-22A hire onto active floor-2
        r_hire = self.client.post(
            f"/api/v1/ceo/catalog/agents/{kvkk_id}/hire",
            json={"target_floor_id": "floor-2", "approver_principal_id": "human-ceo-h01", "reason": "kvkk_review"},
        )
        self.assertEqual(r_hire.status_code, 201, r_hire.text)
        hd = r_hire.json()
        self.assertTrue(hd["dec22a_admitted"])
        self.assertEqual(hd["floor_id"], "floor-2")
        self.assertFalse(hd["spend_allowed"])

        # Active agent count incremented from 8 -> 9
        r_sum = self.client.get("/api/v1/ceo/summary")
        self.assertEqual(r_sum.json()["active_office_agents"], 9)

    def test_03_ceo_directive_dispatch_and_ceo03_decision_box_uat31_guard(self) -> None:
        r_rec = self.client.post(
            "/api/v1/ceo/catalog/recommend",
            json={"directive": "PostgreSQL güvenliği, SEO büyüme ve SaaS bütçe planı", "limit": 6},
        )
        self.assertEqual(r_rec.status_code, 200)
        self.assertEqual(r_rec.json()["count"], 6)

        # Dispatch directive (mock mode) -> automatically creates a CEO-03 decision item
        r_dir = self.client.post(
            "/api/v1/ceo/directives/dispatch",
            json={
                "directive": "Yeni SaaS sürümü için mühendislik ve finans özetini hazırla.",
                "priority": "STRATEGIC",
                "blueprint": "multi_floor_company",
                "mode": "mock",
            },
        )
        self.assertEqual(r_dir.status_code, 200, r_dir.text)
        dd = r_dir.json()
        dec_id = dd["decision_box_item"]["decision_id"]
        self.assertEqual(dd["decision_box_item"]["status"], "PENDING_H01")
        self.assertFalse(dd["decision_box_item"]["auto_signed"])

        # Missing rationale rejected (422)
        r_no_rat = self.client.post(
            f"/api/v1/ceo/decisions/{dec_id}/resolve",
            json={"chosen_option": "APPROVE_DELIVERABLE", "expected_revision": 1, "rationale": ""},
        )
        self.assertEqual(r_no_rat.status_code, 422)

        # UAT31 stale revision rejected (409)
        r_stale = self.client.post(
            f"/api/v1/ceo/decisions/{dec_id}/resolve",
            json={"chosen_option": "APPROVE_DELIVERABLE", "expected_revision": 99, "rationale": "Stale test"},
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertIn("DECISION_STALE_REVISION_CONFLICT", r_stale.json()["reason"])

        # Explicit H01 resolution succeeds
        r_ok = self.client.post(
            f"/api/v1/ceo/decisions/{dec_id}/resolve",
            json={"chosen_option": "APPROVE_DELIVERABLE", "expected_revision": 1, "rationale": "H01 inceleme onayı"},
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertEqual(r_ok.json()["decision"]["status"], "APPROVED_H01")
        self.assertEqual(r_ok.json()["decision"]["revision"], 2)

        # Second resolution rejected (409)
        r_dup = self.client.post(
            f"/api/v1/ceo/decisions/{dec_id}/resolve",
            json={"chosen_option": "APPROVE_DELIVERABLE", "expected_revision": 2, "rationale": "Duplicate"},
        )
        self.assertEqual(r_dup.status_code, 409)

    @unittest.skipUnless(os.environ.get("AIOS_LIVE_OLLAMA_TEST") == "1", "AIOS_LIVE_OLLAMA_TEST!=1")
    def test_04_ceo_directive_live_local_ollama_qwen(self) -> None:
        r = self.client.post(
            "/api/v1/ceo/directives/dispatch",
            json={
                "directive": "AI Company OS 267 ajan kataloğu ve çok katlı mimari için 2 cümlelik yönetici özeti yaz.",
                "priority": "STRATEGIC",
                "blueprint": "core_4",
                "mode": "ollama",
                "model_name": "qwen2.5-coder:3b",
                "max_output_tokens_per_stage": 48,
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        dr = r.json()["directive_record"]
        self.assertTrue(dr["all_real_local_model"])
        self.assertFalse(dr["any_mock_used"])
        self.assertEqual(dr["qa_verdict"]["verdict"], "PASS")
        self.assertGreater(dr["total_tokens"], 0)

    def test_05_dynamic_team_and_dag_across_18_departments(self) -> None:
        # Roster changes require a separate decision. Dispatch cannot admit its own team.
        from app.api.ceo_command_router import get_ceo_service
        ceo = get_ceo_service()
        ceo.hire_department_leads(approver_principal_id="human-ceo-h01", per_department=3)
        admitted = dict(ceo.hired_catalog_map)
        r = self.client.post(
            "/api/v1/ceo/directives/dispatch",
            json={
                "directive": "Pazarlama lansmanı, güvenlik kvkk denetimi ve finans bütçe planını hazırla",
                "priority": "STRATEGIC",
                "blueprint": "dynamic",
                "mode": "mock",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        wf = body["workflow_run"]
        self.assertEqual(wf["blueprint"], "dynamic")
        self.assertEqual(wf["qa_verdict"]["verdict"], "PASS")
        self.assertGreaterEqual(len(wf["stages"]), 3)
        self.assertGreaterEqual(wf["wave_count"], 3)
        depts = set(wf["departments_touched"])
        self.assertTrue({"dept-marketing", "dept-finance"}.issubset(depts))
        self.assertFalse({"dept-security", "dept-testing", "dept-qa"} & depts)
        self.assertEqual(admitted, ceo.hired_catalog_map)

    def test_06_hire_all_267_catalog_agents_idempotent_across_18_departments(self) -> None:
        r1 = self.client.post(
            "/api/v1/ceo/catalog/hire-all",
            json={"reason": "test_activate_all_267"},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        body1 = r1.json()
        self.assertEqual(body1["outcome"], "HIRED_ALL_CATALOG_267")
        self.assertEqual(body1["total_active_in_office"], 267)
        self.assertEqual(body1["hired_count"], 259)
        self.assertEqual(body1["skipped_already_active"], 8)
        self.assertEqual(body1["departments_active_count"], 18)
        self.assertEqual(sum(body1["by_department"].values()), 267)
        self.assertFalse(body1["spend_allowed"])
        self.assertFalse(body1["external_egress"])

        # Idempotent second call: zero new hires, still exact 267 active
        r2 = self.client.post(
            "/api/v1/ceo/catalog/hire-all",
            json={"reason": "test_activate_all_267_repeat"},
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        body2 = r2.json()
        self.assertEqual(body2["hired_count"], 0)
        self.assertEqual(body2["total_active_in_office"], 267)

        # Office overview reflects all 267 live public agents
        ov = self.client.get("/api/v1/office/world/overview")
        self.assertEqual(ov.status_code, 200, ov.text)
        self.assertEqual(ov.json()["visible_agent_count"], 267)


if __name__ == "__main__":
    unittest.main()
