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
import time
from typing import Any, Callable
from urllib.parse import urlparse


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
        if not _domain_allowed(host, self.allowed_domains):
            raise ResearchEgressError(f"EGRESS_DOMAIN_NOT_ALLOWED:{host}")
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
        status_code, content_type, raw_bytes = self._transport(url.strip(), self.max_bytes, self.timeout_seconds)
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
