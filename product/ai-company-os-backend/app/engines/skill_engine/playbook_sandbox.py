"""Faz 21 #2.3: Playbook Builder & İzole Python Sandbox (Fail-Closed).

Standart kütüphane tabanlı (sıfır dış bağımlılık), fail-closed kurumsal playbook ve
izole hesaplama motoru:
  - İzole Python Sandbox:
      * `sandbox_authorized=True` açıkça verilmeden çalışma `HOLD` ile reddedilir.
      * AST doğrulaması tüm `import`, `while`, `with`, `class`, `try`, dunder/özel öznitelik
        (`__class__`, `__globals__`, vb.) ve tehlikeli yerleşik çağrıları (`open`, `eval`,
        `exec`, `getattr`, ...) derleme öncesi `DENY` ile engeller.
      * Dosya sistemi, ağ ve alt süreç erişimi sıfırdır (`network_access=False`,
        `filesystem_access=False`).
      * Döngüler `safe_range` (en fazla 100.000 eleman) ve çıktı tamponu (4.000 karakter)
        ile sınırlıdır.
  - Playbook Builder:
      * Kiracı (`tenant_id`) izoleli, atomik JSON kalıcılı çok adımlı iş akışı şablonları.
      * `python_calc` adımları kaydedilirken AST doğrulamasından geçer; güvensiz kod
        kaydedilemez.
      * Tüm playbook ve çalışma kayıtlarında `auto_execute=False`,
        `h01_approval_required=True`, `outbound_send_allowed=False` kilitleri değişmez.
"""
from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import statistics
import threading
import time
from typing import Any

_IDENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")

ALLOWED_STEP_KINDS = frozenset(
    {
        "rag_lookup",
        "python_calc",
        "draft_memo",
        "h01_approval_gate",
    }
)

MAX_CODE_CHARS = 4000
MAX_CODE_LINES = 120
MAX_RANGE_ITEMS = 100_000
MAX_STDOUT_CHARS = 4000
MAX_STEPS_PER_PLAYBOOK = 20

_FORBIDDEN_AST_NODES = (
    ast.Import,
    ast.ImportFrom,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.AsyncFor,
    ast.AsyncFunctionDef,
    ast.Await,
    ast.ClassDef,
    ast.Global,
    ast.Nonlocal,
    ast.Try,
    ast.Raise,
    ast.Delete,
    ast.Yield,
    ast.YieldFrom,
)

_FORBIDDEN_NAMES = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "type",
        "object",
        "super",
        "memoryview",
        "help",
        "exit",
        "quit",
        "__import__",
        "__builtins__",
        "__loader__",
        "__spec__",
    }
)


class PlaybookSandboxError(ValueError):
    """Fail-closed error raised on unauthorized, unsafe, or invalid playbook/sandbox operations."""

    def __init__(self, code: str, decision: str = "DENY", detail: str = "") -> None:
        self.code = code
        self.decision = decision
        self.detail = detail
        msg = f"{code}:{detail}" if detail else code
        super().__init__(msg)


def _require_ident(value: Any, field_name: str) -> str:
    if type(value) is not str or not _IDENT_RE.fullmatch(value.strip()):
        raise PlaybookSandboxError("PLAYBOOK_INVALID_INPUT_DENY", detail=field_name)
    return value.strip()


def _safe_range(*args: int) -> range:
    r = range(*args)
    if len(r) > MAX_RANGE_ITEMS:
        raise PlaybookSandboxError("SANDBOX_RANGE_LIMIT_DENY", detail=f"len={len(r)}")
    return r


def _to_json_safe(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_to_json_safe(v, depth + 1) for v in value[:200]]
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v, depth + 1) for k, v in list(value.items())[:200]}
    return str(value)


def validate_sandbox_code(code: str) -> ast.Module:
    """Parse and statically verify Python code against fail-closed sandbox AST rules."""
    if type(code) is not str or not code.strip():
        raise PlaybookSandboxError("SANDBOX_EMPTY_CODE_DENY", detail="code")
    if len(code) > MAX_CODE_CHARS:
        raise PlaybookSandboxError("SANDBOX_CODE_TOO_LARGE_DENY", detail=f"len={len(code)}")
    if code.count("\n") + 1 > MAX_CODE_LINES:
        raise PlaybookSandboxError("SANDBOX_TOO_MANY_LINES_DENY", detail="lines")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        raise PlaybookSandboxError("SANDBOX_SYNTAX_ERROR_DENY", detail=str(exc.msg)) from exc

    for node in ast.walk(tree):
        if isinstance(node, _FORBIDDEN_AST_NODES):
            raise PlaybookSandboxError("SANDBOX_FORBIDDEN_SYNTAX_DENY", detail=type(node).__name__)
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise PlaybookSandboxError("SANDBOX_FORBIDDEN_ATTR_DENY", detail=node.attr)
        if isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in _FORBIDDEN_NAMES:
                raise PlaybookSandboxError("SANDBOX_FORBIDDEN_NAME_DENY", detail=node.id)
        if isinstance(node, ast.FunctionDef):
            if node.name.startswith("_"):
                raise PlaybookSandboxError("SANDBOX_FORBIDDEN_NAME_DENY", detail=node.name)
    return tree


class _SafeMathNamespace:
    """Read-only facade exposing safe pure math functions."""

    ceil = staticmethod(math.ceil)
    floor = staticmethod(math.floor)
    sqrt = staticmethod(math.sqrt)
    log = staticmethod(math.log)
    log10 = staticmethod(math.log10)
    fabs = staticmethod(math.fabs)
    isclose = staticmethod(math.isclose)
    pi = math.pi
    e = math.e


class _SafeStatsNamespace:
    """Read-only facade exposing safe pure statistics functions."""

    mean = staticmethod(statistics.mean)
    median = staticmethod(statistics.median)
    stdev = staticmethod(statistics.stdev)
    pstdev = staticmethod(statistics.pstdev)


@dataclass(frozen=True)
class SandboxRunResult:
    ok: bool
    status: str
    stdout: str
    result: Any
    duration_ms: float
    network_access: bool = False
    filesystem_access: bool = False
    auto_execute: bool = False
    error: str = ""


class IsolatedPythonSandbox:
    """AST-validated, zero-I/O, zero-network pure-calculation Python sandbox."""

    def execute(
        self,
        code: str,
        *,
        inputs: dict[str, Any] | None = None,
        sandbox_authorized: bool = False,
    ) -> SandboxRunResult:
        if sandbox_authorized is not True:
            raise PlaybookSandboxError("SANDBOX_EXECUTION_NOT_AUTHORIZED_HOLD", decision="HOLD")

        tree = validate_sandbox_code(code)
        stdout_parts: list[str] = []
        stdout_len = 0

        def _safe_print(*args: Any, sep: str = " ", end: str = "\n") -> None:
            nonlocal stdout_len
            chunk = sep.join(str(a) for a in args) + end
            if stdout_len + len(chunk) > MAX_STDOUT_CHARS:
                raise PlaybookSandboxError("SANDBOX_STDOUT_LIMIT_DENY", detail="stdout")
            stdout_parts.append(chunk)
            stdout_len += len(chunk)

        safe_builtins: dict[str, Any] = {
            "abs": abs,
            "all": all,
            "any": any,
            "bool": bool,
            "dict": dict,
            "enumerate": enumerate,
            "float": float,
            "int": int,
            "len": len,
            "list": list,
            "max": max,
            "min": min,
            "pow": pow,
            "print": _safe_print,
            "range": _safe_range,
            "reversed": reversed,
            "round": round,
            "set": set,
            "sorted": sorted,
            "str": str,
            "sum": sum,
            "tuple": tuple,
            "zip": zip,
        }

        safe_inputs = _to_json_safe(inputs or {})
        env: dict[str, Any] = {
            "__builtins__": safe_builtins,
            "inputs": safe_inputs,
            "math": _SafeMathNamespace(),
            "stats": _SafeStatsNamespace(),
            "result": None,
        }

        t0 = time.perf_counter()
        try:
            compiled = compile(tree, "<isolated_sandbox>", "exec")
            exec(compiled, env, env)
        except PlaybookSandboxError:
            raise
        except Exception as exc:
            dt = round((time.perf_counter() - t0) * 1000.0, 2)
            return SandboxRunResult(
                ok=False,
                status="RUNTIME_ERROR",
                stdout="".join(stdout_parts),
                result=None,
                duration_ms=dt,
                error=f"{type(exc).__name__}: {exc}",
            )

        dt = round((time.perf_counter() - t0) * 1000.0, 2)
        return SandboxRunResult(
            ok=True,
            status="OK",
            stdout="".join(stdout_parts),
            result=_to_json_safe(env.get("result")),
            duration_ms=dt,
        )


@dataclass(frozen=True)
class PlaybookStep:
    step_id: str
    title: str
    kind: str
    department_slug: str
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CompanyPlaybook:
    playbook_id: str
    tenant_id: str
    title: str
    department_slug: str
    description: str
    steps: list[PlaybookStep]
    created_at_epoch: int
    auto_execute: bool = False
    h01_approval_required: bool = True
    outbound_send_allowed: bool = False


class PlaybookRegistry:
    """Thread-safe, tenant-isolated Playbook Builder & dry-run executor with atomic JSON persistence."""

    def __init__(
        self,
        *,
        storage_path: str | Path | None = None,
        sandbox: IsolatedPythonSandbox | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._storage_path = Path(storage_path) if storage_path is not None else None
        self._sandbox = sandbox or IsolatedPythonSandbox()
        self._playbooks: dict[tuple[str, str], CompanyPlaybook] = {}
        if self._storage_path is not None and self._storage_path.exists():
            self._load_from_disk()

    def seed_default_playbooks(self, *, tenant_id: str, now_epoch: int | None = None) -> list[dict[str, Any]]:
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            existing = [p for (ptid, _pid), p in self._playbooks.items() if ptid == tid]
            if existing:
                return [asdict(p) for p in existing]
            now = int(now_epoch if now_epoch is not None else time.time())
            p1 = self.create_playbook(
                tenant_id=tid,
                playbook_id="monthly-budget-variance",
                title="Aylık Bütçe Sapma ve Tasarruf Analizi",
                department_slug="finance",
                description="Planlanan ve gerçekleşen harcamaları izole Python sandbox içinde karşılaştırır ve H01 onay taslağı hazırlar.",
                steps=[
                    {
                        "step_id": "calc-variance",
                        "title": "Bütçe Sapma Hesabı",
                        "kind": "python_calc",
                        "department_slug": "finance",
                        "config": {
                            "code": (
                                "planned = float(inputs.get('planned_usd', 1000))\n"
                                "actual = float(inputs.get('actual_usd', 750))\n"
                                "variance = round(planned - actual, 2)\n"
                                "ratio_pct = round((actual / planned) * 100, 1) if planned > 0 else 0.0\n"
                                "result = {'planned_usd': planned, 'actual_usd': actual, 'variance_usd': variance, 'usage_pct': ratio_pct}\n"
                            )
                        },
                    },
                    {
                        "step_id": "draft-memo",
                        "title": "Finans Özeti Taslağı",
                        "kind": "draft_memo",
                        "department_slug": "finance",
                        "config": {"template": "H01 incelemesi için aylık bütçe sapma özeti."},
                    },
                    {
                        "step_id": "h01-signoff",
                        "title": "H01 İnsan CEO Onay Kapısı",
                        "kind": "h01_approval_gate",
                        "department_slug": "operations",
                        "config": {"required_role": "human-ceo-h01"},
                    },
                ],
                now_epoch=now,
            )
            p2 = self.create_playbook(
                tenant_id=tid,
                playbook_id="department-kpi-review",
                title="Departman KPI ve Kalite İnceleme Akışı",
                department_slug="operations",
                description="Departman belgelerini RAG üzerinden tarar, KPI ortalamasını hesaplar ve H01 onayına sunar.",
                steps=[
                    {
                        "step_id": "rag-check",
                        "title": "Departman Belge Taraması",
                        "kind": "rag_lookup",
                        "department_slug": "operations",
                        "config": {"query": "KPI hedef kalite"},
                    },
                    {
                        "step_id": "kpi-avg",
                        "title": "KPI Ortalama Hesabı",
                        "kind": "python_calc",
                        "department_slug": "operations",
                        "config": {
                            "code": (
                                "scores = inputs.get('scores', [85, 90, 92])\n"
                                "result = {'count': len(scores), 'mean': round(stats.mean(scores), 2) if scores else 0.0}\n"
                            )
                        },
                    },
                    {
                        "step_id": "h01-gate",
                        "title": "H01 Yayın Onayı",
                        "kind": "h01_approval_gate",
                        "department_slug": "operations",
                        "config": {"required_role": "human-ceo-h01"},
                    },
                ],
                now_epoch=now,
            )
            return [p1, p2]

    def create_playbook(
        self,
        *,
        tenant_id: str,
        playbook_id: str,
        title: str,
        department_slug: str,
        description: str,
        steps: list[dict[str, Any]],
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        pid = _require_ident(playbook_id, "playbook_id")
        dept = _require_ident(department_slug, "department_slug").lower()
        if type(title) is not str or not title.strip() or len(title.strip()) > 160:
            raise PlaybookSandboxError("PLAYBOOK_INVALID_INPUT_DENY", detail="title")
        if type(description) is not str or len(description) > 600:
            raise PlaybookSandboxError("PLAYBOOK_INVALID_INPUT_DENY", detail="description")
        if not isinstance(steps, list) or not (1 <= len(steps) <= MAX_STEPS_PER_PLAYBOOK):
            raise PlaybookSandboxError("PLAYBOOK_INVALID_STEPS_DENY", detail="steps")

        validated_steps: list[PlaybookStep] = []
        seen_ids: set[str] = set()
        for idx, raw in enumerate(steps):
            if not isinstance(raw, dict):
                raise PlaybookSandboxError("PLAYBOOK_INVALID_STEPS_DENY", detail=f"step[{idx}]")
            sid = _require_ident(raw.get("step_id", ""), f"steps[{idx}].step_id")
            if sid in seen_ids:
                raise PlaybookSandboxError("PLAYBOOK_DUPLICATE_STEP_DENY", detail=sid)
            seen_ids.add(sid)
            stitle = raw.get("title", "")
            if type(stitle) is not str or not stitle.strip():
                raise PlaybookSandboxError("PLAYBOOK_INVALID_INPUT_DENY", detail=f"steps[{idx}].title")
            kind = str(raw.get("kind", "")).strip().lower()
            if kind not in ALLOWED_STEP_KINDS:
                raise PlaybookSandboxError("PLAYBOOK_INVALID_STEP_KIND_DENY", detail=kind)
            sdept = _require_ident(raw.get("department_slug", dept), f"steps[{idx}].department_slug").lower()
            cfg = raw.get("config") if isinstance(raw.get("config"), dict) else {}
            if kind == "python_calc":
                validate_sandbox_code(cfg.get("code", ""))
            validated_steps.append(
                PlaybookStep(
                    step_id=sid,
                    title=stitle.strip(),
                    kind=kind,
                    department_slug=sdept,
                    config=dict(cfg),
                )
            )

        now = int(now_epoch if now_epoch is not None else time.time())
        pb = CompanyPlaybook(
            playbook_id=pid,
            tenant_id=tid,
            title=title.strip(),
            department_slug=dept,
            description=description.strip(),
            steps=validated_steps,
            created_at_epoch=now,
            auto_execute=False,
            h01_approval_required=True,
            outbound_send_allowed=False,
        )
        with self._lock:
            self._playbooks[(tid, pid)] = pb
            self._persist_unlocked()
            return asdict(pb)

    def list_playbooks(self, *, tenant_id: str) -> list[dict[str, Any]]:
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            rows = [asdict(p) for (ptid, _pid), p in self._playbooks.items() if ptid == tid]
            rows.sort(key=lambda r: r["playbook_id"])
            return rows

    def run_playbook_dry_run(
        self,
        *,
        tenant_id: str,
        playbook_id: str,
        inputs: dict[str, Any] | None = None,
        sandbox_authorized: bool = False,
    ) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        pid = _require_ident(playbook_id, "playbook_id")
        with self._lock:
            pb = self._playbooks.get((tid, pid))
            if pb is None:
                raise PlaybookSandboxError("PLAYBOOK_NOT_FOUND", decision="NOT_FOUND", detail=pid)

        step_results: list[dict[str, Any]] = []
        working_inputs = dict(inputs or {})
        for step in pb.steps:
            if step.kind == "python_calc":
                res = self._sandbox.execute(
                    step.config.get("code", ""),
                    inputs=working_inputs,
                    sandbox_authorized=sandbox_authorized,
                )
                step_results.append(
                    {
                        "step_id": step.step_id,
                        "kind": step.kind,
                        "status": res.status,
                        "ok": res.ok,
                        "result": res.result,
                        "stdout": res.stdout,
                        "duration_ms": res.duration_ms,
                        "error": res.error,
                    }
                )
                if res.ok and res.result is not None:
                    working_inputs[f"step_{step.step_id}"] = res.result
            elif step.kind == "rag_lookup":
                step_results.append(
                    {
                        "step_id": step.step_id,
                        "kind": step.kind,
                        "status": "DRAFT_PLANNED",
                        "ok": True,
                        "department_slug": step.department_slug,
                        "query": str(step.config.get("query", "")),
                        "retrieval_authorization_required": True,
                    }
                )
            elif step.kind == "draft_memo":
                step_results.append(
                    {
                        "step_id": step.step_id,
                        "kind": step.kind,
                        "status": "DRAFT_PREPARED",
                        "ok": True,
                        "outbound_send_allowed": False,
                        "template": str(step.config.get("template", "")),
                    }
                )
            else:  # h01_approval_gate
                step_results.append(
                    {
                        "step_id": step.step_id,
                        "kind": step.kind,
                        "status": "WAITING_H01_APPROVAL",
                        "ok": True,
                        "h01_approval_required": True,
                    }
                )

        all_ok = all(sr["ok"] for sr in step_results)
        return {
            "playbook_id": pb.playbook_id,
            "tenant_id": pb.tenant_id,
            "title": pb.title,
            "status": "COMPLETED_DRY_RUN" if all_ok else "PARTIAL_ERROR",
            "step_results": step_results,
            "auto_execute": False,
            "h01_approval_required": True,
            "outbound_send_allowed": False,
        }

    def summary(self, *, tenant_id: str) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            count = sum(1 for (ptid, _pid) in self._playbooks if ptid == tid)
            return {
                "total_playbooks": count,
                "sandbox_authorization_required": True,
                "network_access": False,
                "filesystem_access": False,
                "auto_execute": False,
                "h01_approval_required": True,
            }

    def _persist_unlocked(self) -> None:
        if self._storage_path is None:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "playbooks": [asdict(p) for p in self._playbooks.values()],
        }
        tmp_path = self._storage_path.with_suffix(self._storage_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._storage_path)

    def _load_from_disk(self) -> None:
        raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
        for item in raw.get("playbooks", []):
            steps = [PlaybookStep(**s) for s in item.get("steps", [])]
            pb = CompanyPlaybook(
                playbook_id=item["playbook_id"],
                tenant_id=item["tenant_id"],
                title=item["title"],
                department_slug=item["department_slug"],
                description=item.get("description", ""),
                steps=steps,
                created_at_epoch=int(item.get("created_at_epoch", 0)),
                auto_execute=False,
                h01_approval_required=True,
                outbound_send_allowed=False,
            )
            self._playbooks[(pb.tenant_id, pb.playbook_id)] = pb
