"""Unit & security contract tests for /api/v1/research/* FastAPI router (P0-1..5 & P1-1)."""
from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient

from app.api.research_workitem_router import _invoke_model_gateway_d0
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.main import app


class ResearchWorkItemRouterSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._old_dsn = os.environ.pop("AICOS_D0_RESEARCH_PG_DSN", None)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        if self._old_dsn is not None:
            os.environ["AICOS_D0_RESEARCH_PG_DSN"] = self._old_dsn
        else:
            os.environ.pop("AICOS_D0_RESEARCH_PG_DSN", None)

    def test_routes_registered_including_session_context(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/research/session/context", paths)
        self.assertIn("/api/v1/research/workitems", paths)
        self.assertIn("/api/v1/research/workitems/{workitem_id}", paths)
        self.assertIn("/api/v1/research/workitems/{workitem_id}/execute", paths)
        self.assertIn("/api/v1/research/workitems/{workitem_id}/verdicts", paths)
        self.assertIn("/api/v1/research/workitems/{workitem_id}/projection", paths)

    def test_unconfigured_dsn_fails_closed_503(self) -> None:
        r = self.client.get(
            "/api/v1/research/session/context",
            headers={"X-Session-Credential": "dGVuYW50LWEtaHVtYW4tY2VvLXNlY3JldC0zMmJ5dGU"},
        )
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["reason"], "RESEARCH_PG_NOT_CONFIGURED_HOLD")

    def test_remote_dsn_rejected_503(self) -> None:
        os.environ["AICOS_D0_RESEARCH_PG_DSN"] = "host=10.20.30.40 port=5432 user=x dbname=y"
        r = self.client.get(
            "/api/v1/research/workitems/wi-1/projection?tenant_id=t&company_id=c&project_id=p&expected_issuer_ref=i",
            headers={"X-Session-Credential": "secret-credential-at-least-24-bytes"},
        )
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["reason"], "RESEARCH_PG_LOCAL_ONLY_HOLD")

    def test_p0_1_client_now_epoch_forbidden_on_all_endpoints(self) -> None:
        hdrs = {"X-Session-Credential": "secret-credential-at-least-24-bytes"}
        r_ctx = self.client.get("/api/v1/research/session/context?now_epoch=500", headers=hdrs)
        self.assertEqual(r_ctx.status_code, 422)
        self.assertEqual(r_ctx.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

        r_post = self.client.post("/api/v1/research/workitems", json={"now_epoch": 500}, headers=hdrs)
        self.assertEqual(r_post.status_code, 422)
        self.assertEqual(r_post.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

        r_exec = self.client.post("/api/v1/research/workitems/wi-1/execute", json={"now_epoch": 500}, headers=hdrs)
        self.assertEqual(r_exec.status_code, 422)
        self.assertEqual(r_exec.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

        r_verd = self.client.post("/api/v1/research/workitems/wi-1/verdicts", json={"now_epoch": 500}, headers=hdrs)
        self.assertEqual(r_verd.status_code, 422)
        self.assertEqual(r_verd.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

        r_proj = self.client.get(
            "/api/v1/research/workitems/wi-1/projection?tenant_id=t&company_id=c&project_id=p&expected_issuer_ref=i&now_epoch=500",
            headers=hdrs,
        )
        self.assertEqual(r_proj.status_code, 422)
        self.assertEqual(r_proj.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

    def test_p0_2_client_reviewer_principal_id_forbidden(self) -> None:
        r = self.client.post(
            "/api/v1/research/workitems/wi-1/verdicts",
            json={"review_stage": "QA", "reviewer_principal_id": "spoofed-qa"},
            headers={"X-Session-Credential": "secret-credential-at-least-24-bytes"},
        )
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["reason"], "CLIENT_REVIEWER_FORBIDDEN")

    def test_p0_4_client_cost_and_result_fields_forbidden(self) -> None:
        hdrs = {"X-Session-Credential": "secret-credential-at-least-24-bytes"}
        for field in ("estimated_micro_usd", "actual_micro_usd", "result_summary", "result_digest", "evidence_digest"):
            r = self.client.post("/api/v1/research/workitems/wi-1/execute", json={field: "spoofed"}, headers=hdrs)
            self.assertEqual(r.status_code, 422, field)
            self.assertEqual(r.json()["reason"], f"CLIENT_RUNTIME_FIELD_FORBIDDEN:{field}")

    def test_p0_5_model_gateway_d0_invocation_produces_server_measured_output_and_cost(self) -> None:
        gw = _invoke_model_gateway_d0(
            scope=T03Scope(tenant_id="tenant-a", company_id="comp-a", environment_id="d0"),
            workitem_id="wi-live-1",
            task_id="task-res-1",
            run_id="run-live-1",
            agent_instance_id="inst-1",
            principal_id="human-ceo-a",
            plan_revision="plan-rev-1",
            prompt_digest="sha256:" + "a" * 64,
        )
        self.assertEqual(gw["adapter_id"], "demo-model")
        self.assertEqual(gw["gateway_reason"], "FIXED_SAMPLE_ONLY")
        self.assertGreater(gw["estimated_micro_usd"], 0)
        self.assertGreater(gw["actual_micro_usd"], 0)
        self.assertLessEqual(gw["actual_micro_usd"], gw["estimated_micro_usd"])
        self.assertFalse(gw["provider_called"])
        self.assertFalse(gw["spend_allowed"])
        self.assertFalse(gw["dispatch_allowed"])


if __name__ == "__main__":
    unittest.main()
