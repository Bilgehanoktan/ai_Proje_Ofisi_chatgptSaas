import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import company_session as store
from app.api.ceo_command_router import router
from app.api.multi_floor_office_router import router as office


class CompanySessionTests(TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.include_router(office)
        self.client = TestClient(self.app)
        self.scope = store.T03Scope("tenant", "company", "TEST")
        self.db = MagicMock()
        self.db.autocommit = False
        self.db.__enter__.return_value = self.db
        self.cur = self.db.cursor.return_value.__enter__.return_value
        self.cur.fetchone.side_effect = [(10,), (0, None)]
        self.app.state.company_policy = store.CompanyPolicy(
            lambda: self.db, self.scope, "project", "issuer", "owner", 3, 96, 40000, MagicMock())
        self.auth = self.enterContext(patch.object(store, "authorize_human_action_for_write"))
        self.auth.return_value = SimpleNamespace(scope=self.scope, project_id="project",
            principal_kind="HUMAN", role_name="CEO", principal_id="owner", session_id="s", authz_revision="authz-v1")
        self.check = self.enterContext(patch.object(store, "verify_db_clock_session_before_commit"))
        self.headers = {"Authorization": "Bearer synthetic"}
        self.path = "/api/v1/ceo/summary"

    def test_history_requires_session(self):
        self.assertEqual(self.client.get("/api/v1/ceo/directives").status_code, 401)

    def test_no_session_or_body_grant(self):
        r = self.client.post("/api/v1/ceo/decisions/demo/resolve", json={"ceo_principal_id":"owner"})
        self.assertEqual(r.status_code, 401)
        self.auth.assert_not_called()

    def test_unconfigured_host(self):
        del self.app.state.company_policy
        self.assertEqual(self.client.get(self.path, headers=self.headers).status_code, 503)

    def test_human_only_and_scope(self):
        for key, value in (("project_id","other"), ("principal_kind","AGENT"), ("role_name","guest"),
                           ("principal_id","other"), ("scope",store.T03Scope("other","company","TEST"))):
            self.cur.fetchone.side_effect = [(10,)]
            with self.subTest(key=key), patch.object(self.auth.return_value, key, value):
                self.assertEqual(self.client.get(self.path, headers=self.headers).status_code, 403)

    def test_revoked_at_commit(self):
        self.check.side_effect = store.T02AuthzDeniedError("denied")
        self.assertEqual(self.client.get(self.path, headers=self.headers).status_code, 403)
        self.assertTrue(self.db.__exit__.call_args.args[0])

    def test_summary_reports_effective_dispatch_limits(self):
        from dataclasses import replace

        for parallel, tokens, expected in [(3, 96, (3, 96)), (4, 256, (4, 256)), (16, 512, (8, 256))]:
            with self.subTest(parallel=parallel, tokens=tokens):
                self.cur.fetchone.side_effect = [(10,), (0, None)]
                self.app.state.company_policy = replace(
                    self.app.state.company_policy, max_parallel=parallel, max_stage_tokens=tokens)
                response = self.client.get(self.path, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["dispatch_limits"],
                                 {"max_parallel": expected[0], "max_stage_tokens": expected[1]})

    def test_dispatch_rejects_invalid_form_values_before_binding(self):
        from dataclasses import replace

        self.app.state.company_policy = replace(
            self.app.state.company_policy, max_parallel=4, max_stage_tokens=256)
        for quota, tokens in [(0, 192), (6, 192), (4, 384), (True, 96), (1, 15)]:
            with self.subTest(quota=quota, tokens=tokens):
                self.cur.fetchone.side_effect = [(10,), (0, None)]
                response = self.client.post("/api/v1/ceo/directives/dispatch", headers=self.headers,
                    json={"directive": "synthetic", "mode": "mock", "blueprint": "dynamic_delegation",
                          "concurrent_run_quota": quota, "max_output_tokens_per_stage": tokens})
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()["detail"], "COMPANY_LIMIT")
                self.app.state.company_policy.bind_workitem.assert_not_called()

    def test_budget_rejected_before_binding(self):
        r = self.client.post("/api/v1/ceo/directives/dispatch", headers=self.headers,
                             json={"directive":"synthetic", "total_budget_micro_usd":40001})
        self.assertEqual(r.status_code, 403)
        self.app.state.company_policy.bind_workitem.assert_not_called()

    def test_spoofed_hire(self):
        r = self.client.post("/api/v1/ceo/catalog/agents/demo/hire", headers=self.headers,
                             json={"approver_principal_id":"other"})
        self.assertEqual(r.status_code, 403)

    def test_rejection_rolls_back(self):
        r = self.client.post("/api/v1/ceo/decisions/demo/resolve", headers=self.headers, json={})
        self.assertGreaterEqual(r.status_code, 400)
        self.db.rollback.assert_called_once()

    def test_roundtrip_and_isolation(self):
        a = store.restore(None, self.scope)
        a.directives.append({"id":"one"})
        a.world.workflow_runs.append({"dag":[{"task_id":"t"}]})
        a.world.audit_log.append({"actor":"owner"})
        encoded = store.snapshot(a)
        b = store.restore(json.loads(encoded), self.scope)
        self.assertEqual(json.loads(store.snapshot(b)), json.loads(encoded))
        with self.assertRaises(ValueError):
            store.restore(json.loads(encoded), store.T03Scope("other","company","TEST"))

    def test_hold_receipt_cannot_dispatch(self):
        from dataclasses import fields
        self.cur.fetchone.side_effect = [(10,), (0, None), (11,), (100,)]
        self.cur.rowcount = 1
        def bind(ctx, digest, payload):
            values = {f.name:"sample" for f in fields(store.T03WorkItemPersistCommand)}
            for key in ("plan_revision", "creation_anchor", "org_membership_digest",
                        "payload_digest", "fence_digest", "audit_digest"):
                values[key] = "sha256:" + "a"*64
            values.update(scope=ctx.scope, project_id=ctx.project_id, request_digest=digest,
                          project_revision_no=1, project_revision_ref="project-v1",
                          policy_epoch=1, witness_epoch=1)
            return store.T03WorkItemPersistCommand(**values)
        self.app.state.company_policy.bind_workitem.side_effect = bind
        def persist(cur, *, command, **kw):
            return self.auth.return_value, SimpleNamespace(workitem_id=command.workitem_id,
                event_id="event", request_digest=command.request_digest, idempotent_replay=False,
                dispatch_allowed=False)
        with patch.object(store, "authorize_and_persist_workitem_atomic", side_effect=persist), \
                patch.object(store.CeoCommandService, "dispatch_ceo_directive") as execute, \
                patch.object(store, "_emit_outbox"), patch.object(store, "_write_audit"):
            r = self.client.post("/api/v1/ceo/directives/dispatch", headers=self.headers,
                                 json={"directive":"synthetic", "mode":"mock"})
        self.assertEqual(r.status_code, 202)
        self.assertFalse(r.json()["spend_allowed"])
        execute.assert_not_called()
        self.check.assert_called_once()

    def test_no_body_scope(self):
        r = self.client.post("/api/v1/office/multi-agent/execute", headers=self.headers,
                             json={"user_request":"synthetic", "project_id":"other"})
        self.assertEqual(r.status_code, 403)
        self.app.state.company_policy.bind_workitem.assert_not_called()

    def test_event_delta(self):
        world = store.restore(None, self.scope).world
        initial = len(world.outbox), len(world.audit_log)
        world._emit_outbox(floor_id=None, event_type="TEST", payload={"private":"synthetic"})
        with patch.object(store, "_emit_outbox") as emit, patch.object(store, "_write_audit") as audit:
            store.append_changes(self.cur, self.scope, "project", world, initial)
            emit.assert_called_once()
            self.assertNotIn("private", emit.call_args.kwargs["payload"])
            self.assertEqual(emit.call_args.kwargs["visibility_scope"], "RESTRICTED")
            audit.assert_not_called()

    def test_cumulative_budget_company_and_project_denied(self):
        ceo = store.restore(None, self.scope)
        ceo.world.project_id = "project"
        ceo.world.record_budget_spend(project_id="project", agent_id="agent-orchestrator-0",
                                      task_key="wi-1:t1", amount_micro_usd=35000)
        encoded = json.loads(store.snapshot(ceo))
        self.cur.fetchone.side_effect = [(10,), (1, encoded), (35000,)]
        self.app.state.company_policy = store.CompanyPolicy(
            lambda: self.db, self.scope, "project", "issuer", "owner", 3, 96, 40000, MagicMock(),
            max_company_budget_micro_usd=40000, max_project_budget_micro_usd=40000)
        r = self.client.post("/api/v1/ceo/directives/dispatch", headers=self.headers,
                             json={"directive": "synthetic", "total_budget_micro_usd": 6000})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["detail"], "COMPANY_CUMULATIVE_BUDGET_EXCEEDED")
        self.app.state.company_policy.bind_workitem.assert_not_called()

    def test_authorized_dispatch_completes_directive_and_reloads_dag(self):
        reloaded = self._dispatch_and_reload({"blueprint": "core_4"})
        self.assertEqual(reloaded[0]["task_count"], 4)
        self.assertEqual(reloaded[0]["stage_count"], 4)

    def test_local_dashboard_default_dispatch(self):
        from dataclasses import replace

        self.app.state.company_policy = replace(self.app.state.company_policy,
            max_parallel=4, max_stage_tokens=256, worker_capacity=4)
        self._dispatch_and_reload({"blueprint": "dynamic_delegation", "concurrent_run_quota": 4,
                                   "max_output_tokens_per_stage": 192})

    def _dispatch_and_reload(self, options):
        from dataclasses import fields, replace
        self.cur.fetchone.side_effect = [(10,), (0, None), (11,), (100,)]
        self.cur.rowcount = 1
        saved = {}
        def bind(ctx, digest, payload):
            values = {f.name: "sample" for f in fields(store.T03WorkItemPersistCommand)}
            for key in ("plan_revision", "creation_anchor", "org_membership_digest",
                        "payload_digest", "fence_digest", "audit_digest"):
                values[key] = "sha256:" + "a" * 64
            values.update(scope=ctx.scope, project_id=ctx.project_id, request_digest=digest,
                          project_revision_no=1, project_revision_ref="project-v1",
                          policy_epoch=1, witness_epoch=1)
            return store.T03WorkItemPersistCommand(**values)
        def persist(cur, *, command, **kw):
            return self.auth.return_value, SimpleNamespace(
                workitem_id=command.workitem_id, event_id="event",
                request_digest=command.request_digest, idempotent_replay=False, dispatch_allowed=False)
        def capture_execute(sql, params=None):
            if "UPDATE company_world SET state=" in sql:
                saved["state"] = json.loads(params[0])
        self.cur.execute.side_effect = capture_execute
        self.app.state.company_policy = replace(
            self.app.state.company_policy,
            bind_workitem=MagicMock(side_effect=bind),
            authorize_dispatch=lambda cur, ctx, receipt, payload: True,
        )
        with patch.object(store, "authorize_and_persist_workitem_atomic", side_effect=persist), \
                patch.object(store, "_emit_outbox"), patch.object(store, "_write_audit"):
            r = self.client.post("/api/v1/ceo/directives/dispatch", headers=self.headers,
                                 json={"directive": "Test persistence", "mode": "mock", **options})
        self.assertEqual(r.status_code, 200)
        restored = store.restore(saved["state"], self.scope)
        hist = restored.get_directive_history()
        self.assertEqual(len(hist["completed_directives"]), 1)
        self.assertEqual(hist["completed_directives"][0]["status"], "COMPLETED")
        self.assertEqual(hist["pending_workitems"], {})
        self.assertGreater(hist["budget_ledger"]["company_spent_micro_usd"], 0)
        self.cur.fetchone.side_effect = [(10,), (1, saved["state"])]
        response = self.client.get("/api/v1/ceo/directives?limit=1", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["items"], hist["completed_directives"])
        self.assertTrue(response.json()["items"][0]["final_report"])
        reloaded = restored.world.reload_dag_runs()
        self.assertEqual(len(reloaded), 1)
        return reloaded

    def test_worker_admission_and_event_store_replay(self):
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter
        ceo = store.restore(None, self.scope)
        ceo.world.admit_worker(worker_id="worker-local-1", capacity=4)
        res = ceo.world.execute_multi_agent_workflow(
            user_request="Replay check",
            router=LocalModelGatewayRouter(primary=MockModelAdapter()),
            model_name="mock-v1",
            blueprint="core_4",
        )
        self.assertEqual(res["qa_verdict"]["verdict"], "PASS")
        self.assertEqual(ceo.world.worker_pool["worker-local-1"]["active_tasks"], 0)
        consumed = ceo.world.consume_outbox_events(consumer_id="test-consumer", limit=100)
        self.assertGreater(len(consumed["events"]), 0)
        for ag in ceo.world.agents.values():
            ag["operational_state"] = "IDLE"
        replayed = ceo.world.replay_outbox_events(consumed["events"])
        self.assertEqual(replayed["replayed_count"], len(consumed["events"]))
        self.assertEqual(ceo.world.agents["agent-orchestrator-0"]["operational_state"], "COMPLETED")

    def test_phase26_knowledge_persistence_lineage_sharing_and_ai_brain_plan(self):
        from app.engines.memory_engine.scoped_knowledge_store import KnowledgeStoreError, ScopedKnowledgeStore
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter
        ceo = store.restore(None, self.scope)
        res = ceo.world.execute_multi_agent_workflow(
            user_request="Knowledge persistence check",
            router=LocalModelGatewayRouter(primary=MockModelAdapter()),
            model_name="mock-v1",
            blueprint="core_4",
        )
        restored = store.restore(json.loads(store.snapshot(ceo)), self.scope)
        ks = restored.world.get_knowledge_store()
        entry_id = f"wf-{res['workitem_id']}"
        with self.assertRaises(KnowledgeStoreError) as ctx:
            ks.search_entries(tenant_id=self.scope.tenant_id, allowed_departments=frozenset({"dept-specialized"}),
                              query="Knowledge", retrieval_authorized=False)
        self.assertEqual(ctx.exception.code, "MEMORY_RETRIEVAL_HOLD")
        lineage = ks.get_lineage(tenant_id=self.scope.tenant_id, entry_id=entry_id)
        self.assertEqual(lineage["version_count"], 1)
        self.assertEqual(lineage["versions"][0]["source_workitem_id"], res["workitem_id"])
        ks.share_entry_with_department(tenant_id=self.scope.tenant_id, entry_id=entry_id,
                                       target_department="dept-security", grant_active=True)
        hits = ks.search_entries(tenant_id=self.scope.tenant_id, allowed_departments=frozenset({"dept-security"}),
                                 query="Knowledge", retrieval_authorized=True)
        self.assertEqual(len(hits), 1)
        plan = ScopedKnowledgeStore.ai_brain_acceptance_plan()
        self.assertFalse(plan["rag_enabled"])
        self.assertEqual(plan["sync_001_status"], "DEFERRED")

    def test_phase26_skill_registry_and_canonical_tool_gateway(self):
        from app.engines.skill_engine.local_tool_executor import CanonicalToolGateway, ToolSandboxError
        gw = CanonicalToolGateway()
        with self.assertRaises(ToolSandboxError) as ctx:
            gw.invoke_with_grant(
                tenant_id="tenant", agent_id="agent-1", grant_active=False, dec22a_admitted=True,
                allowed_skills=frozenset({"skill_analysis"}), tool_name="text_stats", args={"text": "hello world"})
        self.assertEqual(ctx.exception.code, "TOOL_GRANT_REQUIRED")
        out = gw.invoke_with_grant(
            tenant_id="tenant", agent_id="agent-1", grant_active=True, dec22a_admitted=True,
            allowed_skills=frozenset({"skill_analysis"}), tool_name="text_stats", args={"text": "hello world"})
        self.assertEqual(out["output"]["word_count"], 2)
        self.assertTrue(out["audit"]["grant_verified"])

    def test_phase27_live_office_projection_movements_and_resync(self):
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter
        ceo = store.restore(None, self.scope)
        ceo.world.project_id = "project"
        ceo.world.execute_multi_agent_workflow(
            user_request="Live office sync check",
            router=LocalModelGatewayRouter(primary=MockModelAdapter()),
            model_name="mock-v1",
            blueprint="multi_floor_company",
        )
        encoded = json.loads(store.snapshot(ceo))
        self.cur.fetchone.side_effect = [(10,), (1, encoded), (35000,)]
        r_proj = self.client.get("/api/v1/office/live/projection?since_seq=0", headers=self.headers)
        self.assertEqual(r_proj.status_code, 200)
        proj = r_proj.json()
        self.assertGreater(proj["last_seq"], 0)
        self.assertGreater(len(proj["floors"]), 0)
        self.assertGreater(len(proj["departments"]), 0)
        self.assertTrue(any(m["kind"] == "PORTAL_TRANSIT" for m in proj["agent_movements"]))
        self.assertTrue(any(a["ui_state"] == "COMPLETED" for a in proj["agents"]))

        # Simulate disconnect drift and resync from Event Store
        for ag in ceo.world.agents.values():
            ag["operational_state"] = "IDLE"
        drifted = json.loads(store.snapshot(ceo))
        self.cur.fetchone.side_effect = [(10,), (1, drifted)]
        self.cur.rowcount = 1
        with patch.object(store, "_emit_outbox"), patch.object(store, "_write_audit"):
            r_resync = self.client.post("/api/v1/office/live/resync", headers=self.headers)
        self.assertEqual(r_resync.status_code, 200)
        resynced = r_resync.json()
        self.assertTrue(resynced["resynced"])
        self.assertGreater(resynced["replayed_count"], 0)
        self.assertTrue(any(a["ui_state"] == "COMPLETED" for a in resynced["agents"]))

    def test_phase28_qa_evidence_rework_h01_chain_and_11_mvp_criteria(self):
        from app.core.orchestrator.multi_agent_system import MultiFloorWorldService
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter
        from app.engines.skill_engine.local_tool_executor import CanonicalToolGateway

        # 1. Incomplete / placeholder output must fail QA gate
        bad_qa = MultiFloorWorldService.evaluate_qa_and_evidence(
            qa_reviewer_id="qa-independent",
            task_specs=[("t1", "a1", (), "plan")],
            stage_records=[{"task_id": "t1", "result_digest": "invalid", "provider": "", "model_name": "", "agent_instance_id": "a1", "output_text": ""}],
            final_report="TODO: incomplete",
        )
        self.assertEqual(bad_qa["verdict"], "FAIL")
        self.assertGreater(len(bad_qa["failed_checks"]), 0)

        # 2. Fullchain: CEO directive -> dynamic plan/team -> DAG -> persistent result -> QA + evidence -> H01 revision -> rework -> H01 approve
        ceo = store.restore(None, self.scope)
        ceo.world.project_id = "project"
        router = LocalModelGatewayRouter(primary=MockModelAdapter())
        first = ceo.dispatch_ceo_directive(
            directive="Pazarlama ve güvenlik için bütçe kontrollü MVP kabul raporu hazırla",
            priority="STRATEGIC",
            blueprint="dynamic",
            router=router,
            model_name="mock-v1",
        )
        qa1 = first["workflow_run"]["qa_verdict"]
        self.assertEqual(qa1["verdict"], "PASS")
        self.assertTrue(qa1["source_provenance_verified"])
        self.assertTrue(qa1["technical_evidence_verified"])
        dec1_id = first["decision_box_item"]["decision_id"]

        # Request revision (H01) and rework
        rev = ceo.resolve_decision(decision_id=dec1_id, chosen_option="REQUEST_REVISION",
                                   expected_revision=1, ceo_principal_id="owner", rationale="Detay ekle")
        self.assertEqual(rev["decision"]["status"], "REVISION_REQUESTED")
        reworked = ceo.rework_directive(decision_id=dec1_id, router=router, model_name="mock-v1",
                                        revision_notes="Bütçe kırılımını netleştir")
        dec2_id = reworked["decision_box_item"]["decision_id"]
        approved = ceo.resolve_decision(decision_id=dec2_id, chosen_option="APPROVE_DELIVERABLE",
                                        expected_revision=1, ceo_principal_id="owner", rationale="H01 kabul")
        self.assertEqual(approved["decision"]["status"], "APPROVED_H01")

        # Verify tool gateway grant + persistent knowledge + live office projection
        gw = CanonicalToolGateway()
        tool_out = gw.invoke_with_grant(
            tenant_id=self.scope.tenant_id, agent_id="agent-orchestrator-0",
            grant_active=True, dec22a_admitted=True, allowed_skills=frozenset({"skill_analysis"}),
            tool_name="text_stats", args={"text": reworked["workflow_run"]["final_report"]},
        )
        self.assertGreater(tool_out["output"]["word_count"], 0)
        restored = store.restore(json.loads(store.snapshot(ceo)), self.scope)
        self.assertEqual(len(restored.world.reload_dag_runs()), 2)
        proj = restored.world.build_live_office_projection()
        self.assertGreater(proj["last_seq"], 0)

    def test_phase29_multitenant_saas_iam_billing_and_export_closure(self):
        from app.api import saas_self_serve_router as saas
        from app.engines.billing.commercial_billing_gate import (
            BillingGateError, StripeBillingHoldStub, UsageMeteringLedger, preview_plan_change,
        )
        saas_app = FastAPI()
        saas_app.include_router(saas.router)
        client = TestClient(saas_app)
        r_a = client.post("/api/v1/saas/signup", json={
            "email": "alpha-p29@example.test", "password": "Password123!", "company_name": "Alpha Corp"})
        r_b = client.post("/api/v1/saas/signup", json={
            "email": "beta-p29@example.test", "password": "Password123!", "company_name": "Beta Corp"})
        self.assertEqual(r_a.status_code, 201)
        self.assertEqual(r_b.status_code, 201)
        tok_a, tid_a = r_a.json()["session_token"], r_a.json()["tenant_id"]
        tok_b, tid_b = r_b.json()["session_token"], r_b.json()["tenant_id"]
        self.assertNotEqual(tid_a, tid_b)

        # IAM/ORG binding + PostgreSQL persistence helper
        binding_a = saas.get_iam_org_binding(tok_a)
        self.assertEqual(binding_a["tenant_id"], tid_a)
        self.assertTrue(binding_a["org_membership_digest"].startswith("sha256:"))
        persisted = saas.persist_saas_state_to_postgres(MagicMock())
        self.assertGreaterEqual(persisted["users"], 2)

        # Multi-tenant metering, subscription preview, and fail-closed Stripe payment intent
        ledger = UsageMeteringLedger()
        ledger.assign_plan(tenant_id=tid_a, plan_id="STARTER_PILOT")
        ledger.assign_plan(tenant_id=tid_b, plan_id="FREE_LOCAL")
        ledger.record_usage(tenant_id=tid_a, tokens=1200, cost_micro_usd=5000)
        summary_a = ledger.get_tenant_summary(tenant_id=tid_a, billing_period="2026-12")
        self.assertEqual(summary_a["usage"]["runs"], 1)
        self.assertEqual(preview_plan_change(current_plan_id="FREE_LOCAL", target_plan_id="PRO_TEAM", active_projects=1)["direction"], "UPGRADE")
        stub = StripeBillingHoldStub()
        intent = stub.prepare_payment_intent(summary_a["invoice_draft"])
        self.assertEqual(intent["status"], "PREPARED_HOLD")
        with self.assertRaises(BillingGateError):
            stub.charge_invoice(summary_a["invoice_draft"])

        # Export + Account closure revokes session immediately while Tenant B stays active
        self.assertEqual(client.get("/api/v1/saas/export", headers={"X-SaaS-Session": tok_a}).status_code, 200)
        self.assertEqual(client.post("/api/v1/saas/account/close", headers={"X-SaaS-Session": tok_a}).status_code, 200)
        self.assertIsNone(saas.get_iam_org_binding(tok_a))
        self.assertIsNotNone(saas.get_iam_org_binding(tok_b))

    def test_phase30_external_providers_oauth_egress_quota_and_audit(self):
        from app.engines.model_gateway.local_adapters import (
            EgressPolicyEnforcer, ExternalIntegrationGateway, ModelAdapterError, OAuthConnectionRegistry,
        )
        egress = EgressPolicyEnforcer(frozenset({"api.openai.com", "api.github.com"}))
        oauth = OAuthConnectionRegistry()
        gw = ExternalIntegrationGateway(egress=egress, oauth=oauth)

        # Cloud provider fails closed without H01 approval
        with self.assertRaises(ModelAdapterError) as ctx:
            gw.enable_cloud_provider(provider_name="openai", h01_approved=False, egress_allowed=True, quota_micro_usd=10000)
        self.assertIn("EXTERNAL_PROVIDER_EGRESS_HOLD", ctx.exception.code)
        gw.enable_cloud_provider(provider_name="openai", h01_approved=True, egress_allowed=True, quota_micro_usd=10000)

        # Metadata / non-allowlisted host blocked
        with self.assertRaises(ModelAdapterError):
            egress.validate_url("https://169.254.169.254/latest/meta-data")
        with self.assertRaises(ModelAdapterError):
            egress.validate_url("https://evil.example.com/v1")

        # OAuth lifecycle + grant + quota + audit
        oauth.start_authorization(tenant_id="t1", provider="github", state="st-1", scopes=("repo:read",))
        conn = oauth.complete_callback(state="st-1", token_material="secret-token-value")
        self.assertTrue(conn["token_digest"].startswith("sha256:"))
        res = gw.invoke_external_service(
            tenant_id="t1", agent_id="agent-1", provider="openai", endpoint_url="https://api.openai.com/v1/responses",
            grant_active=True, estimated_cost_micro_usd=4000, require_oauth=False,
        )
        self.assertEqual(res["outcome"], "ALLOWED_SIMULATED")
        self.assertEqual(len(gw.audit_log), 1)
        with self.assertRaises(ModelAdapterError) as qctx:
            gw.invoke_external_service(
                tenant_id="t1", agent_id="agent-1", provider="openai", endpoint_url="https://api.openai.com/v1/responses",
                grant_active=True, estimated_cost_micro_usd=7000, require_oauth=False,
            )
        self.assertEqual(qctx.exception.code, "PROVIDER_QUOTA_EXCEEDED")

    def test_phase31_telemetry_alerts_concurrency_secrets_and_dr_backup(self):
        from concurrent.futures import ThreadPoolExecutor
        from app.api.company_host import BackupAndDRManager, ProductionSecretVault, TelemetryAndAlertHub
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter

        # Telemetry & alerting
        hub = TelemetryAndAlertHub(error_rate_threshold=0.2)
        hub.record(service="api", level="INFO", message="ok", latency_ms=12)
        hub.record(service="api", level="ERROR", message="db_timeout", latency_ms=250)
        self.assertEqual(len(hub.alerts), 1)

        # Secret vault (min length + digest-only verification)
        vault = ProductionSecretVault()
        with self.assertRaises(ValueError):
            vault.put_secret(key_id="k1", secret_value="short")
        meta = vault.put_secret(key_id="prod-jwt-key", secret_value="super-strong-prod-secret-value-123456")
        self.assertTrue(meta["digest"].startswith("sha256:"))
        self.assertTrue(vault.verify_secret(key_id="prod-jwt-key", candidate="super-strong-prod-secret-value-123456"))

        # Concurrent load / horizontal worker scaling check
        ceo = store.restore(None, self.scope)
        ceo.world.admit_worker(worker_id="w-1", capacity=8)
        ceo.world.admit_worker(worker_id="w-2", capacity=8)
        router = LocalModelGatewayRouter(primary=MockModelAdapter())
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(
                lambda i: ceo.world.execute_multi_agent_workflow(
                    user_request=f"Load test {i}", router=router, model_name="mock-v1", blueprint="core_4"
                ),
                range(4),
            ))
        self.assertEqual(len(results), 4)
        self.assertTrue(all(r["qa_verdict"]["verdict"] == "PASS" for r in results))

        # Automated backup, independent integrity verification, tamper rejection, and DR restore
        dr = BackupAndDRManager()
        snap = store.snapshot(ceo)
        bkp = dr.create_backup(backup_id="bkp-20261220", state_json=snap)
        self.assertTrue(dr.verify_integrity(bkp))
        restored_dr = dr.restore_dr(bkp)
        self.assertTrue(restored_dr["restored"])
        tampered = dict(bkp, payload=snap + " ")
        with self.assertRaises(ValueError):
            dr.restore_dr(tampered)

    def test_phase32_supervised_autonomous_company_operation(self):
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter
        from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

        ceo = store.restore(None, self.scope)
        ceo.world.project_id = "project"
        # Simulate the owner's separate roster approval before running the company program.
        ceo.hire_department_leads(approver_principal_id="human-ceo-h01", per_department=3)
        admitted = dict(ceo.hired_catalog_map)
        router = LocalModelGatewayRouter(primary=MockModelAdapter())
        projects = [
            {"project_id": "proj-growth", "objective": "Pazarlama ve ürün lansman planı hazırla", "budget_micro_usd": 15000},
            {"project_id": "proj-sec", "objective": "Güvenlik kvkk ve finans maliyet denetimi yap", "budget_micro_usd": 15000},
        ]

        # Cycle 1: Multi-project supervised operation builds institutional memory
        op1 = ceo.run_supervised_company_operation(
            ceo_goal="Q4 büyüme ve güvenlik operasyonları",
            projects=projects,
            router=router,
            model_name="mock-v1",
            company_budget_limit_micro_usd=200000,
        )
        self.assertEqual(op1["projects_completed"], 2)
        self.assertEqual(admitted, ceo.hired_catalog_map)
        self.assertNotIn("dept-security", op1["departments_coordinated"])
        self.assertTrue(all(p["qa_verdict"] == "PASS" for p in op1["project_results"]))
        self.assertGreaterEqual(len(op1["departments_coordinated"]), 2)
        self.assertGreater(op1["company_spent_micro_usd"], 0)

        # Cycle 2: Authorized institutional memory retrieval during long-running operation
        op2 = ceo.run_supervised_company_operation(
            ceo_goal="Pazarlama lansman",
            projects=[{"project_id": "proj-follow", "objective": "Pazarlama raporu güncelle", "budget_micro_usd": 15000}],
            router=router,
            model_name="mock-v1",
            company_budget_limit_micro_usd=200000,
            retrieval_authorized=True,
            allowed_memory_departments=frozenset(op1["departments_coordinated"]),
        )
        self.assertGreaterEqual(op2["memory_context_used"], 1)

        # Human halt stops autonomous execution immediately; resume restores it
        ceo.halt_operations(ceo_principal_id="owner", reason="H01 manuel inceleme duraklatması")
        with self.assertRaises(MultiFloorEngineError) as hctx:
            ceo.run_supervised_company_operation(
                ceo_goal="Durdurulmuş hedef",
                projects=projects[:1],
                router=router,
                model_name="mock-v1",
                company_budget_limit_micro_usd=200000,
            )
        self.assertEqual(hctx.exception.status_code, 423)
        ceo.resume_operations(ceo_principal_id="owner", reason="H01 devam onayı")
        op3 = ceo.run_supervised_company_operation(
            ceo_goal="Devam sonrası operasyon",
            projects=[{"project_id": "proj-resumed", "objective": "Teknik mimari özeti", "budget_micro_usd": 15000}],
            router=router,
            model_name="mock-v1",
            company_budget_limit_micro_usd=200000,
        )
        self.assertEqual(op3["projects_completed"], 1)

    def test_session_backed_revise_directive_and_limits(self):
        from dataclasses import fields, replace
        from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter

        # 1. Anonymous revise -> 401
        self.assertEqual(
            self.client.post("/api/v1/ceo/directives/dir-1/revise", json={"revision_note": "Detay ekle", "mode": "mock"}).status_code,
            401,
        )

        # 2. Seed persisted directive in company snapshot
        ceo = store.restore(None, self.scope)
        ceo.world.project_id = "project"
        first = ceo.dispatch_ceo_directive(
            directive="İlk strateji raporu",
            priority="STRATEGIC",
            blueprint="core_4",
            router=LocalModelGatewayRouter(primary=MockModelAdapter()),
            model_name="mock-v1",
        )
        dir_id = first["directive_record"]["directive_id"]
        encoded = json.loads(store.snapshot(ceo))

        # 3. Quota above policy -> 403 COMPANY_LIMIT before binding
        self.cur.fetchone.side_effect = [(10,), (1, encoded)]
        r_lim = self.client.post(
            f"/api/v1/ceo/directives/{dir_id}/revise",
            headers=self.headers,
            json={"revision_note": "Detay ekle", "mode": "mock", "concurrent_run_quota": 8},
        )
        self.assertEqual(r_lim.status_code, 403)
        self.assertEqual(r_lim.json()["detail"], "COMPANY_LIMIT")

        # 4. Authorized revise persists Rev #2 into company_world
        self.cur.fetchone.side_effect = [(10,), (1, encoded), (11,), (100,)]
        self.cur.rowcount = 1
        saved = {}

        def bind(ctx, digest, payload):
            values = {f.name: "sample" for f in fields(store.T03WorkItemPersistCommand)}
            for key in ("plan_revision", "creation_anchor", "org_membership_digest",
                        "payload_digest", "fence_digest", "audit_digest"):
                values[key] = "sha256:" + "a" * 64
            values.update(scope=ctx.scope, project_id=ctx.project_id, request_digest=digest,
                          project_revision_no=1, project_revision_ref="project-v1",
                          policy_epoch=1, witness_epoch=1)
            return store.T03WorkItemPersistCommand(**values)

        def persist(cur, *, command, **kw):
            return self.auth.return_value, SimpleNamespace(
                workitem_id=command.workitem_id, event_id="event",
                request_digest=command.request_digest, idempotent_replay=False, dispatch_allowed=False)

        def capture_execute(sql, params=None):
            if "UPDATE company_world SET state=" in sql:
                saved["state"] = json.loads(params[0])

        self.cur.execute.side_effect = capture_execute
        self.app.state.company_policy = replace(
            self.app.state.company_policy,
            bind_workitem=MagicMock(side_effect=bind),
            authorize_dispatch=lambda cur, ctx, receipt, payload: True,
        )
        with patch.object(store, "authorize_and_persist_workitem_atomic", side_effect=persist), \
                patch.object(store, "_emit_outbox"), patch.object(store, "_write_audit"):
            r_rev = self.client.post(
                f"/api/v1/ceo/directives/{dir_id}/revise",
                headers=self.headers,
                json={"revision_note": "Maliyet kırılımı ekle", "mode": "mock", "concurrent_run_quota": 2, "max_output_tokens_per_stage": 96},
            )
        self.assertEqual(r_rev.status_code, 200, r_rev.text)
        self.assertEqual(r_rev.json()["directive_record"]["revision_number"], 2)
        self.assertEqual(r_rev.json()["directive_record"]["revision_of_directive_id"], dir_id)
        restored = store.restore(saved["state"], self.scope)
        self.assertEqual(len(restored.directives), 2)

    def test_readonly_get_does_not_acquire_for_update_lock(self):
        sqls = []
        self.cur.execute.side_effect = lambda sql, params=None: sqls.append(sql)
        self.cur.fetchone.side_effect = [(10,), None]
        r = self.client.get(self.path, headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(any("FOR UPDATE" in s for s in sqls))
        self.assertFalse(any("INSERT INTO company_world" in s for s in sqls))
