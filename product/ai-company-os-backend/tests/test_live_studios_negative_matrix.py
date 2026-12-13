"""Negative & provenance verification matrix for the 5 Live Studios (E05-10, E07-10, E07-12, E07-13, E07-16)."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import live_studios_router
from app.core.transaction.postgres_t02_iam_org_store import T02AuthzDeniedError
from app.main import app


class _FakeCursor:
    def __init__(self, responses: list[list[tuple]]):
        self._responses = list(responses)
        self._current: list[tuple] = []

    def execute(self, _sql: str, _params: tuple = ()) -> None:
        self._current = self._responses.pop(0) if self._responses else []

    def fetchall(self) -> list[tuple]:
        return list(self._current)

    def fetchone(self):
        return self._current[0] if self._current else None

    def close(self) -> None:
        pass


class _FakeConn:
    def __init__(self, responses: list[list[tuple]]):
        self._responses = responses
        self.rolled_back = False
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._responses)

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def _fake_auth(rev: int = 3) -> SimpleNamespace:
    return SimpleNamespace(principal_id="human-ceo-1", membership_revision=rev)


class LiveStudiosNegativeMatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.base_qs = "tenant_id=t1&company_id=c1&project_id=p1&expected_issuer_ref=iss-1"
        self.hdr = {"X-Session-Credential": "dGVuYW50LWEtaHVtYW4tY2VvLXNlY3JldC0zMmJ5dGU"}

    def test_revoked_or_cross_tenant_denied_403_across_all_5_studios(self) -> None:
        for dom in ("memory", "projects", "organization", "agents", "finance"):
            conn = _FakeConn([])
            with patch.object(live_studios_router, "_open_pg_conn", return_value=conn), patch.object(
                live_studios_router, "authorize_human_action_for_write", side_effect=T02AuthzDeniedError("T02_AUTHZ_DENIED")
            ):
                r = self.client.get(f"/api/v1/studios/{dom}?{self.base_qs}", headers=self.hdr)
                self.assertEqual(r.status_code, 403, dom)
                self.assertEqual(r.json()["reason"], "T02_AUTHZ_DENIED")
                self.assertTrue(conn.rolled_back)
                self.assertTrue(conn.closed)

    def test_e05_10_memory_tampered_provenance_rejected_409_and_valid_provenance_200(self) -> None:
        digest = "sha256:" + "a" * 64
        rows = [[("wi-1", "run-1", "skill.v1", "sha256:" + "b" * 64, digest, False)]]

        # Tampered provenance -> 409
        with patch.object(live_studios_router, "_open_pg_conn", return_value=_FakeConn(rows)), patch.object(
            live_studios_router, "authorize_human_action_for_write", return_value=_fake_auth()
        ):
            r = self.client.get(
                f"/api/v1/studios/memory?{self.base_qs}&expected_provenance_digest=sha256:{'f' * 64}",
                headers=self.hdr,
            )
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["reason"], "PROVENANCE_DIGEST_MISMATCH")
            self.assertFalse(r.json()["retrieval_allowed"])

        # Matching provenance -> 200 with retrieval_allowed=False
        with patch.object(live_studios_router, "_open_pg_conn", return_value=_FakeConn(rows)), patch.object(
            live_studios_router, "authorize_human_action_for_write", return_value=_fake_auth()
        ):
            r_ok = self.client.get(
                f"/api/v1/studios/memory?{self.base_qs}&expected_provenance_digest={digest}",
                headers=self.hdr,
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["freshness"], "CURRENT")
            self.assertFalse(r_ok.json()["retrieval_allowed"])

    def test_e07_10_project_stale_plan_revision_rejected_409(self) -> None:
        rows = [[("plan-1", "sha256:" + "1" * 64, "sha256:" + "2" * 64, "ceo", "APPROVED")]]
        with patch.object(live_studios_router, "_open_pg_conn", return_value=_FakeConn(rows)), patch.object(
            live_studios_router, "authorize_human_action_for_write", return_value=_fake_auth()
        ):
            r = self.client.get(
                f"/api/v1/studios/projects?{self.base_qs}&expected_plan_revision=sha256:{'9' * 64}",
                headers=self.hdr,
            )
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["reason"], "PLAN_REVISION_MISMATCH")
            self.assertEqual(r.json()["freshness"], "STALE_REVISION")

    def test_e07_12_organization_stale_membership_revision_rejected_409(self) -> None:
        rows = [
            [("Acme AI", "human-ceo-1", "ACTIVE", 2)],
            [("u1", "Eng", "Core", "ACTIVE")],
            [("human-ceo-1", "u1", "CEO", True, True, True, 3)],
        ]
        with patch.object(live_studios_router, "_open_pg_conn", return_value=_FakeConn(rows)), patch.object(
            live_studios_router, "authorize_human_action_for_write", return_value=_fake_auth(rev=3)
        ):
            r = self.client.get(
                f"/api/v1/studios/organization?{self.base_qs}&expected_membership_revision=2",
                headers=self.hdr,
            )
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["reason"], "ORG_MEMBERSHIP_REVISION_MISMATCH")
            self.assertEqual(r.json()["current_membership_revision"], 3)

    def test_e07_16_finance_unknown_state_never_shown_as_success(self) -> None:
        with patch.object(live_studios_router, "_open_pg_conn", return_value=_FakeConn([[], [(0, 0)]])), patch.object(
            live_studios_router, "authorize_human_action_for_write", return_value=_fake_auth()
        ):
            r = self.client.get(f"/api/v1/studios/finance?{self.base_qs}", headers=self.hdr)
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["decision"], "HOLD")
            self.assertEqual(body["freshness"], "UNKNOWN")
            self.assertFalse(body["spend_allowed"])


if __name__ == "__main__":
    unittest.main()
