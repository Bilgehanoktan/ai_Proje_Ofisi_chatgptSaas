"""Faz 21 #1a — Hybrid AI Model Router (Local Ollama default + budget-capped optional Cloud).

Env variables:
  - AICOS_OLLAMA_URL (default: http://127.0.0.1:11434)
  - AICOS_OLLAMA_MODEL (default: qwen2.5-coder:3b)
  - AICOS_CLOUD_LLM_ENABLED (must be "1" to permit cloud API calls; default "0")
  - AICOS_GEMINI_API_KEY / AICOS_GEMINI_MODEL (default: gemini-2.5-flash)
  - AICOS_OPENAI_API_KEY / AICOS_OPENAI_MODEL (default: gpt-4o-mini)

Fail-closed invariants:
  - Default route is always local Ollama ($0).
  - Cloud providers are denied unless AICOS_CLOUD_LLM_ENABLED=1 AND API key is set.
  - Cloud requests exceeding remaining hard_cap_micro_usd are strictly denied.
  - API keys are never included in route decisions, errors, or telemetry.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Any, Callable
import urllib.request

from app.engines.budget_engine.live_usage_meter import LiveUsageMeter

HttpJsonPostFn = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]

# Conservative per-request cost estimates in micro-USD (1 USD = 1_000_000 micro-USD)
_DEFAULT_EST_COST_MICRO_USD: dict[str, int] = {
    "ollama": 0,
    "gemini": 2_500,
    "openai": 4_000,
}


class HybridRouterError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


@dataclass(frozen=True)
class HybridRouteConfig:
    ollama_url: str
    ollama_model: str
    cloud_llm_enabled: bool
    gemini_configured: bool
    gemini_model: str
    openai_configured: bool
    openai_model: str


@dataclass(frozen=True)
class HybridRouteDecision:
    provider: str  # "ollama" | "gemini" | "openai"
    model_name: str
    estimated_cost_micro_usd: int
    is_cloud: bool
    reason: str


def load_hybrid_config_from_env() -> HybridRouteConfig:
    return HybridRouteConfig(
        ollama_url=os.environ.get("AICOS_OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/"),
        ollama_model=os.environ.get("AICOS_OLLAMA_MODEL", "qwen2.5-coder:3b").strip() or "qwen2.5-coder:3b",
        cloud_llm_enabled=os.environ.get("AICOS_CLOUD_LLM_ENABLED", "0").strip() == "1",
        gemini_configured=bool(os.environ.get("AICOS_GEMINI_API_KEY", "").strip()),
        gemini_model=os.environ.get("AICOS_GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        openai_configured=bool(os.environ.get("AICOS_OPENAI_API_KEY", "").strip()),
        openai_model=os.environ.get("AICOS_OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
    )


def _default_json_post(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_seconds: float,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    merged_headers = {"Content-Type": "application/json; charset=utf-8", **headers}
    req = urllib.request.Request(url, data=body, headers=merged_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:  # nosec B310
        raw = resp.read().decode("utf-8", errors="replace")
    parsed = json.loads(raw)
    return parsed if isinstance(parsed, dict) else {"raw": parsed}


class HybridEnvModelRouter:
    """Budget-capped hybrid router defaulting to local Ollama ($0)."""

    def __init__(
        self,
        *,
        budget_meter: LiveUsageMeter | None = None,
        config: HybridRouteConfig | None = None,
        post_fn: HttpJsonPostFn | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.budget_meter = budget_meter
        self.config = config or load_hybrid_config_from_env()
        self._post = post_fn or _default_json_post
        self.timeout_seconds = timeout_seconds

    def select_route(
        self,
        *,
        preferred_provider: str = "ollama",
        estimated_cost_micro_usd: int | None = None,
        allow_fallback_to_local: bool = True,
    ) -> HybridRouteDecision:
        pref = (preferred_provider or "ollama").strip().lower()
        if pref not in ("ollama", "gemini", "openai"):
            raise HybridRouterError(f"UNKNOWN_PROVIDER:{pref}")

        if pref == "ollama":
            return HybridRouteDecision(
                provider="ollama",
                model_name=self.config.ollama_model,
                estimated_cost_micro_usd=0,
                is_cloud=False,
                reason="LOCAL_DEFAULT_ZERO_COST",
            )

        # Cloud route requested (gemini | openai)
        if not self.config.cloud_llm_enabled:
            if allow_fallback_to_local:
                return HybridRouteDecision(
                    provider="ollama",
                    model_name=self.config.ollama_model,
                    estimated_cost_micro_usd=0,
                    is_cloud=False,
                    reason="FALLBACK_CLOUD_DISABLED",
                )
            raise HybridRouterError("CLOUD_LLM_DISABLED_BY_POLICY", decision="HOLD")

        configured = self.config.gemini_configured if pref == "gemini" else self.config.openai_configured
        if not configured:
            if allow_fallback_to_local:
                return HybridRouteDecision(
                    provider="ollama",
                    model_name=self.config.ollama_model,
                    estimated_cost_micro_usd=0,
                    is_cloud=False,
                    reason="FALLBACK_API_KEY_MISSING",
                )
            raise HybridRouterError(f"CLOUD_API_KEY_MISSING:{pref}", decision="HOLD")

        est_cost = (
            _DEFAULT_EST_COST_MICRO_USD[pref]
            if estimated_cost_micro_usd is None
            else max(0, int(estimated_cost_micro_usd))
        )
        if self.budget_meter is not None and est_cost > self.budget_meter.remaining_micro_usd:
            if allow_fallback_to_local:
                return HybridRouteDecision(
                    provider="ollama",
                    model_name=self.config.ollama_model,
                    estimated_cost_micro_usd=0,
                    is_cloud=False,
                    reason="FALLBACK_BUDGET_CAP_REACHED",
                )
            raise HybridRouterError("BUDGET_CAP_EXCEEDED", decision="DENY")

        model_name = self.config.gemini_model if pref == "gemini" else self.config.openai_model
        return HybridRouteDecision(
            provider=pref,
            model_name=model_name,
            estimated_cost_micro_usd=est_cost,
            is_cloud=True,
            reason="CLOUD_OPT_IN_BUDGET_OK",
        )

    def generate(
        self,
        *,
        prompt: str,
        preferred_provider: str = "ollama",
        department: str = "general",
        agent_id: str = "agent-0",
        estimated_cost_micro_usd: int | None = None,
        allow_fallback_to_local: bool = True,
    ) -> dict[str, Any]:
        if not prompt.strip():
            raise HybridRouterError("EMPTY_PROMPT")
        decision = self.select_route(
            preferred_provider=preferred_provider,
            estimated_cost_micro_usd=estimated_cost_micro_usd,
            allow_fallback_to_local=allow_fallback_to_local,
        )

        if decision.provider == "ollama":
            resp = self._post(
                f"{self.config.ollama_url}/api/generate",
                {"model": decision.model_name, "prompt": prompt, "stream": False},
                {},
                self.timeout_seconds,
            )
            text = str(resp.get("response", ""))
            in_tok = max(0, int(resp.get("prompt_eval_count", 0) or 0))
            out_tok = max(0, int(resp.get("eval_count", 0) or 0))
        elif decision.provider == "gemini":
            api_key = os.environ.get("AICOS_GEMINI_API_KEY", "").strip()
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{decision.model_name}:generateContent"
            resp = self._post(
                url,
                {"contents": [{"parts": [{"text": prompt}]}]},
                {"x-goog-api-key": api_key},
                self.timeout_seconds,
            )
            candidates = resp.get("candidates") or []
            text = ""
            if candidates and isinstance(candidates[0], dict):
                parts = candidates[0].get("content", {}).get("parts") or []
                if parts and isinstance(parts[0], dict):
                    text = str(parts[0].get("text", ""))
            usage = resp.get("usageMetadata") or {}
            in_tok = max(0, int(usage.get("promptTokenCount", 0) or 0))
            out_tok = max(0, int(usage.get("candidatesTokenCount", 0) or 0))
        else:
            api_key = os.environ.get("AICOS_OPENAI_API_KEY", "").strip()
            url = "https://api.openai.com/v1/chat/completions"
            resp = self._post(
                url,
                {"model": decision.model_name, "messages": [{"role": "user", "content": prompt}]},
                {"Authorization": f"Bearer {api_key}"},
                self.timeout_seconds,
            )
            choices = resp.get("choices") or []
            text = ""
            if choices and isinstance(choices[0], dict):
                text = str(choices[0].get("message", {}).get("content", ""))
            usage = resp.get("usage") or {}
            in_tok = max(0, int(usage.get("prompt_tokens", 0) or 0))
            out_tok = max(0, int(usage.get("completion_tokens", 0) or 0))

        if self.budget_meter is not None:
            self.budget_meter.record_usage(
                department=department,
                agent_id=agent_id,
                model_name=decision.model_name,
                input_tokens=in_tok,
                output_tokens=out_tok,
                micro_usd=decision.estimated_cost_micro_usd,
            )

        return {
            "provider": decision.provider,
            "model_name": decision.model_name,
            "is_cloud": decision.is_cloud,
            "route_reason": decision.reason,
            "text": text,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cost_micro_usd": decision.estimated_cost_micro_usd,
        }
