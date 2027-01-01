"""Isolated company-session, roster and model tests. No external provider or DB."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.ceo_command_router import router, reset_ceo_service_for_tests
from app.api.company_session import CompanySession, company_session
from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError
from app.core.orchestrator.multi_agent_system import _build_stage_prompt
from app.core.orchestrator.team_coordination import DEPTS, OPERATIONS
from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter


class CoordinationTest(unittest.TestCase):
    def setUp(self):
        reset_world_service_for_tests()
        self.ceo = reset_ceo_service_for_tests()
        self.session = CompanySession(self.ceo, "human-ceo-h01", 4, 256, t1_dispatch_authorized=True)
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[company_session] = lambda: self.session
        self.client = TestClient(app)

    def post(self, resource, goal, **params):
        return self.client.post("/api/v1/ceo/ai-ceo/" + resource, json=dict(goal=goal, mode="mock", **params))

    def plan(self, goal, **opts):
        return self.ceo.plan_goal_as_ai_ceo(goal=goal, **opts)

    def test_all_department_prompts_are_distinct_from_audit(self):
        for slug in DEPTS:
            for kind, marker in (("lead_", "Müdür olarak"), ("analysis_", "Uzman olarak")):
                prompt = _build_stage_prompt(kind + slug, "Deneme", "teslim girdisi")
                self.assertIn(marker, prompt)
                self.assertIn("teslim girdisi", prompt)
                self.assertNotIn("QA Kanıt İnceleyicisi", prompt)
        with self.assertRaises(ExecutionCoordinatorError):
            _build_stage_prompt("lead_unknown", "Deneme", "")
        self.assertIn("QA Kanıt", _build_stage_prompt("qa_summary", "Deneme", ""))

    def test_mixed_intent_and_external_effects_never_granted(self):
        p = self.plan("Oyun sekmesi ekle, canlı online oynayabilsin herkes")
        c = p["classification"]
        self.assertEqual(c["worktype_id"], "GAME_DEV")
        self.assertIn("ADD_FEATURE", c["operations"])
        self.assertIn("A3_EXTERNAL_PUBLISH", c["approval_flags"])
        self.assertFalse(p["external_egress"] or p["spend_allowed"])
        self.assertEqual(self.plan("Şu projeyi ekle, şurayı kaldır")["classification"]["operations"],
                         ["ADD_FEATURE", "REMOVE_SAFE"])
        self.assertEqual(self.plan("Yeni bir oyun yap")["classification"]["project_mode"], "NEW_PROJECT_FACTORY")
        self.assertEqual(self.plan("Yeni bir oyunun sadece mimarisini yaz")["classification"]["operations"],
                         ["ARCHITECT_ONLY"])

    def test_capacity_never_truncates_roster(self):
        self.ceo.hire_all_catalog_agents()
        self.assertEqual(len(self.ceo.hired_catalog_map), 267)
        goal = "Tüm ajanlar proje planı hazırlasın"
        one = self.plan(goal, max_parallel=1)
        many = self.plan(goal, max_parallel=8)
        self.assertEqual(one["custom_task_specs"], many["custom_task_specs"])
        self.assertEqual(set(one["classification"]["target_departments"]), OPERATIONS)
        self.assertLessEqual(many["resource_profile"]["recommended_concurrent_quota"], 2)
        scheduled = {s["agent_id"] for s in one["custom_task_specs"]}
        self.assertEqual(len(scheduled), 240)
        wf = self.ceo.execute_goal_as_ai_ceo(
            goal=goal, max_parallel=1, router=LocalModelGatewayRouter(primary=MockModelAdapter()),
            model_name="mock-v1")["workflow_run"]
        self.assertEqual(wf["wave_count"], len(one["custom_task_specs"]))
        self.assertEqual({s["agent_instance_id"] for s in wf["stages"]}, scheduled)
        self.assertEqual(wf["qa_verdict"]["verdict"], "PASS")
        self.assertTrue(all(s["is_mock"] for s in wf["stages"]))
        self.assertFalse(one["execution_holds"])
        for a in scheduled:
            self.assertNotIn(self.ceo.world.agents[a]["department_id"], {"dept-security", "dept-testing", "dept-qa"})

    def test_full_handoff_preserves_lead_and_previous_specialist(self):
        self.ceo.hire_all_catalog_agents()
        plan = self.plan("Tüm ajanlar sırayla işi devretsin", max_parallel=1)
        self.assertEqual(plan["routing"]["interaction"], "handoff")
        leaders = {t["department_slug"]:t["lead_task_id"] for t in plan["department_delegations"]}
        stages, peers, links = {}, {}, 0
        for task in plan["custom_task_specs"]:
            deps = task["depends_on"]
            self.assertTrue(set(deps) <= stages.keys())
            role, _, dep = task["stage_kind"].partition("_")
            if role == "analysis":
                self.assertEqual(deps[0], leaders[dep])
                if dep in peers:
                    self.assertEqual(deps[1:], [peers[dep]])
                    self.assertNotEqual(stages[deps[1]]["agent_id"], task["agent_id"])
                    links += 1
                peers[dep] = task["task_id"]
            elif role == "accept":
                self.assertEqual(stages[deps[-1]]["stage_kind"].partition("_")[0], "offer")
            stages[task["task_id"]] = task
        self.assertEqual(links, 206)
        self.assertEqual(set(peers), OPERATIONS)
        producers = {s["agent_id"] for s in stages.values()}
        independent = {aid for aid in self.ceo.hired_catalog_map.values()
                       if self.ceo.world.agents[aid]["department_id"] in {"dept-testing","dept-qa","dept-security"}}
        self.assertFalse(producers & independent)
        self.assertEqual((len(producers), len(independent), len(producers | independent)), (240, 27, 267))

    def test_scope_validation_and_no_silent_admission(self):
        before = dict(self.ceo.hired_catalog_map)
        for routing in ({"mode":"department", "target":"security"},
                        {"mode":"department", "target":"testing"},
                        {"mode":"specialist","target":"cat-testing-core-qa-auditor"},
                        {"mode":"specialist","target":"cat-engineering-python-fastapi"},
                        {"target":"engineering"}, {"interaction":"endless"}, {"approver":"H01"}):
            with self.subTest(routing=routing):
                self.assertIn(self.post("execute", "API tasarla", routing=routing).status_code, (403, 422))
        for goal in ("Güvenlik denetimi ve yetki kontrolü yap", "Test ve kalite", "Finans bütçesi"):
            r = self.post("execute", goal)
            self.assertEqual(r.status_code, 409, r.text[:145])
        self.assertEqual(before, self.ceo.hired_catalog_map)
        self.assertFalse(self.ceo.world.workflow_runs)

    def test_one_round_real_dependency_inputs_and_no_same_person_debate(self):
        captured = {}
        original = MockModelAdapter.invoke

        def invoke(adapter, request):
            captured[request.task_id] = request.prompt
            return original(adapter, request)

        with patch.object(MockModelAdapter, "invoke", invoke):
            result = self.post("execute", "API ile pazar araştırması bulgularını tartış")
        self.assertEqual(result.status_code, 200, result.text[:160])
        body = result.json()
        wf = body["workflow_run"]
        plan = body["directive_record"]["ai_ceo_plan"]
        self.assertTrue(wf["any_mock_used"])
        self.assertEqual(wf["qa_verdict"]["verdict"], "PASS")
        self.assertEqual(plan["routing"]["interaction"], "discussion")
        rows = {r["task_id"]: r for r in wf["stages"]}
        actions = [r["stage_kind"].split("_")[0] for r in rows.values()]
        self.assertEqual(actions, ["plan","lead","analysis","offer","accept","analysis","offer","challenge","reply","conclude","report"])
        self.assertEqual(len(captured), len(plan["coordination"]))
        for task, row in rows.items():
            for dep in row["depends_on"]:
                self.assertLess(rows[dep]["wave"], row["wave"])
                self.assertIn(rows[dep]["output_text"], captured[task])
        participants = [s["agent_instance_id"] for s in rows.values() if s["stage_kind"].startswith(("challenge_", "reply_"))]
        self.assertEqual(len(set(participants)), 2)
        self.assertEqual(body["decision_box_item"]["status"], "PENDING_H01")

    def test_specialist_and_peer_handoff(self):
        self.ceo.hire_catalog_agent(catalog_id="cat-engineering-python-fastapi", target_floor_id="floor-1")
        route = dict(mode="specialist", target="cat-engineering-python-fastapi", interaction="handoff")
        r = self.post("execute", "API işini devret", routing=route)
        self.assertEqual(r.status_code, 200, r.text[:170])
        data = r.json()
        team = data["ai_ceo_plan"]["department_delegations"][0]
        self.assertEqual(team["specialist_catalog_id"], route["target"])
        steps = data["workflow_run"]["stages"]
        peer = next(s for s in steps if s["stage_kind"] == "peer_engineering")
        self.assertIn(team["specialist_task_id"], peer["depends_on"])
        self.assertNotEqual(team["assigned_specialist_agent_id"], peer["agent_instance_id"])

    def test_meeting_toggle_and_revoked_grant_block_before_invocation(self):
        route = dict(mode="department", target="engineering", interaction="discussion")
        with patch.object(MockModelAdapter, "invoke", side_effect=AssertionError("model reached")):
            with patch.object(type(self.ceo), "get_ai_ceo_toggles", return_value={"internal_coordination_meeting":False}):
                self.assertEqual(self.post("execute","API tasarla", routing=route).status_code, 403)
            self.ceo.world.agents["agent-engineer-0"]["grant_active"] = False
            self.assertEqual(self.post("execute","API tasarla", routing=route).status_code, 409)

    def test_api_manual_worktype_and_ceo_share_schedule(self):
        goal = "API ve pazar araştırması"
        expected = self.plan(goal)["custom_task_specs"]
        for title in (goal, "[WorkType:research_analysis] " + goal):
            r = self.client.post("/api/v1/ceo/directives/dispatch",json={
                "directive":title, "blueprint":"dynamic_delegation", "mode":"mock", "concurrent_run_quota":1})
            self.assertEqual(r.status_code, 200, r.text[:155])
            self.assertEqual(r.json()["ai_ceo_plan"]["custom_task_specs"], expected)
            self.assertTrue(all(w["parallel_tasks"] == 1 for w in r.json()["workflow_run"]["waves"]))

    def test_mid_handoff_revocation_stops_before_sender_exposes_data(self):
        original = MockModelAdapter.invoke
        calls = []

        def revoke(adapter, req):
            calls.append(req.task_id)
            self.ceo.world.agents["agent-backend-eng-1"]["grant_active"] = False
            return original(adapter, req)

        with patch.object(MockModelAdapter, "invoke", revoke):
            response = self.post("execute", "API tasarla", routing={"interaction":"discussion"})
        self.assertEqual(response.json()["reason"], "HANDOFF_GRANT_OR_PLACEMENT_CHANGED")
        self.assertEqual(calls, ["t1_ai_ceo_plan"])
        self.assertEqual(self.ceo.directives, [])

    def test_disagreement_cannot_be_approved_as_complete(self):
        original = MockModelAdapter.invoke

        def disagree(adapter, req):
            result = original(adapter, req)
            if "_conclude_" in req.task_id:
                return replace(result, output_text="[H01] Teslim ölçütü belirsiz.")
            return result

        with patch.object(MockModelAdapter, "invoke", disagree):
            response = self.post("execute", "API seçeneklerini tartış")
        self.assertEqual(response.status_code, 200, response.text[:165])
        decision = response.json()["decision_box_item"]
        self.assertEqual(decision["risk_level"], "HIGH")
        self.assertNotIn("APPROVE_DELIVERABLE", [opt["id"] for opt in decision["options"]])
        r = self.client.post(f"/api/v1/ceo/decisions/{decision['decision_id']}/resolve", json={
            "chosen_option":"APPROVE_DELIVERABLE", "expected_revision":1, "rationale":"inceleme"})
        self.assertEqual(r.status_code, 409, r.text[:130])
        self.assertEqual(r.json()["reason"], "UNRESOLVED_TEAM_DECISION")

    def test_multi_department_actual_window(self):
        self.ceo.hire_department_leads(per_department=3)
        r = self.post("execute","API tasarım finans oyun pazarlama ve pazar araştırması")
        self.assertEqual(r.status_code, 200, r.text[:180])
        self.assertGreater(len(r.json()["ai_ceo_plan"]["department_delegations"]), 3)
        self.assertLessEqual(max(w["parallel_tasks"] for w in r.json()["workflow_run"]["waves"]), 2)

    def test_canonical_8_verbs_and_review_stage_prompt(self):
        from app.core.orchestrator.team_coordination import COLLABORATION_VERBS
        self.assertEqual(
            COLLABORATION_VERBS,
            ("DELEGATE", "HANDOFF", "REQUEST_SUPPORT", "DISCUSS", "REVIEW", "CHALLENGE", "ESCALATE", "RESUME"),
        )
        self.assertIn("kalite, kapsam ve tutarlılık", _build_stage_prompt("review_engineering", "Deneme", "kod"))
        plan = self.plan("API seçeneklerini tartış", routing={"interaction": "discussion"})
        verbs = {e.get("verb") for e in plan["coordination"]}
        self.assertTrue({"DELEGATE", "CHALLENGE", "DISCUSS", "REVIEW"} <= verbs)
