"""Faz 7E: GitHub Read-Only Integration Adapter (fail-closed, revocable, audited).

Invariants:
  - Write operations (push/merge/create/delete) are always rejected (`GITHUB_WRITE_FORBIDDEN_HOLD`).
  - External network egress is blocked by default (`EXTERNAL_EGRESS_HOLD`) unless an explicit
    authorized local/mock transport is injected or read-only local repository inspection is used.
  - Revoking a connection immediately denies all subsequent reads (`INTEGRATION_REVOKED_DENY`).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Callable


class IntegrationError(ValueError):
    def __init__(self, code: str, decision: str = "HOLD") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


def _audit_digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass
class GitHubConnection:
    connection_id: str
    tenant_id: str
    allowed_repos: frozenset[str]
    active: bool = True


class GitHubReadOnlyAdapter:
    """Authorized read-only GitHub adapter with repo allowlist, revocation, and audit trail."""

    def __init__(
        self,
        connection: GitHubConnection,
        *,
        transport: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        if not connection.connection_id or not connection.tenant_id or not connection.allowed_repos:
            raise IntegrationError("GITHUB_CONNECTION_INVALID", decision="DENY")
        self.connection = connection
        self._transport = transport
        self.audit_log: list[dict[str, Any]] = []

    def revoke(self, *, reason: str) -> None:
        self.connection.active = False
        self.audit_log.append({
            "action": "REVOKE",
            "connection_id": self.connection.connection_id,
            "tenant_id": self.connection.tenant_id,
            "reason": reason,
        })

    def request_operation(self, *, repo: str, operation: str, path: str = "") -> dict[str, Any]:
        if not self.connection.active:
            raise IntegrationError("INTEGRATION_REVOKED_DENY", decision="DENY")
        op = operation.upper().strip()
        if op not in ("READ_REPO", "READ_FILE", "LIST_COMMITS"):
            raise IntegrationError(f"GITHUB_WRITE_FORBIDDEN_HOLD:{op}", decision="HOLD")
        if repo not in self.connection.allowed_repos:
            raise IntegrationError(f"GITHUB_REPO_SCOPE_DENY:{repo}", decision="DENY")
        if self._transport is None:
            raise IntegrationError("EXTERNAL_EGRESS_HOLD:GITHUB", decision="HOLD")

        data = self._transport(repo, f"{op}:{path}")
        entry = {
            "action": op,
            "connection_id": self.connection.connection_id,
            "tenant_id": self.connection.tenant_id,
            "repo": repo,
            "path": path,
            "read_only": True,
            "response_digest": _audit_digest(data),
        }
        self.audit_log.append(entry)
        return {
            "repo": repo,
            "operation": op,
            "read_only": True,
            "data": data,
            "audit_digest": entry["response_digest"],
        }
