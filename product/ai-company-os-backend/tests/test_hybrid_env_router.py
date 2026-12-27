"""Offline unit tests for Faz 21 #1a HybridEnvModelRouter."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from app.engines.budget_engine.live_usage_meter import LiveUsageMeter
from app.engines.model_gateway.hybrid_env_router import (
    HybridEnvModelRouter,
    HybridRouteConfig,
    HybridRouterError,
)


class HybridEnvModelRouterTests(unittest.TestCase):
    def _cfg(self, *, cloud: bool = False, gemini: bool = False, openai: bool = False) -> HybridRouteConfig:
        return HybridRouteConfig(
            ollama_url="http://" + "127.0.0.1:11434",
            ollama_model="qwen2.5-coder:3b",
            cloud_llm_enabled=cloud,
            gemini_configured=gemini,
            gemini_model="gemini-2.5-flash",
            openai_configured=openai,
            openai_model="gpt-4o-mini",
        )

    def test_defaults_to_local_ollama_zero_cost(self) -> None:
        calls: list[tuple[str, dict]] = []

        def fake_post(url: str, payload: dict, headers: dict, timeout: float) -> dict:
            calls.append((url, headers))
            return {"response": "yerel-yanit", "prompt_eval_count": 12, "eval_count": 8}

        meter = LiveUsageMeter(tenant_id="t1", hard_cap_micro_usd=5000)
        router = HybridEnvModelRouter(budget_meter=meter, config=self._cfg(), post_fn=fake_post)
        out = router.generate(prompt="Merhaba", preferred_provider="ollama")
        self.assertEqual(out["provider"], "ollama")
        self.assertFalse(out["is_cloud"])
        self.assertEqual(out["cost_micro_usd"], 0)
        self.assertEqual(out["text"], "yerel-yanit")
        self.assertEqual(meter.remaining_micro_usd, 5000)
        self.assertTrue(calls[0][0].endswith("/api/generate"))

    def test_cloud_disabled_falls_back_or_holds_when_strict(self) -> None:
        router = HybridEnvModelRouter(config=self._cfg(cloud=False, gemini=True))
        fb = router.select_route(preferred_provider="gemini", allow_fallback_to_local=True)
        self.assertEqual(fb.provider, "ollama")
        self.assertEqual(fb.reason, "FALLBACK_CLOUD_DISABLED")
        with self.assertRaisesRegex(HybridRouterError, "CLOUD_LLM_DISABLED_BY_POLICY"):
            router.select_route(preferred_provider="gemini", allow_fallback_to_local=False)

    def test_budget_cap_blocks_cloud_and_allows_local_fallback(self) -> None:
        meter = LiveUsageMeter(tenant_id="t1", hard_cap_micro_usd=1000)
        router = HybridEnvModelRouter(
            budget_meter=meter,
            config=self._cfg(cloud=True, gemini=True, openai=True),
        )
        fb = router.select_route(preferred_provider="gemini", estimated_cost_micro_usd=2500)
        self.assertEqual(fb.provider, "ollama")
        self.assertEqual(fb.reason, "FALLBACK_BUDGET_CAP_REACHED")
        with self.assertRaisesRegex(HybridRouterError, "BUDGET_CAP_EXCEEDED"):
            router.select_route(
                preferred_provider="openai",
                estimated_cost_micro_usd=2500,
                allow_fallback_to_local=False,
            )

    def test_opt_in_gemini_records_usage_without_leaking_key(self) -> None:
        seen_headers: list[dict] = []

        def fake_post(url: str, payload: dict, headers: dict, timeout: float) -> dict:
            seen_headers.append(headers)
            return {
                "candidates": [{"content": {"parts": [{"text": "cloud-ok"}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10},
            }

        meter = LiveUsageMeter(tenant_id="t1", hard_cap_micro_usd=10_000)
        with mock.patch.dict(os.environ, {"AICOS_GEMINI_API_KEY": "secret-demo-key"}, clear=False):
            router = HybridEnvModelRouter(
                budget_meter=meter,
                config=self._cfg(cloud=True, gemini=True),
                post_fn=fake_post,
            )
            out = router.generate(
                prompt="Ozetle",
                preferred_provider="gemini",
                estimated_cost_micro_usd=2500,
            )
        self.assertEqual(out["provider"], "gemini")
        self.assertTrue(out["is_cloud"])
        self.assertEqual(out["text"], "cloud-ok")
        self.assertEqual(meter.remaining_micro_usd, 7500)
        self.assertNotIn("secret-demo-key", str(out))
        self.assertEqual(seen_headers[0]["x-goog-api-key"], "secret-demo-key")


if __name__ == "__main__":
    unittest.main()
