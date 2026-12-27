"""Faz 7A-7D Tests: Unified Model Adapter, Mock, Cloud Hold Stubs, Local Ollama & Budget/Fallback."""
from __future__ import annotations

import os
import unittest

from app.engines.model_gateway.local_adapters import (
    AdapterInvocationRequest,
    CloudAdapterHoldStub,
    LocalModelGatewayRouter,
    MockModelAdapter,
    ModelAdapterError,
    OllamaLocalAdapter,
)
from app.engines.model_gateway.provider_contract import ProviderKind

RUN_LIVE_OLLAMA = os.environ.get("AIOS_LIVE_OLLAMA_TEST") == "1"


def _req(**overrides) -> AdapterInvocationRequest:
    base = dict(
        tenant_id="tenant-f7",
        project_id="proj-f7",
        workitem_id="wi-f7-1",
        task_id="t1-research",
        prompt="Summarize in one short sentence what a project management tool does.",
        model_name="qwen2.5-coder:3b",
        max_output_tokens=64,
        max_budget_micro_usd=1000,
        timeout_seconds=30.0,
    )
    base.update(overrides)
    return AdapterInvocationRequest(**base)


class Faz7ModelAdapterUnitTests(unittest.TestCase):
    def test_mock_adapter_is_explicitly_marked_synthetic_and_no_spend(self) -> None:
        adapter = MockModelAdapter()
        res = adapter.invoke(_req(model_name="mock-v1"))
        self.assertTrue(res.is_mock)
        self.assertFalse(res.is_real_local_model)
        self.assertFalse(res.spend_allowed)
        self.assertFalse(res.external_egress)
        self.assertEqual(res.provider, ProviderKind.SAMPLE)
        self.assertTrue(res.provenance_digest.startswith("sha256:"))

    def test_cloud_adapters_fail_closed_with_egress_hold(self) -> None:
        for provider in (ProviderKind.OPENAI, ProviderKind.GOOGLE):
            stub = CloudAdapterHoldStub(provider)
            with self.assertRaisesRegex(ModelAdapterError, f"EXTERNAL_PROVIDER_EGRESS_HOLD:{provider.value}"):
                stub.invoke(_req(model_name="cloud-model"))

    def test_ollama_adapter_rejects_non_loopback_hosts(self) -> None:
        for bad_url in (
            "http://10.0.0.5:11434",
            "https://api.openai.com",
            "http://evil.example.com:11434",
            "ftp://127.0.0.1:11434",
            "",
        ):
            with self.assertRaises(ModelAdapterError):
                OllamaLocalAdapter(base_url=bad_url)

    def test_router_enforces_budget_limit_before_invocation(self) -> None:
        router = LocalModelGatewayRouter(primary=MockModelAdapter(micro_usd_per_token=10))
        with self.assertRaisesRegex(ModelAdapterError, "INSUFFICIENT_BUDGET_HOLD"):
            router.invoke_with_budget_and_fallback(_req(max_output_tokens=100, max_budget_micro_usd=50))

    def test_router_controlled_fallback_on_primary_failure(self) -> None:
        primary = MockModelAdapter(fail_with_code="OLLAMA_INVOKE_FAILED_HOLD")
        fallback = MockModelAdapter()
        router = LocalModelGatewayRouter(primary=primary, fallback=fallback, fallback_model_name="mock-fallback")
        res = router.invoke_with_budget_and_fallback(_req(model_name="primary-model"))
        self.assertTrue(res.fallback_used)
        self.assertEqual(res.model_name, "mock-fallback")
        self.assertTrue(res.is_mock)
        self.assertFalse(res.is_real_local_model)
        self.assertFalse(res.spend_allowed)

    def test_router_never_falls_back_bypassing_cloud_egress_hold(self) -> None:
        router = LocalModelGatewayRouter(
            primary=CloudAdapterHoldStub(ProviderKind.OPENAI),
            fallback=MockModelAdapter(),
        )
        with self.assertRaisesRegex(ModelAdapterError, "EXTERNAL_PROVIDER_EGRESS_HOLD:OPENAI"):
            router.invoke_with_budget_and_fallback(_req())

    def test_ollama_invoke_preserves_timeout_http_and_connection_causes(self) -> None:
        from unittest.mock import patch
        from urllib.error import HTTPError, URLError

        adapter = OllamaLocalAdapter(base_url="http://" + "127.0.0.1:11434")

        with patch("app.engines.model_gateway.local_adapters.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(ModelAdapterError) as ctx:
                adapter.invoke(_req(timeout_seconds=120.0))
            self.assertEqual(ctx.exception.code, "OLLAMA_INVOKE_FAILED_HOLD:TIMEOUT")
            self.assertIn("120.0", ctx.exception.detail)

        http_err = HTTPError("http://" + "127.0.0.1:11434/api/generate", 404, "Not Found", {}, None)
        with patch("app.engines.model_gateway.local_adapters.urlopen", side_effect=http_err):
            with self.assertRaises(ModelAdapterError) as ctx:
                adapter.invoke(_req(model_name="missing:latest"))
            self.assertEqual(ctx.exception.code, "OLLAMA_INVOKE_FAILED_HOLD:HTTP_404")
            self.assertIn("missing:latest", ctx.exception.detail)

        with patch("app.engines.model_gateway.local_adapters.urlopen", side_effect=URLError("Connection refused")):
            with self.assertRaises(ModelAdapterError) as ctx:
                adapter.invoke(_req())
            self.assertEqual(ctx.exception.code, "OLLAMA_INVOKE_FAILED_HOLD:CONNECTION")
            self.assertIn("Connection refused", ctx.exception.detail)


@unittest.skipUnless(RUN_LIVE_OLLAMA, "AIOS_LIVE_OLLAMA_TEST!=1")
class Faz7LiveLocalOllamaTests(unittest.TestCase):
    def test_real_local_ollama_qwen_inference_and_token_accounting(self) -> None:
        ollama = OllamaLocalAdapter(base_url="http://127.0.0.1:11434")
        models = ollama.list_local_models()
        self.assertTrue(len(models) >= 1, "No local Ollama models found")
        chosen = "qwen2.5-coder:3b" if "qwen2.5-coder:3b" in models else models[0]

        router = LocalModelGatewayRouter(primary=ollama)
        res = router.invoke_with_budget_and_fallback(
            _req(
                model_name=chosen,
                prompt="Reply with exactly two words: AI Ready.",
                max_output_tokens=32,
                max_budget_micro_usd=5000,
                timeout_seconds=60.0,
            )
        )
        self.assertEqual(res.provider, ProviderKind.OLLAMA)
        self.assertFalse(res.is_mock)
        self.assertTrue(res.is_real_local_model)
        self.assertFalse(res.spend_allowed)
        self.assertFalse(res.external_egress)
        self.assertGreater(len(res.output_text), 0)
        self.assertGreater(res.input_tokens, 0)
        self.assertGreater(res.output_tokens, 0)
        self.assertTrue(res.provenance_digest.startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
