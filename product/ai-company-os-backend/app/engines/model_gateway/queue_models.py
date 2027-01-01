"""Operator-owned local routing. Clients select a profile, never an endpoint or model path."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable

from app.engines.model_gateway.local_adapters import (
    LocalModelGatewayRouter, ModelAdapter, ModelAdapterError, OllamaLocalAdapter,
)


@dataclass(frozen=True)
class LocalProfile:
    label: str
    fast: str
    expert: str
    factory: Callable[[], ModelAdapter] = OllamaLocalAdapter

    def describe(self):
        return {"label": self.label, "fast": self.fast, "expert": self.expert}

    def for_stage(self, stage):
        return self.fast if stage["compute_tier"] in ("FAST_3B", "BALANCED_3B") else self.expert


class VerifiedLocalRouter(LocalModelGatewayRouter):
    """No implicit substitution or mock fallback in a durable job."""

    def invoke_with_budget_and_fallback(self, request):
        result = super().invoke_with_budget_and_fallback(request)
        if (result.model_name != request.model_name or result.is_mock or result.external_egress
                or result.spend_allowed or not result.is_real_local_model or result.fallback_used
                or result.provider != self.primary.provider or not result.output_text.strip()):
            raise ModelAdapterError("QUEUE_LOCAL_MODEL_MISMATCH", decision="HOLD")
        return result


class LocalProfiles:
    def __init__(self, profiles=None):
        fast, expert = "qwen2.5-coder:3b", "qwen2.5-coder:7b"
        self._profiles = dict(profiles) if profiles is not None else {
            "auto": LocalProfile("Göreve göre 3B ve 7B", fast, expert),
            "coder-3b": LocalProfile("Qwen Coder 3B", fast, fast),
            "coder-7b": LocalProfile("Qwen Coder 7B", expert, expert),
        }
        for key, profile in self._profiles.items():
            if not re.fullmatch(r"[a-z0-9_-]{1,48}", key) or not isinstance(profile, LocalProfile):
                raise ValueError("INVALID_MODEL_PROFILE")
            for name in (profile.fast, profile.expert):
                if not re.fullmatch(r"[a-zA-Z0-9._/-]+(:[a-zA-Z0-9_.-]+)?", name) or ".." in name:
                    raise ValueError("INVALID_LOCAL_MODEL")

    def list(self):
        return [{"id": name, **p.describe()} for name, p in self._profiles.items()]

    def resolve(self, name):
        if not isinstance(name, str) or name not in self._profiles:
            raise ModelAdapterError("QUEUE_PROFILE_UNAVAILABLE", decision="HOLD")
        return self._profiles[name]

    def gateway(self, name, pinned, model):
        profile = self.resolve(name)
        if pinned != profile.describe() or model not in (profile.fast, profile.expert):
            raise ModelAdapterError("QUEUE_PROFILE_CHANGED", decision="HOLD")
        adapter = (OllamaLocalAdapter(compact_context=True, release_after_call=profile.fast != profile.expert)
                   if profile.factory is OllamaLocalAdapter else profile.factory())
        if isinstance(adapter, OllamaLocalAdapter) and model not in adapter.list_local_models(timeout_seconds=5):
            raise ModelAdapterError("QUEUE_MODEL_NOT_INSTALLED", decision="HOLD")
        return VerifiedLocalRouter(primary=adapter)
