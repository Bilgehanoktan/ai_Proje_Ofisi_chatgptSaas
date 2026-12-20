"""Alan 10: Isolated Local Skill & Tool Executor (fail-closed sandbox, allowlisted pure tools, audited).

Invariants:
  - Only explicitly allowlisted pure local tools (`text_stats`, `markdown_report_formatter`, `safe_json_extract`)
    may execute. Shell, filesystem traversal, and network tools are always rejected (`TOOL_SANDBOX_DENY`).
  - Every execution requires an active agent grant matching the tool allowlist and appends a SHA-256
    audited record without exposing secrets.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any


class ToolSandboxError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


def _sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


_FORBIDDEN_TOOLS = frozenset({"shell", "exec", "subprocess", "http_fetch", "file_delete", "fs_write"})


def _tool_text_stats(args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text", "")
    if type(text) is not str:
        raise ToolSandboxError("TOOL_ARG_INVALID:text")
    words = re.findall(r"\b\w+\b", text)
    lines = [l for l in text.splitlines() if l.strip()]
    return {
        "char_count": len(text),
        "word_count": len(words),
        "non_empty_lines": len(lines),
    }


def _tool_markdown_report_formatter(args: dict[str, Any]) -> dict[str, Any]:
    title = args.get("title", "")
    bullets = args.get("bullets", [])
    summary = args.get("summary", "")
    if type(title) is not str or not title.strip() or type(summary) is not str or not isinstance(bullets, list):
        raise ToolSandboxError("TOOL_ARG_INVALID:report")
    md_lines = [f"# {title.strip()}", "", "## Yönetici Özeti", summary.strip(), "", "## Temel Bulgular"]
    for b in bullets[:20]:
        md_lines.append(f"- {str(b).strip()}")
    markdown = "\n".join(md_lines)
    return {"markdown": markdown, "section_count": 2, "bullet_count": min(len(bullets), 20)}


def _tool_safe_json_extract(args: dict[str, Any]) -> dict[str, Any]:
    payload = args.get("payload")
    keys = args.get("keys")
    if not isinstance(payload, dict) or not isinstance(keys, list) or not all(type(k) is str for k in keys):
        raise ToolSandboxError("TOOL_ARG_INVALID:extract")
    extracted = {k: payload[k] for k in keys if k in payload}
    return {"extracted": extracted, "missing_keys": [k for k in keys if k not in payload]}


_TOOL_REGISTRY = {
    "text_stats": _tool_text_stats,
    "markdown_report_formatter": _tool_markdown_report_formatter,
    "safe_json_extract": _tool_safe_json_extract,
}


class IsolatedLocalToolExecutor:
    """Executes only allowlisted pure local tools under tenant/agent authorization with full audit trail."""

    def __init__(self, *, tenant_id: str, agent_id: str, allowed_tools: frozenset[str]) -> None:
        if not tenant_id or not agent_id:
            raise ToolSandboxError("TOOL_CONTEXT_INVALID")
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self.allowed_tools = allowed_tools
        self.audit_log: list[dict[str, Any]] = []

    def execute(self, *, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        if type(tool_name) is not str or not tool_name.strip():
            raise ToolSandboxError("TOOL_NAME_INVALID")
        name = tool_name.strip()
        if name in _FORBIDDEN_TOOLS or name not in _TOOL_REGISTRY:
            raise ToolSandboxError(f"TOOL_SANDBOX_DENY:{name}")
        if name not in self.allowed_tools:
            raise ToolSandboxError(f"TOOL_AGENT_PERMISSION_DENY:{name}")
        if not isinstance(args, dict):
            raise ToolSandboxError("TOOL_ARGS_MUST_BE_DICT")

        output = _TOOL_REGISTRY[name](args)
        entry = {
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "tool_name": name,
            "input_digest": _sha256(args),
            "output_digest": _sha256(output),
            "sandbox_isolated": True,
            "external_egress": False,
        }
        self.audit_log.append(entry)
        return {"tool_name": name, "output": output, "audit": entry}


class SkillRegistry:
    """Canonical registry mapping skills to allowlisted pure local tools."""

    def __init__(self) -> None:
        self._skills: dict[str, dict[str, Any]] = {
            "skill_reporting": {"skill_id": "skill_reporting", "tools": ("markdown_report_formatter", "text_stats"), "sandbox_only": True},
            "skill_analysis": {"skill_id": "skill_analysis", "tools": ("text_stats", "safe_json_extract"), "sandbox_only": True},
            "skill_engineering": {"skill_id": "skill_engineering", "tools": ("safe_json_extract", "text_stats"), "sandbox_only": True},
        }

    def register_skill(self, *, skill_id: str, tools: tuple[str, ...]) -> dict[str, Any]:
        if not skill_id or not skill_id.strip():
            raise ToolSandboxError("SKILL_ID_INVALID")
        for t in tools:
            if t in _FORBIDDEN_TOOLS or t not in _TOOL_REGISTRY:
                raise ToolSandboxError(f"TOOL_SANDBOX_DENY:{t}")
        spec = {"skill_id": skill_id.strip(), "tools": tuple(sorted(set(tools))), "sandbox_only": True}
        self._skills[spec["skill_id"]] = spec
        return dict(spec)

    def resolve_tools_for_skills(self, skill_ids: frozenset[str] | set[str]) -> frozenset[str]:
        allowed: set[str] = set()
        for sid in skill_ids:
            spec = self._skills.get(sid)
            if spec:
                allowed.update(spec["tools"])
        return frozenset(allowed)


class CanonicalToolGateway:
    """Binds tool execution to canonical agent grants, SkillRegistry, and sandbox isolation."""

    def __init__(self, *, registry: SkillRegistry | None = None) -> None:
        self.registry = registry or SkillRegistry()
        self.audit_log: list[dict[str, Any]] = []

    def invoke_with_grant(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        grant_active: bool,
        dec22a_admitted: bool,
        allowed_skills: frozenset[str],
        tool_name: str,
        args: dict[str, Any],
    ) -> dict[str, Any]:
        if not grant_active or not dec22a_admitted:
            raise ToolSandboxError("TOOL_GRANT_REQUIRED")
        permitted = self.registry.resolve_tools_for_skills(allowed_skills)
        executor = IsolatedLocalToolExecutor(tenant_id=tenant_id, agent_id=agent_id, allowed_tools=permitted)
        result = executor.execute(tool_name=tool_name, args=args)
        result["audit"]["grant_verified"] = True
        self.audit_log.append(result["audit"])
        return result
