"""Faz A (Stages 2, 3, 4, 5 & 8) Tests: AI CEO Autonomy Matrix (A1-A4),
IAM/ORG Hierarchy, Goal-to-Plan Auto-Classification, 2-Tier Lead->Specialist
Delegation, No-Silent-Hire A3 Escalation, and 16GB/8GB Dynamic 3B/7B Routing.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import company_session as store
from app.api.ceo_command_router import get_ceo_service, reset_ceo_service_for_tests, router as ceo_router
from app.api.company_session import CompanySession, company_session, restore, snapshot
from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.core.orchestrator.ai_ceo_autonomy import (
    AI_CEO_AGENT_ID,
    evaluate_ai_ceo_action,
)
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.engines.model_gateway.local_adapters import (
    AdapterInvocationRequest,
    DynamicLocalTieredAdapter,
    MockModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from app.main import app


class AiCeoAutonomyCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_world_service_for_tests()
        reset_ceo_service_for_tests()
        self.fixture = CompanySession(
            get_ceo_service(),
            "human-ceo-h01",
            4,
            256,
            t1_dispatch_authorized=True,
            report_skills=frozenset({"skill_analysis", "skill_report"}),
        )
        self.enterContext(patch.dict(app.dependency_overrides, {company_session: lambda: self.fixture}))
        self.client = TestClient(app)

    def test_01_all_ai_ceo_endpoints_require_session_401(self) -> None:
        with patch.dict(app.dependency_overrides, {}, clear=True):
            anon = TestClient(app)
            self.assertEqual(anon.get("/api/v1/ceo/ai-ceo/policy").status_code, 401)
            self.assertEqual(anon.post("/api/v1/ceo/ai-ceo/policy", json={"reset_defaults": True}).status_code, 401)
            self.assertEqual(anon.post("/api/v1/ceo/ai-ceo/plan", json={"goal": "Pazar analizi yap"}).status_code, 401)
            self.assertEqual(anon.post("/api/v1/ceo/ai-ceo/execute", json={"goal": "Pazar analizi yap", "mode": "mock"}).status_code, 401)
            self.assertEqual(anon.get("/api/v1/ceo/ai-ceo/briefing").status_code, 401)
            self.assertEqual(anon.get("/api/v1/ceo/ai-ceo/approval-queue").status_code, 401)
            self.assertEqual(anon.post("/api/v1/ceo/ai-ceo/proactive/trigger", json={"trigger_id": "daily_morning_routine"}).status_code, 401)

    def test_02_12_of_16_autonomy_matrix_a4_lock_and_org_hierarchy(self) -> None:
        r = self.client.get("/api/v1/ceo/ai-ceo/policy")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["selectable_total"], 16)
        self.assertEqual(body["selectable_enabled_count"], 12)

        org = body["org_hierarchy"]
        self.assertEqual(org["ai_ceo"]["agent_instance_id"], AI_CEO_AGENT_ID)
        self.assertEqual(org["departments_total"], 18)
        self.assertEqual(org["catalog_capacity_total"], 267)
        by_slug = {d["department_slug"]: d for d in org["departments"]}
        self.assertEqual(by_slug["security"]["reporting_line"], "INDEPENDENT_FROM_AI_CEO_AUDIT")
        self.assertEqual(by_slug["testing"]["reporting_line"], "INDEPENDENT_FROM_AI_CEO_AUDIT")
        self.assertEqual(by_slug["engineering"]["reporting_line"], "REPORTS_TO_AI_CEO")
        self.assertTrue(all(ia["reports_to_ai_ceo"] is False for ia in org["independent_authorities"]))

        # A4 non-delegable capabilities can NEVER be enabled even via policy update
        r_a4 = self.client.post(
            "/api/v1/ceo/ai-ceo/policy",
            json={"toggles": {"security_policy_mutation": True}},
        )
        self.assertEqual(r_a4.status_code, 403)
        self.assertIn("A4_NON_DELEGABLE_AUTHORITY_DENY", r_a4.json()["reason"])

        # AI CEO itself cannot self-escalate permissions
        with self.assertRaises(Exception) as ctx:
            self.fixture.ceo.update_ai_ceo_policy(
                actor_principal_id=AI_CEO_AGENT_ID,
                updates={"permanent_roster_change": True},
            )
        self.assertIn("AI_CEO_SELF_ESCALATION_DENY", str(ctx.exception))
        self.assertFalse(evaluate_ai_ceo_action("self_permission_expansion").allowed)

        # H01 can disable an A2 capability and persist across snapshot -> restore, then reset to 12/16
        r_upd = self.client.post(
            "/api/v1/ceo/ai-ceo/policy",
            json={"toggles": {"replan_failed_tasks": False}},
        )
        self.assertEqual(r_upd.status_code, 200, r_upd.text)
        self.assertEqual(r_upd.json()["selectable_enabled_count"], 11)

        scope = T03Scope("pilot-local", "comp-aios-hq", "TEST")
        restored = restore(json.loads(snapshot(self.fixture.ceo)), scope)
        self.assertFalse(restored.get_ai_ceo_toggles()["replan_failed_tasks"])

        r_rst = self.client.post("/api/v1/ceo/ai-ceo/policy", json={"reset_defaults": True})
        self.assertEqual(r_rst.status_code, 200)
        self.assertEqual(r_rst.json()["selectable_enabled_count"], 12)

    def test_03_auto_goal_classification_2tier_hierarchy_and_no_silent_hire_a3_escalation(self) -> None:
        initial_active = len(self.fixture.ceo.hired_catalog_map)
        self.assertEqual(initial_active, 8)

        goal = "Türkiye'deki yapay zekâ otomasyon pazarını araştır, finansal bütçe fizibilitesini çıkar ve uygulanabilir bir iş modeli oluştur."
        r_plan = self.client.post("/api/v1/ceo/ai-ceo/plan", json={"goal": goal})
        self.assertEqual(r_plan.status_code, 200, r_plan.text)
        plan = r_plan.json()
        self.assertEqual(plan["outcome"], "PLANNED")
        self.assertEqual(plan["hierarchy_waves"], 4)
        self.assertIn(plan["classification"]["worktype_id"], ("research_analysis", "excel_table_w1"))
        self.assertIn("skill_analysis", plan["classification"]["selected_skills"])
        self.assertGreaterEqual(len(plan["department_delegations"]), 1)

        # Verify strict 2-tier AI CEO -> Lead -> Specialist -> Report DAG structure
        specs = {s["task_id"]: s for s in plan["custom_task_specs"]}
        self.assertIn("t1_ai_ceo_plan", specs)
        self.assertEqual(specs["t1_ai_ceo_plan"]["depends_on"], [])
        lead_ids = [tid for tid in specs if tid.startswith("t2_lead_")]
        spec_ids = [tid for tid in specs if tid.startswith("t3_spec_")]
        self.assertGreaterEqual(len(lead_ids), 1)
        self.assertEqual(len(lead_ids), len(spec_ids))
        for lid in lead_ids:
            self.assertEqual(specs[lid]["depends_on"], ["t1_ai_ceo_plan"])
        for lid, sid in zip(lead_ids, spec_ids):
            self.assertEqual(specs[sid]["depends_on"], [lid])
        self.assertEqual(set(specs["t4_executive_report"]["depends_on"]), set(spec_ids))

        # 16 GB RAM / 8 GB VRAM safety: 7B specialist stages cap recommended concurrency to <= 2
        self.assertTrue(plan["resource_profile"]["uses_7b_specialist_tier"])
        self.assertLessEqual(plan["resource_profile"]["recommended_concurrent_quota"], 2)

        # Execute autonomously via AI CEO: NO silent DEC-22A hiring allowed; emits A3 staffing proposal instead
        r_exec = self.client.post("/api/v1/ceo/ai-ceo/execute", json={"goal": goal, "mode": "mock"})
        self.assertEqual(r_exec.status_code, 200, r_exec.text)
        exec_body = r_exec.json()
        self.assertEqual(len(self.fixture.ceo.hired_catalog_map), initial_active)
        self.assertEqual(exec_body["directive_record"]["status"], "COMPLETED")
        self.assertIsNotNone(exec_body["directive_record"]["ai_ceo_plan"])

        # Dynamic 3B/7B model selection verified across executed stages
        stage_models = {st["task_id"]: st["model_name"] for st in exec_body["directive_record"]["stages"]}
        self.assertIn("7b", stage_models["t1_ai_ceo_plan"])
        self.assertIn("3b", stage_models["t4_executive_report"])
        for sid in spec_ids:
            if any(k in sid for k in ("finance", "engineering", "security", "product", "research")):
                # specialist analysis stage uses 7B tier
                self.assertIn("7b", stage_models[sid])

        # Unhired catalog specialists produce an A3 PENDING_H01 Staffing Proposal in Decision Box
        self.assertGreaterEqual(len(exec_body["a3_escalations"]), 1)
        self.assertEqual(exec_body["a3_escalations"][0]["category"], "A3_STAFFING_PROPOSAL")
        self.assertEqual(exec_body["a3_escalations"][0]["autonomy_level"], "A3")
        self.assertEqual(exec_body["a3_escalations"][0]["status"], "PENDING_H01")

        # Disabling A2 task_assignment_and_prioritization blocks autonomous execution fail-closed (403)
        self.client.post("/api/v1/ceo/ai-ceo/policy", json={"toggles": {"task_assignment_and_prioritization": False}})
        r_blocked = self.client.post("/api/v1/ceo/ai-ceo/execute", json={"goal": goal, "mode": "mock"})
        self.assertEqual(r_blocked.status_code, 403)

    def test_04_16gb_dynamic_tiered_adapter_fallback_7b_to_3b(self) -> None:
        class Flaky7bOllama(OllamaLocalAdapter):
            def __init__(self) -> None:
                super().__init__(base_url="http://127.0.0.1:11434")
                self.calls: list[str] = []

            def list_local_models(self, *, timeout_seconds: float = 5.0) -> list[str]:
                return ["qwen2.5-coder:3b", "qwen2.5-coder:7b"]

            def invoke(self, request: AdapterInvocationRequest):
                self.calls.append(request.model_name)
                if "7b" in request.model_name:
                    raise ModelAdapterError("OLLAMA_INVOKE_FAILED_HOLD:VRAM_PRESSURE")
                return MockModelAdapter().invoke(request)

        flaky = Flaky7bOllama()
        tiered = DynamicLocalTieredAdapter(delegate=flaky)
        req = AdapterInvocationRequest(
            tenant_id="ten_a",
            project_id="proj_a",
            workitem_id="wi-1",
            task_id="t3_spec_engineering_1",
            prompt="PostgreSQL RLS mimari planı",
            model_name="qwen2.5-coder:auto-3b-7b",
            max_output_tokens=128,
        )
        res = tiered.invoke(req)
        self.assertEqual(flaky.calls, ["qwen2.5-coder:7b", "qwen2.5-coder:3b"])
        self.assertTrue(res.fallback_used)
        self.assertIn("TIER_FALLBACK_3B", res.reason)

    def test_05_t03_workitem_fence_on_ai_ceo_execute(self) -> None:
        from dataclasses import fields

        isolated_app = FastAPI()
        isolated_app.include_router(ceo_router)
        client = TestClient(isolated_app)
        scope = T03Scope("tenant", "company", "TEST")
        db = MagicMock()
        db.autocommit = False
        db.__enter__.return_value = db
        cur = db.cursor.return_value.__enter__.return_value

        def bind(ctx, digest, payload):
            values = {f.name: "sample" for f in fields(store.T03WorkItemPersistCommand)}
            for key in ("plan_revision", "creation_anchor", "org_membership_digest", "payload_digest", "fence_digest", "audit_digest"):
                values[key] = "sha256:" + "a" * 64
            values.update(
                scope=ctx.scope,
                project_id=ctx.project_id,
                request_digest=digest,
                project_revision_no=1,
                project_revision_ref="project-v1",
                policy_epoch=1,
                witness_epoch=1,
            )
            return store.T03WorkItemPersistCommand(**values)

        def persist(cur_arg, *, command, **kw):
            return auth_ctx, SimpleNamespace(
                workitem_id=command.workitem_id,
                event_id="evt-1",
                request_digest=command.request_digest,
                idempotent_replay=False,
                dispatch_allowed=False,
            )

        auth_ctx = SimpleNamespace(
            scope=scope,
            project_id="project",
            principal_kind="HUMAN",
            role_name="CEO",
            principal_id="owner",
            session_id="s1",
            authz_revision="authz-v1",
        )
        headers = {"Authorization": "Bearer synthetic"}

        with patch.object(store, "authorize_human_action_for_write", return_value=auth_ctx), \
                patch.object(store, "verify_db_clock_session_before_commit"), \
                patch.object(store, "authorize_and_persist_workitem_atomic", side_effect=persist), \
                patch.object(store, "_emit_outbox"), \
                patch.object(store, "_write_audit"):
            # Unadmitted workitem -> 202 HOLD
            cur.fetchone.side_effect = [(10,), (0, None), (11,), (100,)]
            cur.rowcount = 1
            isolated_app.state.company_policy = store.CompanyPolicy(
                lambda: db, scope, "project", "issuer", "owner", 4, 256, 40000, MagicMock(side_effect=bind),
                authorize_dispatch=lambda *a: False,
            )
            r_hold = client.post("/api/v1/ceo/ai-ceo/execute", headers=headers, json={"goal": "Bütçe sapma analizi", "mode": "mock"})
            self.assertEqual(r_hold.status_code, 202)
            self.assertEqual(r_hold.json()["outcome"], "HOLD")

            # Authorized dispatch -> 200 COMPLETED & persisted
            cur.fetchone.side_effect = [(10,), (0, None), (11,), (100,)]
            cur.rowcount = 1
            isolated_app.state.company_policy = store.CompanyPolicy(
                lambda: db, scope, "project", "issuer", "owner", 4, 256, 40000, MagicMock(side_effect=bind),
                authorize_dispatch=lambda *a: True,
                worker_capacity=4,
            )
            r_ok = client.post("/api/v1/ceo/ai-ceo/execute", headers=headers, json={"goal": "Bütçe sapma analizi", "mode": "mock"})
            self.assertEqual(r_ok.status_code, 200, r_ok.text)
            self.assertEqual(r_ok.json()["ai_ceo_plan"]["classification"]["worktype_id"], "excel_table_w1")

    def test_06_proactive_event_triggers_bounded_a1_a2_and_security_a4_escalation(self) -> None:
        # 1. All 11 triggers exposed in briefing
        r_br = self.client.get("/api/v1/ceo/ai-ceo/briefing")
        self.assertEqual(r_br.status_code, 200, r_br.text)
        br_data = r_br.json()
        self.assertEqual(len(br_data["proactive_triggers"]), 11)
        self.assertEqual(br_data["briefing"]["kpis"]["catalog_agents_total"], 267)
        self.assertEqual(br_data["briefing"]["kpis"]["departments_total"], 18)

        # 2. A1/A2 triggers execute deterministically with 0 idle LLM tokens
        for tid in (
            "daily_morning_routine",
            "deadline_approaching",
            "agent_capacity_full",
            "qa_failed",
            "budget_threshold_near",
            "department_conflict",
            "new_knowledge",
        ):
            r_tr = self.client.post(
                "/api/v1/ceo/ai-ceo/proactive/trigger",
                json={"trigger_id": tid, "context": {"subject": f"Test {tid}"}},
            )
            self.assertEqual(r_tr.status_code, 200, r_tr.text)
            ev = r_tr.json()["event"]
            self.assertEqual(ev["status"], "EXECUTED_BOUNDED")
            self.assertEqual(ev["llm_tokens_used"], 0)
            self.assertIsNone(r_tr.json()["created_decision"])

        # 3. task_failed: first retry (retry_count=0) executes bounded A2; second failure (retry_count=1) escalates to H01 A3
        r_retry_0 = self.client.post(
            "/api/v1/ceo/ai-ceo/proactive/trigger",
            json={"trigger_id": "task_failed", "context": {"subject": "Veri çekme adımı", "retry_count": 0}},
        )
        self.assertEqual(r_retry_0.status_code, 200)
        self.assertEqual(r_retry_0.json()["outcome"], "EXECUTED_BOUNDED")

        r_retry_1 = self.client.post(
            "/api/v1/ceo/ai-ceo/proactive/trigger",
            json={"trigger_id": "task_failed", "context": {"subject": "Veri çekme adımı", "retry_count": 1}},
        )
        self.assertEqual(r_retry_1.status_code, 200)
        self.assertEqual(r_retry_1.json()["outcome"], "QUEUED_FOR_H01")
        self.assertIsNotNone(r_retry_1.json()["created_decision"])
        self.assertEqual(r_retry_1.json()["created_decision"]["status"], "PENDING_H01")

        # 4. security_violation: ALWAYS escalates to Independent Security + H01 (AI CEO cannot override)
        r_sec = self.client.post(
            "/api/v1/ceo/ai-ceo/proactive/trigger",
            json={"trigger_id": "security_violation", "context": {"subject": "Yetkisiz dış alan adı denemesi"}},
        )
        self.assertEqual(r_sec.status_code, 200)
        sec_body = r_sec.json()
        self.assertEqual(sec_body["outcome"], "ESCALATED_INDEPENDENT_SECURITY")
        self.assertEqual(sec_body["event"]["target_authority"], "SECURITY_INDEPENDENT_AND_H01")
        self.assertEqual(sec_body["created_decision"]["category"], "A3_SECURITY_ESCALATION")

    def test_07_unified_h01_approval_queue_and_a3_staffing_h01_resolution(self) -> None:
        # Run a goal that emits both a DELIVERABLE_SIGNOFF and an A3_STAFFING_PROPOSAL
        goal = "Türkiye'deki yapay zekâ otomasyon pazarını araştır ve uygulanabilir bir iş modeli oluştur."
        r_exec = self.client.post("/api/v1/ceo/ai-ceo/execute", json={"goal": goal, "mode": "mock"})
        self.assertEqual(r_exec.status_code, 200, r_exec.text)
        a3_list = r_exec.json()["a3_escalations"]
        self.assertGreaterEqual(len(a3_list), 1)
        staff_dec = a3_list[0]

        # Unified queue consolidates DECISIONS + COMMS_DRAFTS + READINESS_GATE (+ ADVISOR_PROPOSALS when active)
        r_q = self.client.get("/api/v1/ceo/ai-ceo/approval-queue")
        self.assertEqual(r_q.status_code, 200, r_q.text)
        q_body = r_q.json()
        self.assertGreaterEqual(q_body["pending_count"], 2)
        source_types = {item["source_type"] for item in q_body["items"]}
        self.assertIn("DECISION", source_types)
        self.assertIn("COMMS_DRAFT", source_types)
        self.assertIn("READINESS_GATE", source_types)

        # Briefing now includes live department_flows derived from real executed stages
        r_br = self.client.get("/api/v1/ceo/ai-ceo/briefing")
        self.assertEqual(r_br.status_code, 200)
        flows = r_br.json()["briefing"]["department_flows"]
        self.assertGreaterEqual(len(flows), 1)
        self.assertTrue(all(0 <= f["progress_pct"] <= 100 for f in flows))

        # H01 explicitly approves the A3_STAFFING_PROPOSAL -> catalog specialists get hired under H01 authority
        before_hired = len(self.fixture.ceo.hired_catalog_map)
        r_res = self.client.post(
            f"/api/v1/ceo/decisions/{staff_dec['decision_id']}/resolve",
            json={
                "chosen_option": "APPROVE_A3_STAFFING",
                "expected_revision": staff_dec["revision"],
                "rationale": "H01 tarafından kalıcı uzman ataması onaylandı.",
            },
        )
        self.assertEqual(r_res.status_code, 200, r_res.text)
        resolved = r_res.json()["decision"]
        self.assertEqual(resolved["status"], "APPROVED_H01")
        self.assertGreater(len(self.fixture.ceo.hired_catalog_map), before_hired)
        self.assertTrue(len(resolved.get("hired_agent_ids") or []) >= 1)


if __name__ == "__main__":
    unittest.main()
