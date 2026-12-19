"""Faz 7G: Google Drive Read-Only Adapter Contract (tenant/folder scoped, revocable, fail-closed)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .github_readonly_adapter import IntegrationError, _audit_digest


@dataclass
class GoogleDriveConnection:
    connection_id: str
    tenant_id: str
    allowed_folder_ids: frozenset[str]
    active: bool = True


class GoogleDriveReadOnlyAdapter:
    """Authorized read-only Google Drive adapter with folder allowlist, revocation, and egress hold."""

    def __init__(
        self,
        connection: GoogleDriveConnection,
        *,
        transport: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        if not connection.connection_id or not connection.tenant_id or not connection.allowed_folder_ids:
            raise IntegrationError("GDRIVE_CONNECTION_INVALID", decision="DENY")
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

    def read_file(self, *, folder_id: str, file_id: str, operation: str = "READ_FILE") -> dict[str, Any]:
        if not self.connection.active:
            raise IntegrationError("INTEGRATION_REVOKED_DENY", decision="DENY")
        if operation.upper().strip() not in ("READ_FILE", "LIST_FOLDER"):
            raise IntegrationError(f"GDRIVE_WRITE_FORBIDDEN_HOLD:{operation}", decision="HOLD")
        if folder_id not in self.connection.allowed_folder_ids:
            raise IntegrationError(f"GDRIVE_FOLDER_SCOPE_DENY:{folder_id}", decision="DENY")
        if self._transport is None:
            raise IntegrationError("EXTERNAL_EGRESS_HOLD:GOOGLE_DRIVE", decision="HOLD")

        data = self._transport(folder_id, file_id)
        digest = _audit_digest(data)
        self.audit_log.append({
            "action": operation.upper().strip(),
            "connection_id": self.connection.connection_id,
            "tenant_id": self.connection.tenant_id,
            "folder_id": folder_id,
            "file_id": file_id,
            "read_only": True,
            "response_digest": digest,
        })
        return {
            "folder_id": folder_id,
            "file_id": file_id,
            "read_only": True,
            "data": data,
            "audit_digest": digest,
        }
