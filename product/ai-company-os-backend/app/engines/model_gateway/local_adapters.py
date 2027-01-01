"""Faz 7A-7D: Unified Model Adapter Architecture, Local Ollama Adapter, Fallback & Budget Guard.

Fail-closed security invariants:
  - Paid external cloud providers (OpenAI, Gemini/Google) remain HOLD (`EXTERNAL_PROVIDER_EGRESS_HOLD`)
    with `spend_allowed=False` and `external_egress=False`.
  - Ollama adapter strictly enforces loopback-only endpoints (`127.0.0.1`, `localhost`, `::1`);
    any remote host is rejected with `OLLAMA_LOCAL_ONLY_HOLD`.
  - Mock/synthetic responses always set `is_mock=True, is_real_local_model=False` and are never
    reported as real model execution.
  - Budget ceiling (`max_budget_micro_usd`) is enforced before and after invocation.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import time
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .provider_contract import ProviderKind

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class ModelAdapterError(ValueError):
    """Deterministic fail-closed denial or HOLD in Faz 7 model adapters."""

    def __init__(self, code: str, decision: str = "HOLD", detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision
        self.detail = detail


def _sha256_json(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _validate_loopback_url(base_url: str) -> str:
    if type(base_url) is not str or not base_url.strip():
        raise ModelAdapterError("OLLAMA_URL_INVALID_HOLD")
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ModelAdapterError("OLLAMA_SCHEME_INVALID_HOLD")
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        raise ModelAdapterError("OLLAMA_LOCAL_ONLY_HOLD")
    return base_url.strip().rstrip("/")


@dataclass(frozen=True)
class AdapterInvocationRequest:
    tenant_id: str
    project_id: str
    workitem_id: str
    task_id: str
    prompt: str
    model_name: str
    system_prompt: str = ""
    max_output_tokens: int = 256
    max_budget_micro_usd: int = 5000
    timeout_seconds: float = 30.0

    def validate(self) -> None:
        for name, val in (
            ("tenant_id", self.tenant_id),
            ("project_id", self.project_id),
            ("workitem_id", self.workitem_id),
            ("task_id", self.task_id),
            ("prompt", self.prompt),
            ("model_name", self.model_name),
        ):
            if type(val) is not str or not val.strip():
                raise ModelAdapterError(f"ADAPTER_REQUEST_INVALID:{name}", decision="DENY")
        if type(self.max_output_tokens) is not int or not 1 <= self.max_output_tokens <= 8192:
            raise ModelAdapterError("ADAPTER_MAX_TOKENS_INVALID", decision="DENY")
        if type(self.max_budget_micro_usd) is not int or self.max_budget_micro_usd < 0:
            raise ModelAdapterError("ADAPTER_BUDGET_INVALID", decision="DENY")
        if not isinstance(self.timeout_seconds, (int, float)) or self.timeout_seconds <= 0 or self.timeout_seconds > 120:
            raise ModelAdapterError("ADAPTER_TIMEOUT_INVALID", decision="DENY")


@dataclass(frozen=True)
class AdapterInvocationResult:
    provider: ProviderKind
    model_name: str
    output_text: str
    input_tokens: int
    output_tokens: int
    estimated_cost_micro_usd: int
    latency_ms: int
    is_mock: bool
    is_real_local_model: bool
    provenance_digest: str
    reason: str
    fallback_used: bool = False
    spend_allowed: bool = False
    external_egress: bool = False


class ModelAdapter(Protocol):
    provider: ProviderKind
    micro_usd_per_token: int

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult: ...


class MockModelAdapter:
    """Faz 7A: Deterministic local mock adapter. Explicitly flagged is_mock=True."""

    provider = ProviderKind.SAMPLE

    def __init__(self, *, micro_usd_per_token: int = 1, fail_with_code: str | None = None) -> None:
        self.micro_usd_per_token = micro_usd_per_token
        self._fail_with_code = fail_with_code

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        if self._fail_with_code:
            raise ModelAdapterError(self._fail_with_code, decision="HOLD")
        t0 = time.monotonic()
        in_tok = max(1, len(request.prompt.split()))
        output = f"[MOCK:{request.model_name}] task={request.task_id} wi={request.workitem_id}"
        out_tok = max(1, len(output.split()))
        est_cost = (in_tok + out_tok) * self.micro_usd_per_token
        latency = int((time.monotonic() - t0) * 1000)
        digest = _sha256_json({
            "provider": self.provider.value,
            "model": request.model_name,
            "task_id": request.task_id,
            "output": output,
            "is_mock": True,
        })
        return AdapterInvocationResult(
            provider=self.provider,
            model_name=request.model_name,
            output_text=output,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_micro_usd=est_cost,
            latency_ms=latency,
            is_mock=True,
            is_real_local_model=False,
            provenance_digest=digest,
            reason="MOCK_ADAPTER_SYNTHETIC_ONLY",
            spend_allowed=False,
            external_egress=False,
        )


class CloudAdapterHoldStub:
    """Faz 7A: OpenAI / Gemini adapter contract stub; fail-closed until paid egress authority is granted."""

    micro_usd_per_token = 10

    def __init__(self, provider: ProviderKind) -> None:
        if provider not in (ProviderKind.OPENAI, ProviderKind.GOOGLE):
            raise ModelAdapterError("CLOUD_STUB_PROVIDER_INVALID", decision="DENY")
        self.provider = provider

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        raise ModelAdapterError(f"EXTERNAL_PROVIDER_EGRESS_HOLD:{self.provider.value}", decision="HOLD")


class OllamaLocalAdapter:
    """Faz 7B: Real local Ollama adapter strictly bound to loopback (127.0.0.1 / localhost)."""

    provider = ProviderKind.OLLAMA

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        micro_usd_per_token: int = 1,
        compact_context: bool = False,
        release_after_call: bool = False,
        cpu_only: bool = False,
    ) -> None:
        self.compact_context = compact_context
        self.release_after_call = release_after_call
        self.cpu_only = cpu_only
        self.base_url = _validate_loopback_url(base_url)
        self.micro_usd_per_token = micro_usd_per_token

    def list_local_models(self, *, timeout_seconds: float = 5.0) -> list[str]:
        req = Request(f"{self.base_url}/api/tags", method="GET", headers={"Accept": "application/json"})
        try:
            with urlopen(req, timeout=timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (URLError, HTTPError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ModelAdapterError("OLLAMA_LOCAL_UNAVAILABLE_HOLD") from exc
        return [m["name"] for m in data.get("models", []) if isinstance(m, dict) and isinstance(m.get("name"), str)]

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        payload: dict[str, Any] = {
            "model": request.model_name,
            "prompt": request.prompt,
            "stream": False,
            "options": {
                "num_predict": request.max_output_tokens,
                "temperature": 0,
            },
        }
        if self.compact_context:
            payload["options"]["num_ctx"] = 2048
            payload["keep_alive"] = "20s"
        if self.cpu_only:
            payload["options"].update(num_gpu=0, use_mmap=True, num_batch=64)
        if self.release_after_call:
            payload["keep_alive"] = 0
        if request.system_prompt:
            payload["system"] = request.system_prompt
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(
            f"{self.base_url}/api/generate",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        t0 = time.monotonic()
        try:
            with urlopen(req, timeout=request.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
        except HTTPError as exc:
            raise ModelAdapterError(
                f"OLLAMA_INVOKE_FAILED_HOLD:HTTP_{exc.code}",
                detail=f"http_status={exc.code} model={request.model_name}",
            ) from exc
        except TimeoutError as exc:
            raise ModelAdapterError(
                "OLLAMA_INVOKE_FAILED_HOLD:TIMEOUT",
                detail=f"timeout={request.timeout_seconds}s model={request.model_name}",
            ) from exc
        except (URLError, OSError) as exc:
            reason_obj = getattr(exc, "reason", exc)
            if isinstance(reason_obj, TimeoutError) or "timed out" in str(reason_obj).lower():
                raise ModelAdapterError(
                    "OLLAMA_INVOKE_FAILED_HOLD:TIMEOUT",
                    detail=f"timeout={request.timeout_seconds}s model={request.model_name}",
                ) from exc
            raise ModelAdapterError(
                "OLLAMA_INVOKE_FAILED_HOLD:CONNECTION",
                detail=f"{type(reason_obj).__name__}: {str(reason_obj)[:160]}",
            ) from exc
        except json.JSONDecodeError as exc:
            raise ModelAdapterError("OLLAMA_RESPONSE_INVALID_HOLD") from exc

        output_text = str(data.get("response", "")).strip()
        if not output_text:
            raise ModelAdapterError("OLLAMA_EMPTY_OUTPUT_HOLD")
        in_tok = int(data.get("prompt_eval_count") or max(1, len(request.prompt.split())))
        out_tok = int(data.get("eval_count") or max(1, len(output_text.split())))
        est_cost = (in_tok + out_tok) * self.micro_usd_per_token
        latency = int((time.monotonic() - t0) * 1000)
        digest = _sha256_json({
            "provider": self.provider.value,
            "model": request.model_name,
            "tenant_id": request.tenant_id,
            "workitem_id": request.workitem_id,
            "task_id": request.task_id,
            "in_tok": in_tok,
            "out_tok": out_tok,
            "output_sha": hashlib.sha256(output_text.encode("utf-8")).hexdigest(),
        })
        return AdapterInvocationResult(
            provider=self.provider,
            model_name=request.model_name,
            output_text=output_text,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_micro_usd=est_cost,
            latency_ms=latency,
            is_mock=False,
            is_real_local_model=True,
            provenance_digest=digest,
            reason="LOCAL_OLLAMA_VERIFIED_RESPONSE",
            spend_allowed=False,
            external_egress=False,
        )


class LocalModelGatewayRouter:
    """Faz 7C/7D: Model selection, controlled fallback, and pre/post budget enforcement."""

    def __init__(
        self,
        *,
        primary: ModelAdapter,
        fallback: ModelAdapter | None = None,
        fallback_model_name: str | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.fallback_model_name = fallback_model_name

    def _estimate_upper_bound(self, adapter: ModelAdapter, request: AdapterInvocationRequest) -> int:
        approx_in = max(1, len(request.prompt.split()) * 2)
        return (approx_in + request.max_output_tokens) * adapter.micro_usd_per_token

    def invoke_with_budget_and_fallback(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        upper = self._estimate_upper_bound(self.primary, request)
        if upper > request.max_budget_micro_usd:
            raise ModelAdapterError("INSUFFICIENT_BUDGET_HOLD", decision="HOLD")

        try:
            res = self.primary.invoke(request)
        except ModelAdapterError as exc:
            if exc.code.startswith("EXTERNAL_PROVIDER_EGRESS_HOLD"):
                raise
            if self.fallback is None:
                raise
            fb_req = AdapterInvocationRequest(
                tenant_id=request.tenant_id,
                project_id=request.project_id,
                workitem_id=request.workitem_id,
                task_id=request.task_id,
                prompt=request.prompt,
                system_prompt=request.system_prompt,
                model_name=self.fallback_model_name or request.model_name,
                max_output_tokens=request.max_output_tokens,
                max_budget_micro_usd=request.max_budget_micro_usd,
                timeout_seconds=request.timeout_seconds,
            )
            fb_upper = self._estimate_upper_bound(self.fallback, fb_req)
            if fb_upper > fb_req.max_budget_micro_usd:
                raise ModelAdapterError("INSUFFICIENT_BUDGET_HOLD", decision="HOLD")
            fb_res = self.fallback.invoke(fb_req)
            if fb_res.estimated_cost_micro_usd > fb_req.max_budget_micro_usd:
                raise ModelAdapterError("BUDGET_EXCEEDED_POST_CALL_HOLD", decision="HOLD")
            return AdapterInvocationResult(
                provider=fb_res.provider,
                model_name=fb_res.model_name,
                output_text=fb_res.output_text,
                input_tokens=fb_res.input_tokens,
                output_tokens=fb_res.output_tokens,
                estimated_cost_micro_usd=fb_res.estimated_cost_micro_usd,
                latency_ms=fb_res.latency_ms,
                is_mock=fb_res.is_mock,
                is_real_local_model=fb_res.is_real_local_model,
                provenance_digest=fb_res.provenance_digest,
                reason=f"FALLBACK:{fb_res.reason}",
                fallback_used=True,
                spend_allowed=False,
                external_egress=False,
            )

        if res.estimated_cost_micro_usd > request.max_budget_micro_usd:
            raise ModelAdapterError("BUDGET_EXCEEDED_POST_CALL_HOLD", decision="HOLD")
        return res


class DynamicLocalTieredAdapter:
    """Stage 8: 16 GB RAM / RTX 4070 8 GB VRAM dynamic 3B/7B stage router over shared ModelGateway.

    Routes fast/summary/lead stages to `qwen2.5-coder:3b` and technical/strategic specialist stages
    to `qwen2.5-coder:7b` when installed locally, with automatic fallback to `3b` and zero cloud spend.
    """

    def __init__(
        self,
        *,
        delegate: ModelAdapter,
        fast_model: str = "qwen2.5-coder:3b",
        specialist_model: str = "qwen2.5-coder:7b",
        task_model_map: dict[str, str] | None = None,
        available_models: list[str] | None = None,
    ) -> None:
        self.delegate = delegate
        self.provider = delegate.provider
        self.micro_usd_per_token = delegate.micro_usd_per_token
        self.fast_model = fast_model
        self.specialist_model = specialist_model
        self.task_model_map: dict[str, str] = dict(task_model_map or {})
        self._available_models: set[str] | None = set(available_models) if available_models is not None else None

    def _resolve_available_models(self) -> set[str]:
        if self._available_models is not None:
            return self._available_models
        if isinstance(self.delegate, OllamaLocalAdapter):
            try:
                self._available_models = set(self.delegate.list_local_models(timeout_seconds=2.5))
                return self._available_models
            except ModelAdapterError:
                self._available_models = {self.fast_model}
                return self._available_models
        # Mock or synthetic test delegate simulates both local tiers cleanly
        self._available_models = {self.fast_model, self.specialist_model}
        return self._available_models

    def select_model_for_task(self, task_id: str) -> str:
        tid = (task_id or "").strip().lower()
        preferred = self.task_model_map.get(task_id)
        if not preferred:
            if any(k in tid for k in ("report", "summary", "synthesis", "triage", "routine", "lead_")):
                preferred = self.fast_model
            elif any(k in tid for k in ("spec_", "plan", "eng", "sec", "fin", "arch", "analysis")):
                preferred = self.specialist_model
            else:
                preferred = self.fast_model

        available = self._resolve_available_models()
        if preferred in available:
            return preferred
        # Match prefix tag if Ollama returns :latest or minor tag suffix
        base = preferred.split(":")[0]
        if any(m == preferred or m.startswith(preferred) for m in available):
            return preferred
        if any(m.startswith(self.fast_model) for m in available):
            return self.fast_model
        if any(m.startswith(base) for m in available):
            return next(sorted(m for m in available if m.startswith(base)))
        return self.fast_model

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        request.validate()
        chosen = self.select_model_for_task(request.task_id)
        effective_name = f"mock:{chosen}" if isinstance(self.delegate, MockModelAdapter) else chosen
        tiered_req = AdapterInvocationRequest(
            tenant_id=request.tenant_id,
            project_id=request.project_id,
            workitem_id=request.workitem_id,
            task_id=request.task_id,
            prompt=request.prompt,
            system_prompt=request.system_prompt,
            model_name=effective_name,
            max_output_tokens=request.max_output_tokens,
            max_budget_micro_usd=request.max_budget_micro_usd,
            timeout_seconds=request.timeout_seconds,
        )
        try:
            return self.delegate.invoke(tiered_req)
        except ModelAdapterError:
            if chosen == self.fast_model or isinstance(self.delegate, MockModelAdapter):
                raise
            # Graceful 7B -> 3B fallback under 16 GB RAM / 8 GB VRAM pressure
            fb_req = AdapterInvocationRequest(
                tenant_id=request.tenant_id,
                project_id=request.project_id,
                workitem_id=request.workitem_id,
                task_id=request.task_id,
                prompt=request.prompt,
                system_prompt=request.system_prompt,
                model_name=self.fast_model,
                max_output_tokens=request.max_output_tokens,
                max_budget_micro_usd=request.max_budget_micro_usd,
                timeout_seconds=request.timeout_seconds,
            )
            fb_res = self.delegate.invoke(fb_req)
            return AdapterInvocationResult(
                provider=fb_res.provider,
                model_name=fb_res.model_name,
                output_text=fb_res.output_text,
                input_tokens=fb_res.input_tokens,
                output_tokens=fb_res.output_tokens,
                estimated_cost_micro_usd=fb_res.estimated_cost_micro_usd,
                latency_ms=fb_res.latency_ms,
                is_mock=fb_res.is_mock,
                is_real_local_model=fb_res.is_real_local_model,
                provenance_digest=fb_res.provenance_digest,
                reason=f"TIER_FALLBACK_3B:{fb_res.reason}",
                fallback_used=True,
                spend_allowed=False,
                external_egress=False,
            )


APPROVED_CLOUD_PROVIDERS = frozenset({"openai", "anthropic", "google_gemini"})


class EgressPolicyEnforcer:
    """Strict HTTPS allowlist egress enforcer blocking metadata/private/unapproved hosts."""

    def __init__(self, allowed_hosts: frozenset[str]) -> None:
        self.allowed_hosts = frozenset(h.lower().strip() for h in allowed_hosts if h.strip())

    def validate_url(self, url: str) -> str:
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host:
            raise ModelAdapterError("EGRESS_POLICY_DENY:HTTPS_REQUIRED", decision="DENY")
        if host in ("localhost", "127.0.0.1", "0.0.0.0", "169.254.169.254") or host.startswith(("10.", "192.168.")):
            raise ModelAdapterError("EGRESS_POLICY_DENY:PRIVATE_OR_METADATA_HOST", decision="DENY")
        if host not in self.allowed_hosts:
            raise ModelAdapterError(f"EGRESS_POLICY_DENY:HOST_NOT_ALLOWLISTED:{host}", decision="DENY")
        return host


class OAuthConnectionRegistry:
    """PKCE/state-verified OAuth connection manager storing only token digests."""

    def __init__(self) -> None:
        self._pending_states: dict[str, dict[str, Any]] = {}
        self._connections: dict[tuple[str, str], dict[str, Any]] = {}

    def start_authorization(self, *, tenant_id: str, provider: str, state: str, scopes: tuple[str, ...]) -> dict[str, Any]:
        if not tenant_id or not provider or not state or not scopes:
            raise ModelAdapterError("OAUTH_START_INVALID", decision="DENY")
        self._pending_states[state] = {"tenant_id": tenant_id, "provider": provider, "scopes": tuple(scopes)}
        return {"tenant_id": tenant_id, "provider": provider, "state": state, "scopes": list(scopes)}

    def complete_callback(self, *, state: str, token_material: str) -> dict[str, Any]:
        pending = self._pending_states.pop(state, None)
        if pending is None or not token_material:
            raise ModelAdapterError("OAUTH_STATE_INVALID", decision="DENY")
        token_digest = "sha256:" + hashlib.sha256(token_material.encode("utf-8")).hexdigest()
        rec = {
            "tenant_id": pending["tenant_id"],
            "provider": pending["provider"],
            "scopes": list(pending["scopes"]),
            "token_digest": token_digest,
            "active": True,
        }
        self._connections[(pending["tenant_id"], pending["provider"])] = rec
        return dict(rec)

    def revoke_connection(self, *, tenant_id: str, provider: str) -> bool:
        rec = self._connections.get((tenant_id, provider))
        if not rec:
            return False
        rec["active"] = False
        return True

    def is_connected(self, *, tenant_id: str, provider: str) -> bool:
        rec = self._connections.get((tenant_id, provider))
        return bool(rec and rec.get("active"))


class ExternalIntegrationGateway:
    """Phase 30 governed external AI provider & service gateway with egress, quota, and audit."""

    def __init__(self, *, egress: EgressPolicyEnforcer, oauth: OAuthConnectionRegistry) -> None:
        self.egress = egress
        self.oauth = oauth
        self.enabled_cloud_providers: set[str] = set()
        self.provider_quotas: dict[str, int] = {}
        self.provider_spent: dict[str, int] = {}
        self.audit_log: list[dict[str, Any]] = []

    def enable_cloud_provider(
        self,
        *,
        provider_name: str,
        h01_approved: bool,
        egress_allowed: bool,
        quota_micro_usd: int,
    ) -> dict[str, Any]:
        name = (provider_name or "").strip().lower()
        if name not in APPROVED_CLOUD_PROVIDERS:
            raise ModelAdapterError(f"CLOUD_PROVIDER_UNAPPROVED:{name}", decision="DENY")
        if not h01_approved or not egress_allowed:
            raise ModelAdapterError(f"EXTERNAL_PROVIDER_EGRESS_HOLD:{name}", decision="HOLD")
        if quota_micro_usd <= 0:
            raise ModelAdapterError("PROVIDER_QUOTA_INVALID", decision="DENY")
        self.enabled_cloud_providers.add(name)
        self.provider_quotas[name] = int(quota_micro_usd)
        self.provider_spent.setdefault(name, 0)
        return {"provider": name, "enabled": True, "quota_micro_usd": int(quota_micro_usd)}

    def invoke_external_service(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        provider: str,
        endpoint_url: str,
        grant_active: bool,
        estimated_cost_micro_usd: int,
        require_oauth: bool = False,
    ) -> dict[str, Any]:
        if not grant_active:
            raise ModelAdapterError("EXTERNAL_SERVICE_GRANT_DENIED", decision="DENY")
        host = self.egress.validate_url(endpoint_url)
        if require_oauth and not self.oauth.is_connected(tenant_id=tenant_id, provider=provider):
            raise ModelAdapterError("EXTERNAL_OAUTH_REQUIRED", decision="DENY")
        quota = self.provider_quotas.get(provider)
        spent = self.provider_spent.get(provider, 0)
        if quota is not None and spent + estimated_cost_micro_usd > quota:
            raise ModelAdapterError("PROVIDER_QUOTA_EXCEEDED", decision="DENY")
        self.provider_spent[provider] = spent + max(0, int(estimated_cost_micro_usd))
        entry = {
            "tenant_id": tenant_id,
            "agent_id": agent_id,
            "provider": provider,
            "host": host,
            "estimated_cost_micro_usd": int(estimated_cost_micro_usd),
            "cumulative_provider_spent": self.provider_spent[provider],
            "audit_digest": _sha256_json({"tenant_id": tenant_id, "agent_id": agent_id, "provider": provider, "host": host}),
        }
        self.audit_log.append(entry)
        return {"outcome": "ALLOWED_SIMULATED", "audit": entry}
