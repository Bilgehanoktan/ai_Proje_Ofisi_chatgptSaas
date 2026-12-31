"""CMUX / WSL2 Ubuntu-AITM Hybrid Company Execution Adapter for AI Company OS.

Connects AiOs multi-agent company workflows (CEO Directives, Multi-Floor Office,
and Local Pilot Guide) to the local Ubuntu-AITM CMUX native agents (Codex & Antigravity)
and free local Ollama with quota-aware hybrid routing.

Safety & isolation invariants:
  - Uses isolated CMUX session `aios-company` (never touches AI-TM's `ai-tm-pilot` or Ubuntu-E).
  - Runs Codex strictly in `--sandbox read-only` mode (never modifies host/project files).
  - Reads AI-TM quota ledger (`usage-v011.sqlite3`) in strict read-only URI mode (`mode=ro`).
  - Protects 20% provider quota reserve; falls back cleanly to local Ollama when configured.
  - Honest provenance: CMUX stages set `is_mock=False, is_real_local_model=False`;
    Ollama stages set `is_mock=False, is_real_local_model=True`; mock is never substituted.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shlex
import sqlite3
import subprocess
import time
from typing import Any, Callable

from .local_adapters import (
    AdapterInvocationRequest,
    AdapterInvocationResult,
    DynamicLocalTieredAdapter,
    LocalModelGatewayRouter,
    MockModelAdapter,
    ModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from .provider_contract import ProviderKind

CMUX_DISTRO = os.environ.get("AICOS_CMUX_DISTRO", "Ubuntu-AITM")
CMUX_USER = os.environ.get("AICOS_CMUX_USER", "bilgehan")
CMUX_SESSION = os.environ.get("AICOS_CMUX_SESSION", "aios-company")
CMUX_BIN = "/home/bilgehan/.cmux/bin/cmux"
AGY_BIN = "/home/bilgehan/.local/bin/agy"
CODEX_ENV = (
    "/usr/bin/env -u OPENAI_API_KEY -u CODEX_API_KEY "
    "PATH=/home/bilgehan/.nvm/versions/node/v26.13.1/bin:/usr/local/bin:/usr/bin:/bin "
    "/home/bilgehan/.nvm/versions/node/v26.13.1/bin/codex"
)
DEFAULT_WORKDIRS = {
    "codex": "/home/bilgehan/codex-pilot",
    "agy": "/home/bilgehan/agy-pilot",
}
DEFAULT_AITM_QUOTA_DB = pathlib.Path(r"E:\Projeler\AI-TM\AI-TM-v0.1.1\usage-v011.sqlite3")

RESERVE_PCT = 20.0
CRITICAL_PCT = 40.0

ALLOWED_EXECUTION_MODES = frozenset({
    "ollama",
    "auto_local",
    "mock",
    "cmux",
    "cmux_auto",
    "cmux_codex",
    "cmux_agy",
})
REAL_EXECUTION_MODES = frozenset({
    "ollama",
    "auto_local",
    "cmux",
    "cmux_auto",
    "cmux_codex",
    "cmux_agy",
})
CMUX_MODES = frozenset({"cmux", "cmux_auto", "cmux_codex", "cmux_agy"})

_EARLY_STAGE_TOKENS = ("t1_", "research", "intake", "outline", "triage", "draft", "discover")
_REVIEW_STAGE_TOKENS = ("t3_", "report", "review", "qa", "audit", "critic", "summary", "executive")


def normalize_execution_mode(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    val = raw.strip().lower()
    if val == "cmux":
        return "cmux_auto"
    if val in ("ollama", "auto_local", "mock", "cmux_auto", "cmux_codex", "cmux_agy"):
        return val
    return None


def is_cmux_mode(mode: str | None) -> bool:
    return bool(mode and mode in CMUX_MODES)


def default_model_for_mode(mode: str, requested_model: Any = None) -> str:
    norm = normalize_execution_mode(mode) or "ollama"
    req = str(requested_model).strip() if isinstance(requested_model, str) and requested_model.strip() else ""
    if norm == "auto_local":
        return "qwen2.5-coder:auto-3b-7b"
    if norm == "ollama":
        if req and not req.startswith(("cmux:", "mock")):
            return req
        return "qwen2.5-coder:3b"
    if norm == "mock":
        return "mock-v1"
    if norm == "cmux_codex":
        return "cmux:codex"
    if norm == "cmux_agy":
        return "cmux:agy"
    # cmux_auto: allow optional local Ollama model hint (e.g. qwen2.5-coder:7b)
    if req and req.startswith("qwen"):
        return f"cmux:auto+{req}"
    return "cmux:auto"


def _sha256_json(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _wsl_exec(args: list[str], *, timeout: float = 90.0) -> subprocess.CompletedProcess[str]:
    cmd = ["wsl.exe", "-d", CMUX_DISTRO, "-u", CMUX_USER, "--exec", *args]
    return subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def read_aitm_quotas(db_path: pathlib.Path | None = None) -> dict[str, float | None]:
    """Read remaining provider quotas (%) from AI-TM's usage-v011.sqlite3 in strict read-only mode."""
    result: dict[str, float | None] = {"codex": None, "agy": None}
    env_override = os.environ.get("AICOS_AITM_QUOTA_DB", "").strip()
    path = db_path if db_path is not None else (pathlib.Path(env_override) if env_override else DEFAULT_AITM_QUOTA_DB)
    if not path.is_file():
        return result
    con = None
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=2.0)
        rows = con.execute("SELECT profile, short, weekly FROM quota").fetchall()
        agy_vals: list[float] = []
        for prof, short_v, weekly_v in rows:
            nums = [float(v) for v in (short_v, weekly_v) if isinstance(v, (int, float)) and 0.0 <= float(v) <= 100.0]
            if not nums:
                continue
            rem = min(nums)
            if prof == "codex-01":
                result["codex"] = rem
            elif prof in ("agy-claude", "agy-gemini"):
                agy_vals.append(rem)
        if agy_vals:
            result["agy"] = max(agy_vals)
    except (sqlite3.Error, OSError, ValueError):
        return result
    finally:
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass
    return result


def select_cmux_provider_order(
    quotas: dict[str, float | None],
    *,
    stage_kind: str = "analysis",
) -> list[str]:
    """Choose ordered CMUX native providers respecting 20% reserve and cross-review diversity."""
    c_val = quotas.get("codex")
    a_val = quotas.get("agy")

    eligible: list[tuple[float, str]] = []
    for name, val in (("agy", a_val), ("codex", c_val)):
        if val is None:
            # Unknown quota -> still allowed in fallback order, ranked after known healthy providers
            eligible.append((50.0, name))
        elif val > RESERVE_PCT:
            eligible.append((float(val), name))

    if not eligible:
        return []

    eligible.sort(key=lambda item: (-item[0], item[1]))
    primary = eligible[0][1]
    secondary = eligible[1][1] if len(eligible) > 1 else None

    if stage_kind == "review" and secondary is not None:
        sec_val = quotas.get(secondary)
        # In critical band (20-40%), prefer letting Ollama handle review if hybrid allows,
        # otherwise use secondary for independent cross-review.
        if sec_val is None or sec_val > CRITICAL_PCT:
            return [secondary, primary]
        return [primary, secondary]

    return [primary, secondary] if secondary is not None else [primary]


def _classify_stage(request: AdapterInvocationRequest) -> str:
    haystack = f"{request.task_id} {request.system_prompt[:120]}".lower()
    if any(tok in haystack for tok in _EARLY_STAGE_TOKENS):
        return "early"
    if any(tok in haystack for tok in _REVIEW_STAGE_TOKENS):
        return "review"
    return "analysis"


def _compose_agent_prompt(request: AdapterInvocationRequest) -> str:
    parts: list[str] = []
    if request.system_prompt and request.system_prompt.strip():
        parts.append(f"[Rol ve Talimat]\n{request.system_prompt.strip()}")
    parts.append(f"[Görev]\n{request.prompt.strip()}")
    parts.append(
        f"[Çıktı Sınırı]\nNet, doğrudan ve en fazla yaklaşık {request.max_output_tokens} token uzunluğunda yanıt ver. "
        "Dosya değiştirme, kabuk komutu çalıştırma veya uydurma bilgi ekleme."
    )
    return "\n\n".join(parts)


def _extract_json_object(raw_out: str) -> dict[str, Any]:
    text = (raw_out or "").strip()
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    for line in reversed(text.splitlines()):
        cand = line.strip()
        if cand.startswith("{") and cand.endswith("}"):
            try:
                obj = json.loads(cand)
                if isinstance(obj, dict):
                    return obj
            except ValueError:
                continue
    return {}


class CmuxAgentAdapter:
    """ModelAdapter implementation bridging AiOs workflows to WSL2 Ubuntu-AITM CMUX agents & Ollama."""

    provider = ProviderKind.CMUX
    # Subscription-backed local CLI / free local Ollama; external API billing remains 0 (spend_allowed=False).
    micro_usd_per_token = 0

    def __init__(
        self,
        *,
        strategy: str = "auto",
        ollama_adapter: ModelAdapter | None = None,
        ollama_model: str = "qwen2.5-coder:3b",
        runner: Callable[..., subprocess.CompletedProcess[str]] = _wsl_exec,
        quota_reader: Callable[[], dict[str, float | None]] = read_aitm_quotas,
        ensure_session: bool = False,
    ) -> None:
        if strategy not in ("auto", "codex", "agy"):
            raise ModelAdapterError("CMUX_STRATEGY_INVALID", decision="DENY")
        self.strategy = strategy
        self.ollama_adapter = ollama_adapter
        self.ollama_model = ollama_model
        self._runner = runner
        self._quota_reader = quota_reader
        self._ensure_session = ensure_session
        self._session_checked = False

    def _maybe_ensure_aios_session(self) -> None:
        if not self._ensure_session or self._session_checked:
            return
        self._session_checked = True
        try:
            sh = f"{CMUX_BIN} --session {shlex.quote(CMUX_SESSION)} server ensure >/dev/null 2>&1 || true"
            self._runner(["/bin/sh", "-c", sh], timeout=12.0)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _invoke_ollama_stage(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        if self.ollama_adapter is None:
            raise ModelAdapterError("CMUX_OLLAMA_UNAVAILABLE_HOLD")
        req = AdapterInvocationRequest(
            tenant_id=request.tenant_id,
            project_id=request.project_id,
            workitem_id=request.workitem_id,
            task_id=request.task_id,
            prompt=request.prompt,
            system_prompt=request.system_prompt,
            model_name=self.ollama_model,
            max_output_tokens=request.max_output_tokens,
            max_budget_micro_usd=request.max_budget_micro_usd,
            timeout_seconds=request.timeout_seconds,
        )
        res = self.ollama_adapter.invoke(req)
        return AdapterInvocationResult(
            provider=res.provider,
            model_name=f"ollama:{res.model_name}",
            output_text=res.output_text,
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            estimated_cost_micro_usd=0,
            latency_ms=res.latency_ms,
            is_mock=False,
            is_real_local_model=True,
            provenance_digest=res.provenance_digest,
            reason="CMUX_HYBRID_OLLAMA_STAGE",
            fallback_used=False,
            spend_allowed=False,
            external_egress=False,
        )

    def _invoke_codex(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        self._maybe_ensure_aios_session()
        prompt_text = _compose_agent_prompt(request)
        target_dir = DEFAULT_WORKDIRS["codex"]
        sh = (
            f"cd {shlex.quote(target_dir)} && "
            f"{CODEX_ENV} exec --skip-git-repo-check -s read-only {shlex.quote(prompt_text)}"
        )
        t0 = time.monotonic()
        timeout = min(max(float(request.timeout_seconds), 45.0), 120.0)
        try:
            pr = self._runner(["/bin/sh", "-c", sh], timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ModelAdapterError("CMUX_CODEX_TIMEOUT_HOLD", detail=f"timeout={timeout}s") from exc
        except OSError as exc:
            raise ModelAdapterError("CMUX_CODEX_UNAVAILABLE_HOLD", detail=str(exc)[:160]) from exc

        output = (pr.stdout or "").strip()
        if pr.returncode != 0 or not output:
            detail = (pr.stderr or pr.stdout or "")[-200:].strip()
            raise ModelAdapterError(f"CMUX_CODEX_FAILED_HOLD:RC_{pr.returncode}", detail=detail)

        latency = int((time.monotonic() - t0) * 1000)
        in_tok = max(1, len(prompt_text.split()))
        out_tok = max(1, len(output.split()))
        digest = _sha256_json({
            "provider": ProviderKind.CMUX.value,
            "agent": "codex",
            "session": CMUX_SESSION,
            "tenant_id": request.tenant_id,
            "workitem_id": request.workitem_id,
            "task_id": request.task_id,
            "output_sha": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        })
        return AdapterInvocationResult(
            provider=ProviderKind.CMUX,
            model_name="cmux:codex",
            output_text=output,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_micro_usd=0,
            latency_ms=latency,
            is_mock=False,
            is_real_local_model=False,
            provenance_digest=digest,
            reason="CMUX_CODEX_VERIFIED_RESPONSE",
            fallback_used=False,
            spend_allowed=False,
            external_egress=False,
        )

    def _invoke_agy(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        self._maybe_ensure_aios_session()
        prompt_text = _compose_agent_prompt(request)
        target_dir = DEFAULT_WORKDIRS["agy"]
        sh = (
            f"cd {shlex.quote(target_dir)} && "
            f"{AGY_BIN} -p {shlex.quote(prompt_text)} --output-format json"
        )
        t0 = time.monotonic()
        timeout = min(max(float(request.timeout_seconds), 45.0), 120.0)
        try:
            pr = self._runner(["/bin/sh", "-c", sh], timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ModelAdapterError("CMUX_AGY_TIMEOUT_HOLD", detail=f"timeout={timeout}s") from exc
        except OSError as exc:
            raise ModelAdapterError("CMUX_AGY_UNAVAILABLE_HOLD", detail=str(exc)[:160]) from exc

        parsed = _extract_json_object(pr.stdout or "")
        output = str(parsed.get("response") or "").strip()
        if pr.returncode != 0 or parsed.get("status") != "SUCCESS" or not output:
            detail = (pr.stderr or pr.stdout or "")[-200:].strip()
            raise ModelAdapterError(f"CMUX_AGY_FAILED_HOLD:RC_{pr.returncode}", detail=detail)

        usage = parsed.get("usage") if isinstance(parsed.get("usage"), dict) else {}
        in_tok = int(usage.get("input_tokens") or usage.get("prompt_tokens") or max(1, len(prompt_text.split())))
        out_tok = int(usage.get("output_tokens") or usage.get("completion_tokens") or max(1, len(output.split())))
        latency = int((time.monotonic() - t0) * 1000)
        digest = _sha256_json({
            "provider": ProviderKind.CMUX.value,
            "agent": "agy",
            "session": CMUX_SESSION,
            "conversation_id": parsed.get("conversation_id"),
            "tenant_id": request.tenant_id,
            "workitem_id": request.workitem_id,
            "task_id": request.task_id,
            "output_sha": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        })
        return AdapterInvocationResult(
            provider=ProviderKind.CMUX,
            model_name="cmux:agy",
            output_text=output,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_micro_usd=0,
            latency_ms=latency,
            is_mock=False,
            is_real_local_model=False,
            provenance_digest=digest,
            reason="CMUX_AGY_VERIFIED_RESPONSE",
            fallback_used=False,
            spend_allowed=False,
            external_egress=False,
        )

    def _invoke_named(self, name: str, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        if name == "codex":
            return self._invoke_codex(request)
        if name == "agy":
            return self._invoke_agy(request)
        if name == "ollama":
            return self._invoke_ollama_stage(request)
        raise ModelAdapterError(f"CMUX_UNKNOWN_PROVIDER:{name}", decision="DENY")

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        if self.strategy == "codex":
            return self._invoke_codex(request)
        if self.strategy == "agy":
            return self._invoke_agy(request)

        # strategy == "auto": quota-aware hybrid (Ollama + Codex + Antigravity)
        stage_kind = _classify_stage(request)
        quotas = self._quota_reader()
        native_order = select_cmux_provider_order(quotas, stage_kind=stage_kind)

        plan: list[str] = []
        if stage_kind == "early":
            if self.ollama_adapter is not None:
                plan.append("ollama")
            plan.extend(native_order)
        elif stage_kind == "review":
            # In critical quota band (all remaining <= 40%), prefer free local Ollama for review
            vals = [v for v in quotas.values() if isinstance(v, (int, float))]
            if vals and max(vals) <= CRITICAL_PCT and self.ollama_adapter is not None:
                plan.append("ollama")
                plan.extend(native_order)
            else:
                plan.extend(native_order)
                if self.ollama_adapter is not None:
                    plan.append("ollama")
        else:
            plan.extend(native_order)
            if self.ollama_adapter is not None:
                plan.append("ollama")

        if not plan:
            raise ModelAdapterError("CMUX_NO_AVAILABLE_PROVIDER_HOLD")

        last_exc: ModelAdapterError | None = None
        for idx, candidate in enumerate(plan):
            try:
                res = self._invoke_named(candidate, request)
                if idx == 0:
                    return res
                return AdapterInvocationResult(
                    provider=res.provider,
                    model_name=res.model_name,
                    output_text=res.output_text,
                    input_tokens=res.input_tokens,
                    output_tokens=res.output_tokens,
                    estimated_cost_micro_usd=res.estimated_cost_micro_usd,
                    latency_ms=res.latency_ms,
                    is_mock=res.is_mock,
                    is_real_local_model=res.is_real_local_model,
                    provenance_digest=res.provenance_digest,
                    reason=f"CMUX_HYBRID_FALLBACK:{res.reason}",
                    fallback_used=True,
                    spend_allowed=False,
                    external_egress=False,
                )
            except ModelAdapterError as exc:
                last_exc = exc
                continue

        raise last_exc or ModelAdapterError("CMUX_HYBRID_ALL_PROVIDERS_FAILED_HOLD")


def resolve_execution_gateway(
    mode: str,
    *,
    model_name: Any = None,
    ollama_factory: Callable[[], OllamaLocalAdapter] | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = _wsl_exec,
    quota_reader: Callable[[], dict[str, float | None]] = read_aitm_quotas,
) -> tuple[LocalModelGatewayRouter, str, str]:
    """Build a LocalModelGatewayRouter for any supported execution mode (ollama, mock, cmux_*)."""
    norm = normalize_execution_mode(mode)
    if norm is None:
        raise ModelAdapterError("INVALID_EXECUTION_MODE", decision="DENY")

    resolved_model = default_model_for_mode(norm, model_name)
    if norm == "mock":
        return LocalModelGatewayRouter(primary=MockModelAdapter()), norm, resolved_model

    def _make_ollama() -> OllamaLocalAdapter:
        if ollama_factory is not None:
            return ollama_factory()
        return OllamaLocalAdapter(base_url=os.environ.get("AICOS_OLLAMA_URL", "http://127.0.0.1:11434").strip())

    if norm == "ollama":
        return LocalModelGatewayRouter(primary=_make_ollama()), norm, resolved_model

    if norm == "auto_local":
        tiered = DynamicLocalTieredAdapter(delegate=_make_ollama())
        return LocalModelGatewayRouter(primary=tiered), norm, resolved_model

    strategy = "auto" if norm == "cmux_auto" else ("codex" if norm == "cmux_codex" else "agy")
    ollama_hint = "qwen2.5-coder:7b" if isinstance(model_name, str) and "7b" in model_name else "qwen2.5-coder:3b"
    ollama_adp: ModelAdapter | None = None
    if strategy == "auto":
        try:
            ollama_adp = _make_ollama()
        except ModelAdapterError:
            ollama_adp = None

    cmux_adapter = CmuxAgentAdapter(
        strategy=strategy,
        ollama_adapter=ollama_adp,
        ollama_model=ollama_hint,
        runner=runner,
        quota_reader=quota_reader,
        ensure_session=True,
    )
    return LocalModelGatewayRouter(primary=cmux_adapter), norm, resolved_model


def cmux_runtime_status(
    *,
    quota_reader: Callable[[], dict[str, float | None]] = read_aitm_quotas,
) -> dict[str, Any]:
    """Read-only status summary of Ubuntu-AITM CMUX bridge and AI-TM provider quotas."""
    wsl_running = False
    try:
        pr = subprocess.run(
            ["wsl.exe", "--list", "--running", "--quiet"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
        )
        raw = pr.stdout or b""
        text = raw.decode("utf-16-le", errors="ignore") if b"\x00" in raw else raw.decode("utf-8", errors="ignore")
        wsl_running = any(line.strip().casefold() == CMUX_DISTRO.casefold() for line in text.splitlines())
    except (OSError, subprocess.TimeoutExpired):
        wsl_running = False

    quotas = quota_reader()
    order = select_cmux_provider_order(quotas, stage_kind="analysis")
    return {
        "distro": CMUX_DISTRO,
        "session": CMUX_SESSION,
        "wsl_running": wsl_running,
        "quotas_pct": quotas,
        "recommended_primary": order[0] if order else "ollama",
        "supported_modes": ["ollama", "cmux_auto", "cmux_codex", "cmux_agy", "mock"],
        "sandbox_mode": "read-only",
        "spend_allowed": False,
    }
