"""Controlled Read-Only Web Research Egress Adapter (fail-closed, allowlisted, SSRF-guarded).

Allows authorized `research` agents to fetch public market/competitor information via HTTP GET only,
subject to:
  - Explicit H01 opt-in (`egress_enabled=True`) — disabled by default.
  - Strict department allowlist (only `research` by default).
  - HTTPS-only + explicit domain allowlist (no wildcards).
  - Private / loopback / link-local / metadata IP blocking (SSRF protection).
  - Per-run request quota and response size cap.
  - SHA-256 audited records with source URL and quarantine flag (`qa_h01_review_required=True`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import ipaddress
import json
import socket
import time
from typing import Any, Callable
import urllib.error
from urllib.parse import urljoin, urlparse
import urllib.request

ALLOWED_CONTENT_TYPES = frozenset(
    {
        "text/plain",
        "text/html",
        "text/csv",
        "text/markdown",
        "text/xml",
        "application/json",
        "application/xml",
        "application/rss+xml",
        "application/atom+xml",
    }
)


class ResearchEgressError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


def _sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize_domain(domain: str) -> str:
    d = domain.strip().lower().rstrip(".")
    if not d or "*" in d or "/" in d or ":" in d or " " in d:
        raise ResearchEgressError(f"EGRESS_INVALID_DOMAIN:{domain}")
    return d


def _is_blocked_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _domain_allowed(hostname: str, allowlist: frozenset[str]) -> bool:
    host = hostname.strip().lower().rstrip(".")
    for allowed in allowlist:
        if host == allowed or host.endswith("." + allowed):
            return True
    return False


def _validate_target_url(url: str, allowlist: frozenset[str]) -> tuple[str, int]:
    if type(url) is not str or not url.strip():
        raise ResearchEgressError("EGRESS_URL_INVALID")
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        raise ResearchEgressError("EGRESS_HTTPS_ONLY")
    if parsed.username or parsed.password:
        raise ResearchEgressError("EGRESS_CREDENTIALS_IN_URL_DENY")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ResearchEgressError("EGRESS_HOST_MISSING")
    if host in ("localhost", "metadata.google.internal") or _is_blocked_ip(host):
        raise ResearchEgressError("EGRESS_SSRF_BLOCKED")
    if not _domain_allowed(host, allowlist):
        raise ResearchEgressError(f"EGRESS_DOMAIN_NOT_ALLOWED:{host}")
    port = parsed.port or 443
    return host, port


def _validate_content_type(content_type: str) -> str:
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type not in ALLOWED_CONTENT_TYPES:
        raise ResearchEgressError(f"EGRESS_CONTENT_TYPE_DENY:{media_type or 'missing'}")
    return media_type


@dataclass(frozen=True)
class ResearchFetchResult:
    url: str
    domain: str
    status_code: int
    content_type: str
    body_text: str
    content_sha256: str
    fetched_at_epoch: int
    bytes_read: int
    qa_h01_review_required: bool = field(default=True, init=False)
    auto_trusted: bool = field(default=False, init=False)
    write_performed: bool = field(default=False, init=False)


# Signature: (url, max_bytes, timeout_seconds) -> (status_code, content_type, body_bytes)
HttpGetTransport = Callable[[str, int, float], tuple[int, str, bytes]]
DnsResolver = Callable[[str, int], list[str]]
RequestOpener = Callable[[urllib.request.Request, float], Any]


def _default_dns_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ResearchEgressError(f"EGRESS_DNS_RESOLVE_FAILED:{host}") from exc
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip = str(sockaddr[0])
            if ip not in ips:
                ips.append(ip)
    if not ips:
        raise ResearchEgressError(f"EGRESS_DNS_RESOLVE_FAILED:{host}")
    return ips


def _assert_host_public_dns(host: str, port: int, resolver: DnsResolver) -> list[str]:
    ips = resolver(host, port)
    if not ips:
        raise ResearchEgressError(f"EGRESS_DNS_RESOLVE_FAILED:{host}")
    for ip_str in ips:
        try:
            ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise ResearchEgressError("EGRESS_SSRF_DNS_BLOCKED") from exc
        if _is_blocked_ip(ip_str):
            raise ResearchEgressError("EGRESS_SSRF_DNS_BLOCKED")
    return ips


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent urllib from silently following redirects without SSRF/allowlist re-validation."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None

    def http_error_301(self, req: Any, fp: Any, code: int, msg: str, headers: Any) -> Any:
        return fp

    http_error_302 = http_error_301
    http_error_303 = http_error_301
    http_error_307 = http_error_301
    http_error_308 = http_error_301


def _default_no_redirect_open(req: urllib.request.Request, timeout_seconds: float) -> Any:
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(req, timeout=timeout_seconds)


def build_safe_http_get_transport(
    *,
    allowed_domains: frozenset[str],
    max_redirects: int = 3,
    user_agent: str = "AI-Company-OS-Research/1.0 (+read-only)",
    resolver: DnsResolver | None = None,
    opener_fn: RequestOpener | None = None,
) -> HttpGetTransport:
    """Build a stdlib-only GET transport with DNS-SSRF checks, redirect re-validation, and size cap."""
    if not (0 <= max_redirects <= 5):
        raise ResearchEgressError("EGRESS_LIMIT_INVALID")
    normalized_allowlist = frozenset(_normalize_domain(d) for d in allowed_domains)
    dns_resolver = resolver or _default_dns_resolver
    open_req = opener_fn or _default_no_redirect_open

    def _transport(url: str, max_bytes: int, timeout_seconds: float) -> tuple[int, str, bytes]:
        current_url = url.strip()
        for hop in range(max_redirects + 1):
            host, port = _validate_target_url(current_url, normalized_allowlist)
            _assert_host_public_dns(host, port, dns_resolver)

            req = urllib.request.Request(
                current_url,
                headers={
                    "User-Agent": user_agent,
                    "Accept": "text/html, application/json, text/plain, application/xml, text/csv;q=0.9",
                },
                method="GET",
            )
            try:
                resp = open_req(req, timeout_seconds)
            except urllib.error.HTTPError as exc:
                raise ResearchEgressError(f"EGRESS_HTTP_ERROR:{exc.code}") from exc
            except ResearchEgressError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ResearchEgressError("EGRESS_NETWORK_ERROR") from exc

            try:
                status_code = int(getattr(resp, "status", resp.getcode()))
                headers = getattr(resp, "headers", None)
                location = headers.get("Location") if headers is not None else None
                if status_code in (301, 302, 303, 307, 308):
                    if not location:
                        raise ResearchEgressError("EGRESS_REDIRECT_MISSING_LOCATION")
                    if hop >= max_redirects:
                        raise ResearchEgressError("EGRESS_TOO_MANY_REDIRECTS")
                    current_url = urljoin(current_url, str(location).strip())
                    continue

                if not (200 <= status_code < 300):
                    raise ResearchEgressError(f"EGRESS_HTTP_ERROR:{status_code}")

                content_type = str(headers.get("Content-Type", "")) if headers is not None else ""
                _validate_content_type(content_type)

                raw_bytes = resp.read(max_bytes + 1)
                if not isinstance(raw_bytes, (bytes, bytearray)):
                    raise ResearchEgressError("EGRESS_INVALID_RESPONSE_BODY")
                if len(raw_bytes) > max_bytes:
                    raise ResearchEgressError("EGRESS_RESPONSE_TOO_LARGE")
                return status_code, content_type, bytes(raw_bytes)
            finally:
                close_fn = getattr(resp, "close", None)
                if callable(close_fn):
                    close_fn()

        raise ResearchEgressError("EGRESS_TOO_MANY_REDIRECTS")

    return _transport


class ReadOnlyResearchWebEgress:
    """Fail-closed GET-only research gateway with domain allowlist, quota and audit trail."""

    def __init__(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        department: str,
        allowed_domains: frozenset[str],
        egress_enabled: bool = False,
        allowed_departments: frozenset[str] = frozenset({"research"}),
        max_requests: int = 10,
        max_bytes: int = 262_144,
        timeout_seconds: float = 8.0,
        transport: HttpGetTransport | None = None,
    ) -> None:
        if not tenant_id or not agent_id or not department:
            raise ResearchEgressError("EGRESS_CONTEXT_INVALID")
        if max_requests <= 0 or max_bytes <= 0 or timeout_seconds <= 0:
            raise ResearchEgressError("EGRESS_LIMIT_INVALID")
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self.department = department.strip().lower()
        self.allowed_domains = frozenset(_normalize_domain(d) for d in allowed_domains)
        self.egress_enabled = bool(egress_enabled)
        self.allowed_departments = frozenset(d.strip().lower() for d in allowed_departments)
        self.max_requests = max_requests
        self.max_bytes = max_bytes
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        self._requests_used = 0
        self.audit_log: list[dict[str, Any]] = []

    @property
    def requests_remaining(self) -> int:
        return max(0, self.max_requests - self._requests_used)

    def _record_audit(self, *, url: str, outcome: str, reason: str, content_sha256: str | None = None, status_code: int | None = None) -> None:
        entry = {
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "department": self.department,
            "method": "GET",
            "url_sha256": _sha256_text(url),
            "outcome": outcome,
            "reason": reason,
            "status_code": status_code,
            "content_sha256": content_sha256,
            "at_epoch": int(time.time()),
        }
        entry["record_digest"] = _sha256_text(json.dumps(entry, sort_keys=True, separators=(",", ":")))
        self.audit_log.append(entry)

    def _validate_url(self, url: str) -> str:
        host, _port = _validate_target_url(url, self.allowed_domains)
        return host

    def fetch_public_source(self, url: str) -> ResearchFetchResult:
        """Fetch an allowlisted HTTPS public URL using read-only GET and quarantine metadata."""
        if not self.egress_enabled:
            self._record_audit(url=str(url), outcome="HOLD", reason="EGRESS_DISABLED_BY_POLICY")
            raise ResearchEgressError("EGRESS_DISABLED_BY_POLICY", decision="HOLD")
        if self.department not in self.allowed_departments:
            self._record_audit(url=str(url), outcome="DENY", reason="EGRESS_DEPARTMENT_DENY")
            raise ResearchEgressError(f"EGRESS_DEPARTMENT_DENY:{self.department}")
        if self._requests_used >= self.max_requests:
            self._record_audit(url=str(url), outcome="DENY", reason="EGRESS_QUOTA_EXCEEDED")
            raise ResearchEgressError("EGRESS_QUOTA_EXCEEDED")

        try:
            host = self._validate_url(url)
        except ResearchEgressError as exc:
            self._record_audit(url=str(url), outcome=exc.decision, reason=exc.code)
            raise

        if self._transport is None:
            self._record_audit(url=url, outcome="HOLD", reason="EGRESS_TRANSPORT_NOT_CONFIGURED")
            raise ResearchEgressError("EGRESS_TRANSPORT_NOT_CONFIGURED", decision="HOLD")

        self._requests_used += 1
        try:
            status_code, content_type, raw_bytes = self._transport(url.strip(), self.max_bytes, self.timeout_seconds)
            _validate_content_type(str(content_type))
        except ResearchEgressError as exc:
            self._record_audit(url=url, outcome=exc.decision, reason=exc.code)
            raise
        if not isinstance(raw_bytes, (bytes, bytearray)):
            self._record_audit(url=url, outcome="DENY", reason="EGRESS_INVALID_RESPONSE_BODY", status_code=status_code)
            raise ResearchEgressError("EGRESS_INVALID_RESPONSE_BODY")
        if len(raw_bytes) > self.max_bytes:
            self._record_audit(url=url, outcome="DENY", reason="EGRESS_RESPONSE_TOO_LARGE", status_code=status_code)
            raise ResearchEgressError("EGRESS_RESPONSE_TOO_LARGE")

        body_text = bytes(raw_bytes).decode("utf-8", errors="replace")
        content_sha = _sha256_text(body_text)
        self._record_audit(url=url, outcome="ALLOW_QUARANTINED", reason="OK", content_sha256=content_sha, status_code=status_code)
        return ResearchFetchResult(
            url=url.strip(),
            domain=host,
            status_code=int(status_code),
            content_type=str(content_type),
            body_text=body_text,
            content_sha256=content_sha,
            fetched_at_epoch=int(time.time()),
            bytes_read=len(raw_bytes),
        )
