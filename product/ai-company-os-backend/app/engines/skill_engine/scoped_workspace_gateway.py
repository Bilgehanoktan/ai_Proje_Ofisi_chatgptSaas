"""Server-side jailed workspace tool gateway for AI CEO Software & Project Factory.

Enforces path jailing, extension allowlists, secret/config path denial, agent grant
verification, size/count quotas, unified diffs, and reversible archival.
"""
from __future__ import annotations

import difflib
import hashlib
import shutil
import time
from pathlib import Path
from typing import Any


ALLOWED_EXTENSIONS = frozenset({
    ".py", ".ts", ".tsx", ".js", ".jsx", ".cjs", ".mjs",
    ".html", ".css", ".json", ".md", ".txt", ".sql", ".svg",
})
BLOCKED_NAME_PARTS = frozenset({
    ".env", ".git", "id_rsa", "id_ed25519", ".pem", ".key",
    "secrets", "credentials", "node_modules", "__pycache__", ".next",
})
MAX_FILE_BYTES = 256 * 1024
MAX_FILES_PER_SANDBOX = 120
MAX_TOTAL_BYTES = 4 * 1024 * 1024


class WorkspaceSandboxError(Exception):
    """Fail-closed error raised when a workspace tool request violates sandbox policy."""

    def __init__(self, code: str, status_code: int = 403) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class ScopedWorkspaceToolGateway:
    """Isolated, grant-checked file gateway confined strictly to `sandbox_root`."""

    def __init__(self, sandbox_root: Path) -> None:
        self.sandbox_root = sandbox_root.resolve()
        self.sandbox_root.mkdir(parents=True, exist_ok=True)
        self.audit_log: list[dict[str, Any]] = []

    def _require_admitted(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
        action: str,
        rel_path: str | None = None,
        allowed_extensions: frozenset[str] | set[str] | None = None,
        allowed_prefixes: tuple[str, ...] | None = None,
    ) -> None:
        if grant_active is not True or dec22a_admitted is not True or action not in allowed_actions:
            raise WorkspaceSandboxError("AGENT_ACTION_DENIED", 403)
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise WorkspaceSandboxError("AGENT_ACTION_DENIED", 403)
        if rel_path is not None:
            norm = rel_path.strip().replace("\\", "/").lstrip("/")
            if allowed_extensions is not None:
                ext = Path(norm).suffix.lower()
                if ext not in allowed_extensions:
                    raise WorkspaceSandboxError("AGENT_SCOPE_EXTENSION_DENIED", 403)
            if allowed_prefixes is not None and not any(norm == p or norm.startswith(p) for p in allowed_prefixes):
                raise WorkspaceSandboxError("AGENT_SCOPE_PATH_DENIED", 403)

    def _resolve_jailed(self, rel_path: str, *, allow_missing_ext: bool = False) -> tuple[Path, str]:
        if not isinstance(rel_path, str):
            raise WorkspaceSandboxError("INVALID_SANDBOX_PATH", 403)
        cleaned = rel_path.strip().replace("\\", "/")
        if not cleaned or cleaned.startswith("/") or ":" in cleaned or "\x00" in cleaned:
            raise WorkspaceSandboxError("INVALID_SANDBOX_PATH", 403)
        parts = [p for p in cleaned.split("/") if p]
        if not parts or any(p in (".", "..") for p in parts):
            raise WorkspaceSandboxError("PATH_TRAVERSAL_BLOCKED", 403)
        for part in parts:
            low = part.lower()
            if low == ".trash" or any(b in low for b in BLOCKED_NAME_PARTS):
                raise WorkspaceSandboxError("BLOCKED_SENSITIVE_PATH", 403)
        candidate = (self.sandbox_root / Path(*parts))
        for parent in [candidate, *candidate.parents]:
            if parent == self.sandbox_root:
                break
            if parent.exists() and parent.is_symlink():
                raise WorkspaceSandboxError("SYMLINK_ESCAPE_BLOCKED", 403)
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.sandbox_root) or resolved == self.sandbox_root:
            raise WorkspaceSandboxError("PATH_TRAVERSAL_BLOCKED", 403)
        if not allow_missing_ext and resolved.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise WorkspaceSandboxError("EXTENSION_NOT_ALLOWED", 403)
        norm = "/".join(parts)
        return resolved, norm

    def _record_audit(self, agent_id: str, action: str, rel_path: str, before: bytes | None, after: bytes | None) -> None:
        self.audit_log.append({
            "agent_id": agent_id,
            "action": action,
            "path": rel_path,
            "sha256_before": _sha256_bytes(before) if before is not None else None,
            "sha256_after": _sha256_bytes(after) if after is not None else None,
            "timestamp_ms": time.time_ns() // 1_000_000,
        })

    def _active_files(self) -> list[Path]:
        files: list[Path] = []
        for p in sorted(self.sandbox_root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(self.sandbox_root).as_posix()
                if rel.startswith(".trash/"):
                    continue
                files.append(p)
        return files

    def list_files(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
    ) -> list[str]:
        self._require_admitted(
            agent_id=agent_id,
            grant_active=grant_active,
            dec22a_admitted=dec22a_admitted,
            allowed_actions=allowed_actions,
            action="list_files",
        )
        items = [p.relative_to(self.sandbox_root).as_posix() for p in self._active_files()]
        self._record_audit(agent_id, "list_files", ".", None, None)
        return items

    def read_file(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
        rel_path: str,
    ) -> str:
        self._require_admitted(
            agent_id=agent_id,
            grant_active=grant_active,
            dec22a_admitted=dec22a_admitted,
            allowed_actions=allowed_actions,
            action="read_file",
        )
        target, norm = self._resolve_jailed(rel_path)
        if not target.is_file():
            raise WorkspaceSandboxError("SANDBOX_FILE_NOT_FOUND", 404)
        raw = target.read_bytes()
        self._record_audit(agent_id, "read_file", norm, raw, raw)
        return raw.decode("utf-8")

    def write_file(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
        rel_path: str,
        content: str,
        allowed_extensions: frozenset[str] | set[str] | None = None,
        allowed_prefixes: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        self._require_admitted(
            agent_id=agent_id,
            grant_active=grant_active,
            dec22a_admitted=dec22a_admitted,
            allowed_actions=allowed_actions,
            action="write_file",
            rel_path=rel_path,
            allowed_extensions=allowed_extensions,
            allowed_prefixes=allowed_prefixes,
        )
        if not isinstance(content, str):
            raise WorkspaceSandboxError("INVALID_FILE_CONTENT", 422)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise WorkspaceSandboxError("FILE_SIZE_LIMIT_EXCEEDED", 413)
        target, norm = self._resolve_jailed(rel_path)
        before = target.read_bytes() if target.is_file() else None
        existing = self._active_files()
        if before is None and len(existing) >= MAX_FILES_PER_SANDBOX:
            raise WorkspaceSandboxError("SANDBOX_FILE_COUNT_EXCEEDED", 413)
        total_after = sum(p.stat().st_size for p in existing if p != target) + len(encoded)
        if total_after > MAX_TOTAL_BYTES:
            raise WorkspaceSandboxError("SANDBOX_TOTAL_SIZE_EXCEEDED", 413)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(encoded)
        self._record_audit(agent_id, "write_file", norm, before, encoded)
        return {"path": norm, "bytes": len(encoded), "sha256": _sha256_bytes(encoded)}

    def apply_patch(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
        rel_path: str,
        target_text: str,
        replacement_text: str,
    ) -> dict[str, Any]:
        self._require_admitted(
            agent_id=agent_id,
            grant_active=grant_active,
            dec22a_admitted=dec22a_admitted,
            allowed_actions=allowed_actions,
            action="apply_patch",
        )
        target, norm = self._resolve_jailed(rel_path)
        if not target.is_file():
            raise WorkspaceSandboxError("SANDBOX_FILE_NOT_FOUND", 404)
        before = target.read_bytes()
        text = before.decode("utf-8")
        if not target_text or target_text not in text:
            raise WorkspaceSandboxError("PATCH_TARGET_NOT_FOUND", 409)
        updated = text.replace(target_text, replacement_text, 1)
        encoded = updated.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise WorkspaceSandboxError("FILE_SIZE_LIMIT_EXCEEDED", 413)
        target.write_bytes(encoded)
        self._record_audit(agent_id, "apply_patch", norm, before, encoded)
        return {"path": norm, "bytes": len(encoded), "sha256": _sha256_bytes(encoded)}

    def archive_file(
        self,
        *,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_actions: frozenset[str] | set[str],
        rel_path: str,
    ) -> dict[str, Any]:
        self._require_admitted(
            agent_id=agent_id,
            grant_active=grant_active,
            dec22a_admitted=dec22a_admitted,
            allowed_actions=allowed_actions,
            action="archive_file",
        )
        target, norm = self._resolve_jailed(rel_path)
        if not target.is_file():
            raise WorkspaceSandboxError("SANDBOX_FILE_NOT_FOUND", 404)
        before = target.read_bytes()
        trash_target = self.sandbox_root / ".trash" / norm
        trash_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(target), str(trash_target))
        self._record_audit(agent_id, "archive_file", norm, before, None)
        return {"path": norm, "archived_to": f".trash/{norm}"}

    def compute_manifest(self) -> dict[str, Any]:
        files: dict[str, str] = {}
        total_bytes = 0
        for p in self._active_files():
            rel = p.relative_to(self.sandbox_root).as_posix()
            raw = p.read_bytes()
            total_bytes += len(raw)
            files[rel] = _sha256_bytes(raw)
        digest_payload = "|".join(f"{k}={v}" for k, v in sorted(files.items())).encode("utf-8")
        return {
            "files": files,
            "digest": _sha256_bytes(digest_payload),
            "file_count": len(files),
            "total_bytes": total_bytes,
        }

    def compute_unified_diff(self, baseline: dict[str, str]) -> str:
        current: dict[str, str] = {}
        for p in self._active_files():
            rel = p.relative_to(self.sandbox_root).as_posix()
            current[rel] = p.read_text("utf-8", errors="replace")
        chunks: list[str] = []
        for rel in sorted(set(baseline) | set(current)):
            old_lines = baseline.get(rel, "").splitlines(keepends=True)
            new_lines = current.get(rel, "").splitlines(keepends=True)
            if old_lines == new_lines:
                continue
            diff = difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
            )
            chunks.append("".join(diff))
        return "\n".join(chunks)
