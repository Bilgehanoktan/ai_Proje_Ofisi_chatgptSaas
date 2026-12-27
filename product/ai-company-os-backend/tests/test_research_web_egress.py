"""Offline unit tests for Controlled Read-Only Web Research Egress & Safe HTTP GET Transport."""
from __future__ import annotations

import unittest
from typing import Any

from app.engines.skill_engine.research_web_egress import (
    ReadOnlyResearchWebEgress,
    ResearchEgressError,
    build_safe_http_get_transport,
)


class _FakeResponse:
    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = headers
        self._body = body
        self.closed = False

    def getcode(self) -> int:
        return self.status

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            return self._body
        return self._body[:n]

    def close(self) -> None:
        self.closed = True


class ResearchWebEgressTests(unittest.TestCase):
    def _make_gateway(
        self,
        *,
        egress_enabled: bool = True,
        department: str = "research",
        allowed_domains: frozenset[str] = frozenset({"tuik.gov.tr", "tcmb.gov.tr"}),
        max_requests: int = 5,
        max_bytes: int = 1024,
        transport: Any = None,
    ) -> ReadOnlyResearchWebEgress:
        return ReadOnlyResearchWebEgress(
            tenant_id="ten-1",
            agent_id="res-1",
            department=department,
            allowed_domains=allowed_domains,
            egress_enabled=egress_enabled,
            max_requests=max_requests,
            max_bytes=max_bytes,
            transport=transport,
        )

    def test_disabled_by_default_holds_and_audits(self) -> None:
        gw = self._make_gateway(egress_enabled=False)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_DISABLED_BY_POLICY") as ctx:
            gw.fetch_public_source("https://" + "tuik.gov.tr/data")
        self.assertEqual(ctx.exception.decision, "HOLD")
        self.assertEqual(len(gw.audit_log), 1)
        self.assertEqual(gw.audit_log[0]["outcome"], "HOLD")

    def test_department_scheme_ssrf_and_allowlist_guards(self) -> None:
        gw_eng = self._make_gateway(department="engineering")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_DEPARTMENT_DENY"):
            gw_eng.fetch_public_source("https://" + "tuik.gov.tr/")

        gw = self._make_gateway()
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_HTTPS_ONLY"):
            gw.fetch_public_source("http://" + "tuik.gov.tr/")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_CREDENTIALS_IN_URL_DENY"):
            gw.fetch_public_source("https://" + "user:pass@tuik.gov.tr/")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_SSRF_BLOCKED"):
            gw.fetch_public_source("https://" + "127.0.0.1/admin")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_SSRF_BLOCKED"):
            gw.fetch_public_source("https://" + "localhost/admin")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_DOMAIN_NOT_ALLOWED"):
            gw.fetch_public_source("https://" + "unlisted.example.org/data")

    def test_safe_transport_fetches_public_source_with_quarantine_metadata(self) -> None:
        seen_urls: list[str] = []

        def fake_dns(host: str, port: int) -> list[str]:
            return ["193.140.100.10"]

        def fake_open(req: Any, timeout: float) -> _FakeResponse:
            seen_urls.append(req.full_url)
            self.assertEqual(req.get_method(), "GET")
            return _FakeResponse(
                status=200,
                headers={"Content-Type": "application/json; charset=utf-8"},
                body=b'{"cpi": 42.1}',
            )

        transport = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=fake_dns,
            opener_fn=fake_open,
        )
        gw = self._make_gateway(transport=transport, max_requests=2)
        target = "https://" + "data.tuik.gov.tr/api/cpi"
        res = gw.fetch_public_source(target)

        self.assertEqual(seen_urls, [target])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.domain, "data.tuik.gov.tr")
        self.assertIn("42.1", res.body_text)
        self.assertTrue(res.qa_h01_review_required)
        self.assertFalse(res.auto_trusted)
        self.assertFalse(res.write_performed)
        self.assertEqual(gw.requests_remaining, 1)
        self.assertEqual(gw.audit_log[-1]["outcome"], "ALLOW_QUARANTINED")

    def test_safe_transport_blocks_dns_ssrf_private_and_link_local(self) -> None:
        for bad_ip in ("10.0.0.8", "127.0.0.1", "169.254.169.254", "::1"):
            transport = build_safe_http_get_transport(
                allowed_domains=frozenset({"tuik.gov.tr"}),
                resolver=lambda h, p, ip=bad_ip: [ip],
                opener_fn=lambda req, t: self.fail("opener must not be called on SSRF DNS"),
            )
            gw = self._make_gateway(transport=transport)
            with self.assertRaisesRegex(ResearchEgressError, "EGRESS_SSRF_DNS_BLOCKED"):
                gw.fetch_public_source("https://" + "tuik.gov.tr/rebind")
            self.assertEqual(gw.audit_log[-1]["reason"], "EGRESS_SSRF_DNS_BLOCKED")

    def test_safe_transport_revalidates_redirects_and_caps_hops(self) -> None:
        # 1) Redirect to allowlisted HTTPS host succeeds
        responses_ok = [
            _FakeResponse(302, {"Location": "https://" + "tcmb.gov.tr/final"}, b""),
            _FakeResponse(200, {"Content-Type": "text/plain"}, b"rate=45"),
        ]
        transport_ok = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr", "tcmb.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: responses_ok.pop(0),
        )
        gw_ok = self._make_gateway(transport=transport_ok)
        res = gw_ok.fetch_public_source("https://" + "tuik.gov.tr/start")
        self.assertEqual(res.body_text, "rate=45")

        # 2) Redirect to non-allowlisted domain is blocked
        transport_bad_host = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(302, {"Location": "https://" + "unlisted.example.org/x"}, b""),
        )
        gw_bad_host = self._make_gateway(transport=transport_bad_host)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_DOMAIN_NOT_ALLOWED"):
            gw_bad_host.fetch_public_source("https://" + "tuik.gov.tr/start")

        # 3) Redirect downgrade to HTTP is blocked
        transport_http = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(301, {"Location": "http://" + "tuik.gov.tr/plain"}, b""),
        )
        gw_http = self._make_gateway(transport=transport_http)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_HTTPS_ONLY"):
            gw_http.fetch_public_source("https://" + "tuik.gov.tr/start")

        # 4) Redirect loop exceeds max_redirects
        loop_url = "https://" + "tuik.gov.tr/loop"
        transport_loop = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            max_redirects=2,
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(302, {"Location": loop_url}, b""),
        )
        gw_loop = self._make_gateway(transport=transport_loop)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_TOO_MANY_REDIRECTS"):
            gw_loop.fetch_public_source(loop_url)

    def test_safe_transport_blocks_disallowed_content_type_and_oversized_body(self) -> None:
        transport_bin = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(200, {"Content-Type": "application/octet-stream"}, b"MZ"),
        )
        gw_bin = self._make_gateway(transport=transport_bin)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_CONTENT_TYPE_DENY"):
            gw_bin.fetch_public_source("https://" + "tuik.gov.tr/file.bin")

        transport_big = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(200, {"Content-Type": "text/plain"}, b"A" * 2048),
        )
        gw_big = self._make_gateway(transport=transport_big, max_bytes=256)
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_RESPONSE_TOO_LARGE"):
            gw_big.fetch_public_source("https://" + "tuik.gov.tr/huge.txt")

    def test_quota_enforced_per_run(self) -> None:
        transport = build_safe_http_get_transport(
            allowed_domains=frozenset({"tuik.gov.tr"}),
            resolver=lambda h, p: ["193.140.100.10"],
            opener_fn=lambda req, t: _FakeResponse(200, {"Content-Type": "text/plain"}, b"ok"),
        )
        gw = self._make_gateway(transport=transport, max_requests=1)
        gw.fetch_public_source("https://" + "tuik.gov.tr/1")
        with self.assertRaisesRegex(ResearchEgressError, "EGRESS_QUOTA_EXCEEDED"):
            gw.fetch_public_source("https://" + "tuik.gov.tr/2")


if __name__ == "__main__":
    unittest.main()
