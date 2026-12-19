"""Faz 11 Tests: Docker Internal PG Allowlist + Live Pilot Local AI & Virtual Office State Bridge."""
from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient

from app.main import app

RUN_LIVE_OLLAMA = os.environ.get("AIOS_LIVE_OLLAMA_TEST") == "1"


class Faz11DockerNetworkAndPilotBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self._old_dsn = os.environ.pop("AICOS_D0_RESEARCH_PG_DSN", None)
        self._old_docker_pg = os.environ.pop("AICOS_DOCKER_INTERNAL_PG", None)

    def tearDown(self) -> None:
        if self._old_dsn is not None:
            os.environ["AICOS_D0_RESEARCH_PG_DSN"] = self._old_dsn
        else:
            os.environ.pop("AICOS_D0_RESEARCH_PG_DSN", None)
        if self._old_docker_pg is not None:
            os.environ["AICOS_DOCKER_INTERNAL_PG"] = self._old_docker_pg
        else:
            os.environ.pop("AICOS_DOCKER_INTERNAL_PG", None)

    def test_docker_internal_pg_host_guard(self) -> None:
        hdrs = {"X-Session-Credential": "secret-credential-at-least-24-bytes"}
        url = "/api/v1/research/workitems/wi-1/projection?tenant_id=t&company_id=c&project_id=p&expected_issuer_ref=i"

        # Default (AICOS_DOCKER_INTERNAL_PG unset): host=postgres must be rejected as LOCAL_ONLY
        os.environ["AICOS_D0_RESEARCH_PG_DSN"] = "host=postgres port=5432 user=x dbname=y"
        r1 = self.client.get(url, headers=hdrs)
        self.assertEqual(r1.status_code, 503)
        self.assertEqual(r1.json()["detail"]["reason"], "RESEARCH_PG_LOCAL_ONLY_HOLD")

        # When AICOS_DOCKER_INTERNAL_PG=1: host=postgres passes host check (fails only at connect)
        os.environ["AICOS_DOCKER_INTERNAL_PG"] = "1"
        r2 = self.client.get(url, headers=hdrs)
        self.assertEqual(r2.status_code, 503)
        self.assertEqual(r2.json()["detail"]["reason"], "RESEARCH_PG_CONNECT_HOLD")

        # Remote IP must STILL be rejected even when AICOS_DOCKER_INTERNAL_PG=1
        os.environ["AICOS_D0_RESEARCH_PG_DSN"] = "host=10.20.30.40 port=5432 user=x dbname=y"
        r3 = self.client.get(url, headers=hdrs)
        self.assertEqual(r3.status_code, 503)
        self.assertEqual(r3.json()["detail"]["reason"], "RESEARCH_PG_LOCAL_ONLY_HOLD")

    def test_pilot_run_mock_and_office_state_sync(self) -> None:
        r = self.client.post(
            "/api/v1/pilot/run",
            json={"user_request": "Turkish AI PM market overview", "mode": "mock", "model_name": "mock-v1"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["any_mock_used"])
        self.assertFalse(data["all_real_local_model"])
        self.assertFalse(data["spend_allowed"])
        self.assertEqual(data["qa_verdict"]["verdict"], "PASS")

        r_off = self.client.get("/api/v1/pilot/office-state")
        self.assertEqual(r_off.status_code, 200)
        off = r_off.json()
        self.assertGreaterEqual(off["completed_workitems"], 1)
        self.assertEqual(off["last_workitem_id"], data["workitem_id"])
        self.assertTrue(all(a["state"] == "COMPLETED" for a in off["agents"]))

    @unittest.skipUnless(RUN_LIVE_OLLAMA, "AIOS_LIVE_OLLAMA_TEST!=1")
    def test_pilot_run_real_local_ollama_and_office_state_sync(self) -> None:
        r = self.client.post(
            "/api/v1/pilot/run",
            json={
                "user_request": "Brief summary of AI project management adoption in Turkey",
                "mode": "ollama",
                "model_name": "qwen2.5-coder:3b",
                "max_output_tokens_per_stage": 48,
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["all_real_local_model"])
        self.assertFalse(data["any_mock_used"])
        self.assertFalse(data["spend_allowed"])
        self.assertEqual(data["qa_verdict"]["verdict"], "PASS")

        r_off = self.client.get("/api/v1/pilot/office-state")
        self.assertEqual(r_off.status_code, 200)
        off = r_off.json()
        self.assertEqual(off["last_workitem_id"], data["workitem_id"])
        self.assertTrue(all(a["is_real_local_model"] is True for a in off["agents"]))


if __name__ == "__main__":
    unittest.main()
