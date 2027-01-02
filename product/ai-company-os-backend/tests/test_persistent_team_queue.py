"""Synthetic tests. The fake provider retains is_mock=True in every response."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.ceo_command_router import reset_ceo_service_for_tests, router
from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.api.company_session import CompanySession, snapshot, restore, company_session, T03Scope
from app.core.orchestrator.persistent_team_queue import create_job, control, advance
from app.engines.model_gateway.local_adapters import MockModelAdapter, LocalModelGatewayRouter, ModelAdapterError
from app.engines.model_gateway.queue_models import LocalProfile, LocalProfiles
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError


class Script(MockModelAdapter):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.lines = {}

    def invoke(self, request):
        self.calls.append(request)
        result = super().invoke(request)
        return replace(result, output_text=self.lines.get(request.task_id, result.output_text))


class FixtureProfiles(LocalProfiles):
    def __init__(self):
        super().__init__()
        self.script = Script()

    def gateway(self, name, pinned, model):
        return LocalModelGatewayRouter(primary=self.script)


class TestPersistentQueue(unittest.TestCase):
    def setUp(self):
        reset_world_service_for_tests()
        self.ceo=reset_ceo_service_for_tests()
        self.s=CompanySession(self.ceo,"h01",2,128,workitem_id="q1",t1_dispatch_authorized=True)
        self.scope=T03Scope("pilot-local","comp-aios-hq","TEST")
        self.profiles=FixtureProfiles()
        self.script=self.profiles.script

    def put(self, goal="API geliştirme", ident="q1", routing=None):
        self.s.workitem_id=ident
        return create_job(self.s,self.profiles,goal,routing,"auto",40000)

    def tick(self, j):
        self.s.workitem_id="receipt-"+str(j["version"])
        return advance(self.s,self.profiles,j["id"],j["version"],40000)

    def restart(self):
        self.ceo=restore(json.loads(snapshot(self.ceo)),self.scope)
        self.s.ceo=self.ceo

    def drain(self, j):
        while j["state"]=="READY":
            self.restart()
            out=self.tick(j)
            j=out["job"]
        return out

    def test_restart_fifo_pause_cancel_and_stale_replay(self):
        first=self.put()
        second=self.put(ident="q2")
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_FIFO"):
            self.tick(second)
        updated=self.tick(first)["job"]
        self.restart()
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_STALE_VERSION"):
            self.tick(first)
        paused=control(self.s,"q1",updated["version"],"pause")
        self.restart()
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_NOT_READY"):
            self.tick(paused)
        self.assertEqual(control(self.s,"q2",1,"cancel")["state"],"CANCELLED")
        done=self.drain(control(self.s,"q1",paused["version"],"resume"))
        self.assertEqual(done["job"]["state"],"COMPLETED")
        self.assertEqual(done["job"]["models"],{"qwen2.5-coder:3b":1,"qwen2.5-coder:7b":3})
        self.assertEqual(len({c.task_id for c in self.script.calls}),len(self.script.calls))
        self.assertEqual(self.ceo.world.budget_ledger["company_spent_micro_usd"],done["job"]["spent"])
        self.assertEqual(len(self.ceo.world.workflow_runs),1)
        self.assertEqual(len(self.ceo.directives),1)
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_NOT_READY"):
            self.tick(done["job"])

    def test_support_request_goes_via_both_leads_and_returns(self):
        job=self.put("API ve pazar araştırması")
        task=next(s for s in self.ceo.world.team_queue[0]["plan"]["custom_task_specs"]
                  if s["stage_kind"]=="analysis_engineering")
        self.script.lines[task["task_id"]]="DESTEK research\nÖrnek iste"
        out=self.drain(job)
        event=out["job"]["requests"][0]
        self.assertEqual((event["source"],event["target"],event["action"]),("engineering","research","SUPPORT"))
        stages=out["directive_record"]["stages"]
        follow=[s for s in stages if s["task_id"].startswith("assist_")]
        self.assertEqual([s["stage_kind"] for s in follow],["offer_engineering","accept_research","peer_research",
                                                            "conclude_research","conclude_engineering","reply_engineering"])
        self.assertEqual(follow[-1]["agent_instance_id"],task["agent_id"])
        self.assertIn(follow[-1]["output_text"],self.script.calls[-1].prompt)
        self.assertEqual(out["job"]["total"],12)

    def test_in_department_handoff_creates_peer_task(self):
        self.ceo.hire_catalog_agent(catalog_id="cat-engineering-python-fastapi",target_floor_id="floor-1")
        j=self.put()
        self.script.lines["t3_spec_engineering_1"]="DEVIR engineering\nBileşeni aktar"
        out=self.drain(j)
        event=out["job"]["requests"][0]
        self.assertEqual(event["action"],"HANDOFF")
        self.assertNotEqual(event["recipient"],event["sender"])
        self.assertEqual(sum(s["stage_kind"]=="peer_engineering" for s in out["directive_record"]["stages"]),1)

    def test_forbidden_or_disabled_transfer_cannot_get_approval(self):
        j=self.put()
        self.script.lines["t3_spec_engineering_1"]="DESTEK security\nKapsam dışı"
        out=self.drain(j)
        self.assertEqual(out["job"]["state"],"REVISION_REQUIRED")
        self.assertEqual(out["job"]["requests"],[])
        self.assertNotIn("APPROVE_DELIVERABLE",[o["id"] for o in out["decision_box_item"]["options"]])

    def test_revocation_and_snapshot_tamper(self):
        j=self.tick(self.put())["job"]
        self.restart()
        self.s.t1_dispatch_authorized=False
        with self.assertRaisesRegex(MultiFloorEngineError,"DISPATCH_ADMISSION_REQUIRED"):
            self.tick(j)
        self.s.t1_dispatch_authorized=True
        self.ceo.world.team_queue[0]["records"][0]["output_text"]="changed"
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_RESULT_MISMATCH"):
            self.tick(j)
        self.assertEqual(len(self.script.calls),1)

    def test_new_local_profile_pinning_and_fake_rejection(self):
        registry=LocalProfiles({"custom":LocalProfile("Other","other:small","other:large",MockModelAdapter)})
        desc=registry.resolve("custom").describe()
        self.assertEqual(registry.resolve("custom").for_stage({"compute_tier":"SPECIALIST_7B"}),"other:large")
        with self.assertRaisesRegex(ModelAdapterError,"PROFILE_CHANGED"):
            registry.gateway("custom",dict(desc,expert="different"),"other:small")
        with self.assertRaisesRegex(ModelAdapterError,"PROFILE_UNAVAILABLE"):
            registry.resolve("https://example.invalid")
        j=create_job(self.s,registry,"API örneği",None,"custom",40000)
        with self.assertRaisesRegex(ModelAdapterError,"LOCAL_MODEL_MISMATCH"):
            advance(self.s,registry,j["id"],j["version"],40000)

    def test_api_permissions_and_owner_binding(self):
        app=FastAPI()
        app.include_router(router)
        app.state.team_models=self.profiles
        client=TestClient(app)
        url="/api/v1/ceo/ai-ceo/queue"
        self.assertEqual(client.get(url).status_code,401)
        app.dependency_overrides[company_session]=lambda:self.s
        payload={"action":"enqueue","directive":"API incele"}
        self.s.hold=True
        self.assertEqual(client.post(url+"/dispatch",json=payload).status_code,202)
        self.s.hold=False
        self.assertEqual(client.post(url+"/dispatch",json={**payload,"url":"outside"}).status_code,422)
        self.assertEqual(client.post(url+"/dispatch",json=payload).status_code,201)
        self.s.principal="other"
        self.assertEqual(client.get(url).json()["jobs"],[])
        self.assertEqual(client.post(url+"/control",json=dict(action="pause",id="q1",version=1)).status_code,404)

    def test_cycle_and_policy_are_bounded(self):
        j=self.put("API ve pazar araştırması")
        for t in self.ceo.world.team_queue[0]["plan"]["custom_task_specs"]:
            if t["stage_kind"]=="analysis_engineering":
                self.script.lines[t["task_id"]]="DESTEK research\nSoru"
            if t["stage_kind"]=="analysis_research":
                self.script.lines[t["task_id"]]="DESTEK engineering\nYanıt"
        out=self.drain(j)
        self.assertEqual(len(out["job"]["requests"]),1)
        self.assertEqual(out["job"]["issue"],"QUEUE_REQUEST_DENIED")
        self.assertEqual(out["job"]["state"],"REVISION_REQUIRED")

    def test_server_batch_rechecks_every_step_and_stops_after_lost_grant(self):
        app=FastAPI()
        app.include_router(router)
        app.state.team_models=self.profiles
        j=self.put()
        pending=self.put(ident="q2")
        url="/api/v1/ceo/ai-ceo/queue"
        client=TestClient(app)
        body={"id":j["id"],"version":1}
        self.assertEqual(client.post(url+"/run",json=body).status_code,401)
        calls=[]
        from fastapi import Request
        def session(request:Request):
            if request.url.path.endswith("/dispatch"):
                calls.append(request.url.path)
                self.s.workitem_id="receipt-"+str(len(calls))
                self.s.t1_dispatch_authorized=len(calls)!=2
            return self.s
        app.dependency_overrides[company_session]=session
        client.headers["Authorization"]="Bearer test-in-memory"
        self.assertEqual(client.post(url+"/run",json={**body,"id":pending["id"]}).status_code,409)
        self.assertEqual(client.post(url+"/run",json=body).status_code,200)
        state=client.get(url).json()
        self.assertFalse(state["running"])
        self.assertEqual([i["done"] for i in state["jobs"]],[1,0])
        self.assertEqual(len(calls),2)
        self.assertEqual(len(self.script.calls),1)
        self.assertEqual(client.post(url+"/run",json=body).status_code,409)
        self.assertEqual(client.post(url+"/run",json={**body,"version":2}).status_code,200)
        self.assertEqual([i["state"] for i in client.get(url).json()["jobs"]],["COMPLETED","COMPLETED"])
        self.assertEqual(len(self.script.calls),8)
        result=client.get(url,params={"result_id":j["id"]}).json()["directive_record"]
        self.assertEqual(len({s["dispatch_receipt"] for s in result["stages"]}),4)
        self.s.principal="other"
        self.assertEqual(client.get(url,params={"result_id":j["id"]}).status_code,404)

    def test_agent_sees_only_valid_actions_and_must_explain_request(self):
        j=self.put()
        self.script.lines["t3_spec_engineering_1"]="DESTEK engineering"
        final=self.drain(j)
        msg=self.script.calls[2].prompt
        self.assertIn("DESTEK engineering",msg)
        self.assertNotIn("DEVIR engineering",msg)
        self.assertNotIn("DESTEK security",msg)
        self.assertEqual(final["job"]["requests"],[])
        self.assertEqual(final["job"]["state"],"REVISION_REQUIRED")

    def test_capacity_and_cancel_free_slot(self):
        for n in range(16):
            self.put(ident=f"item-{n}")
        with self.assertRaisesRegex(MultiFloorEngineError,"QUEUE_CAPACITY"):
            self.put(ident="overflow")
        control(self.s,"item-0",1,"cancel")
        self.assertEqual(self.put(ident="new")["state"],"READY")

    def test_markdown_h01_escalation_tag_and_playbook_and_proactive_briefing(self):
        j = create_job(
            self.s,
            self.profiles,
            "API seçeneklerini tartış",
            {"mode": "auto", "target": "", "interaction": "discussion"},
            "auto",
            40000,
            available_playbooks=[{"playbook_id": "pb-eng", "title": "Mühendislik Kalite Akışı", "department_slug": "engineering"}],
        )
        self.assertEqual(
            self.ceo.world.team_queue[0]["plan"]["classification"]["matched_playbook"]["playbook_id"],
            "pb-eng",
        )
        for variant in ("**[H01]** İki ekip arasında mimari anlaşmazlık var.", "- **[h01]** Yetki kararı bekleniyor."):
            with self.subTest(variant=variant):
                self.setUp()
                job = self.put("API seçeneklerini tartış", ident="q-md")
                conclude_id = next(
                    s["task_id"]
                    for s in self.ceo.world.team_queue[0]["plan"]["custom_task_specs"]
                    if s["stage_kind"].startswith("conclude_")
                )
                self.script.lines[conclude_id] = variant
                out = self.drain(job)
                self.assertEqual(out["job"]["state"], "REVISION_REQUIRED")
                self.assertNotIn("APPROVE_DELIVERABLE", [o["id"] for o in out["decision_box_item"]["options"]])
                self.assertGreaterEqual(len(self.ceo._proactive_log()), 1)

    def test_budget_exhaustion_pauses_job_and_topup_resumes(self):
        j = self.put("API geliştirme", ident="q-budget")
        # Force job budget to match spent after step 1
        out1 = self.tick(j)
        job_row = self.ceo.world.team_queue[0]
        job_row["budget"] = job_row["spent"]
        self.s.workitem_id = "receipt-exhaust"
        paused_out = advance(self.s, self.profiles, job_row["id"], job_row["version"], 40000)
        self.assertTrue(paused_out["budget_paused"])
        self.assertEqual(paused_out["job"]["state"], "PAUSED")
        self.assertEqual(paused_out["job"]["issue"], "QUEUE_BUDGET_EXHAUSTED")
        self.assertEqual(paused_out["decision_box_item"]["category"], "A3_BUDGET_LIMIT_REQUEST")

        # Resume without topup is denied, topup resumes cleanly and completes
        with self.assertRaisesRegex(MultiFloorEngineError, "QUEUE_BUDGET_EXHAUSTED"):
            control(self.s, job_row["id"], paused_out["job"]["version"], "resume")
        topped = control(self.s, job_row["id"], paused_out["job"]["version"], "topup", budget_micro_usd=40000)
        self.assertEqual(topped["state"], "READY")
        self.assertIsNone(topped["issue"])
        final = self.drain(topped)
        self.assertEqual(final["job"]["state"], "COMPLETED")

    def test_partial_remaining_budget_insufficient_for_next_step_pauses_cleanly(self):
        # Exact audit scenario: 100 micro-USD total budget; step 1 spends <100 leaving >0 remaining,
        # step 2 hits INSUFFICIENT_BUDGET_HOLD and must transition to PAUSED + A3 decision instead of 503.
        app = FastAPI()
        app.include_router(router)
        app.state.team_models = self.profiles
        calls = 0

        def sess_override():
            nonlocal calls
            calls += 1
            self.s.workitem_id = f"wi-partial-{calls}"
            self.s.t1_dispatch_authorized = True
            return self.s

        app.dependency_overrides[company_session] = sess_override
        client = TestClient(app)
        url = "/api/v1/ceo/ai-ceo/queue"

        enq = client.post(
            url + "/dispatch",
            json={"action": "enqueue", "directive": "API geliştirme", "profile": "auto", "total_budget_micro_usd": 450},
        )
        self.assertEqual(enq.status_code, 201, enq.text)
        job = enq.json()["job"]

        s1 = client.post(
            url + "/dispatch",
            json={
                "action": "step",
                "id": job["id"],
                "version": job["version"],
                "directive": f"queue/{job['id']}/{job['version']}",
                "total_budget_micro_usd": 450,
            },
        )
        self.assertEqual(s1.status_code, 200, s1.text)
        job1 = s1.json()["job"]
        # Force positive remaining budget (63 micro-USD) smaller than next stage upper-bound estimate
        internal_job = next(j for j in self.ceo.world.team_queue if j["id"] == job["id"])
        internal_job["budget"] = internal_job["spent"] + 63

        s2 = client.post(
            url + "/dispatch",
            json={
                "action": "step",
                "id": job1["id"],
                "version": job1["version"],
                "directive": f"queue/{job1['id']}/{job1['version']}",
                "total_budget_micro_usd": 100,
            },
        )
        self.assertEqual(s2.status_code, 200, s2.text)
        body2 = s2.json()
        self.assertTrue(body2["budget_paused"])
        self.assertEqual(body2["job"]["state"], "PAUSED")
        self.assertEqual(body2["job"]["issue"], "QUEUE_BUDGET_EXHAUSTED")
        self.assertEqual(body2["decision_box_item"]["category"], "A3_BUDGET_LIMIT_REQUEST")

        top = client.post(
            url + "/control",
            json={"id": job1["id"], "version": body2["job"]["version"], "action": "topup", "budget_micro_usd": 40000},
        )
        self.assertEqual(top.status_code, 200, top.text)
        self.assertEqual(top.json()["job"]["state"], "READY")

    def test_resource_estimate_recommends_higher_budget_for_267_roster(self):
        self.ceo.hire_all_catalog_agents()
        plan = self.ceo.plan_goal_as_ai_ceo(goal="Tüm ajanlar proje planı hazırlasın")
        est = plan["resource_estimate"]
        self.assertGreaterEqual(est["total_steps"], 240)
        self.assertGreaterEqual(est["recommended_budget_micro_usd"], 120000)
        self.assertGreater(est["estimated_duration_sec_high"], est["estimated_duration_sec_low"])

    def test_8_verb_protocol_review_discuss_challenge_escalate_and_resume(self):
        self.ceo.hire_department_leads(per_department=1)
        for cmd, expected_action, expected_verb in (
            ("INCELE research\nKapsam ve tutarlılık incelemesi.", "REVIEW", "REVIEW"),
            ("TARTIS research\nMimari alternatifleri tartışalım.", "DISCUSS", "DISCUSS"),
            ("ITIRAZ research\nBu veri modelinde yarış durumu riski var.", "CHALLENGE", "CHALLENGE"),
        ):
            with self.subTest(verb=expected_verb):
                self.setUp()
                self.ceo.hire_department_leads(per_department=1)
                j = self.put("API ve pazar araştırması", ident=f"q-{expected_verb.lower()}")
                eng_tid = next(
                    t["task_id"]
                    for t in self.ceo.world.team_queue[0]["plan"]["custom_task_specs"]
                    if t["stage_kind"].startswith("analysis_")
                )
                self.script.lines[eng_tid] = cmd
                out = self.drain(j)
                self.assertEqual(out["job"]["state"], "COMPLETED")
                self.assertEqual(out["job"]["requests"][0]["action"], expected_action)
                self.assertEqual(out["job"]["requests"][0]["verb"], expected_verb)
                verbs = [e["verb"] for e in out["job"]["collaboration_events"]]
                self.assertIn("DELEGATE", verbs)
                self.assertIn(expected_verb, verbs)

        # ESCALATE to H01 + pause/resume emits ESCALATE and RESUME
        self.setUp()
        self.ceo.hire_department_leads(per_department=1)
        j = self.put("API ve pazar araştırması", ident="q-esc")
        paused = control(self.s, j["id"], j["version"], "pause")
        resumed = control(self.s, paused["id"], paused["version"], "resume")
        self.assertIn("RESUME", [e["verb"] for e in resumed["collaboration_events"]])
        esc_tid = next(
            t["task_id"]
            for t in self.ceo.world.team_queue[0]["plan"]["custom_task_specs"]
            if t["stage_kind"].startswith("analysis_")
        )
        self.script.lines[esc_tid] = "ESKALASYON h01\nKapsam dışı yeni yetki kararı gerekiyor."
        out = self.drain(resumed)
        self.assertEqual(out["job"]["requests"][0]["verb"], "ESCALATE")
        self.assertEqual(out["job"]["issue"], "QUEUE_ESCALATED_TO_H01")
        self.assertIn("ESCALATE", [e["verb"] for e in out["job"]["collaboration_events"]])

        # Security/QA remains blocked even for REVIEW/CHALLENGE
        self.setUp()
        j = self.put("API geliştirme", ident="q-sec-block")
        self.script.lines["t3_spec_engineering_1"] = "INCELE security\nYetkisiz deneme."
        out = self.drain(j)
        self.assertEqual(out["job"]["issue"], "QUEUE_REQUEST_DENIED")
        self.assertEqual(out["job"]["state"], "REVISION_REQUIRED")
