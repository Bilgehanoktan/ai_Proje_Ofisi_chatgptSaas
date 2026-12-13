"""Unit tests for FastAPI research_workitem_router fail-closed boundaries."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class ResearchWorkItemRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_unconfigured_dsn_fails_closed_503(self) -> None:
        with patch.dict(os.environ, {"AICOS_D0_RESEARCH_PG_DSN": ""}, clear=False):
            r = self.client.get(
                "/api/v1/research/workitems/wi-1/projection",
                params={
                    "tenant_id": "t1",
                    "company_id": "c1",
                    "project_id": "p1",
                    "expected_issuer_ref": "iss-1",
                },
                headers={"X-Session-Credential": "secret"},
            )
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["reason"], "RESEARCH_PG_NOT_CONFIGURED_HOLD")

    def test_non_local_dsn_rejected_503(self) -> None:
        with patch.dict(os.environ, {"AICOS_D0_RESEARCH_PG_DSN": "host=10.0.0.5 port=5432 dbname=prod"}, clear=False):
            r = self.client.get(
                "/api/v1/research/workitems/wi-1",
                params={
                    "tenant_id": "t1",
                    "company_id": "c1",
                    "project_id": "p1",
                    "expected_issuer_ref": "iss-1",
                },
                headers={"X-Session-Credential": "secret"},
            )
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["reason"], "RESEARCH_PG_LOCAL_ONLY_HOLD")

    def test_missing_issuer_ref_denied_403(self) -> None:
        r = self.client.post(
            "/api/v1/research/workitems",
            json={"tenant_id": "t1", "company_id": "c1"},
            headers={"X-Session-Credential": "secret"},
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["reason"], "T02_AUTHZ_DENIED")


if __name__ == "__main__":
    unittest.main()
