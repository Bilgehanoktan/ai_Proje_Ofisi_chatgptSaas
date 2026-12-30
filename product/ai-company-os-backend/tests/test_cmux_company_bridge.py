"""Unit & integration tests for CMUX hybrid company bridge (Ollama + Codex + Antigravity)."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import pilot_guide, pilot_local_ai_router
from app.core.orchestrator.local_ai_workflow import run_multi_agent_local_ai_workflow
from app.engines.model_gateway.cmux_adapter import (
    CmuxAgentAdapter,
    default_model_for_mode,
    normalize_execution_mode,
    read_aitm_quotas,
    resolve_execution_gateway,
    select_cmux_provider_order,
)
from app.engines.model_gateway.local_adapters import (
    AdapterInvocationRequest,
    AdapterInvocationResult,
    LocalModelGatewayRouter,
    ModelAdapterError,
)
from app.engines.model_gateway.provider_contract import ProviderKind
from app.main import app


class _FakeOllamaAdapter:
    provider = ProviderKind.OLLAMA
    micro_usd_per_token = 1

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[str] = []

    def invoke(self, request: AdapterInvocationRequest) -> AdapterInvocationResult:
        self.calls.append(request.task_id)
        if self.fail:
            raise ModelAdapterError("OLLAMA_INVOKE_FAILED_HOLD:CONNECTION")
        return AdapterInvocationResult(
            provider=ProviderKind.OLLAMA,
            model_name=request.model_name,
            output_text=f"Yerel Ollama yanıtı ({request.task_id})",
            input_tokens=12,
            output_tokens=10,
            estimated_cost_micro_usd=22,
            latency_ms=45,
            is_mock=False,
            is_real_local_model=True,
            provenance_digest="sha256:" + "a" * 64,
            reason="LOCAL_OLLAMA_VERIFIED_RESPONSE",
            spend_allowed=False,
            external_egress=False,
        )


class CmuxCompanyBridgeTests(unittest.TestCase):
    def test_mode_normalization_and_default_models(self) -> None:
        self.assertEqual(normalize_execution_mode("ollama"), "ollama")
        self.assertEqual(normalize_execution_mode("cmux"), "cmux_auto")
        self.assertEqual(normalize_execution_mode("CMUX_AUTO"), "cmux_auto")
        self.assertEqual(normalize_execution_mode("cmux_codex"), "cmux_codex")
        self.assertEqual(normalize_execution_mode("cmux_agy"), "cmux_agy")
        self.assertEqual(normalize_execution_mode("mock"), "mock")
        self.assertIsNone(normalize_execution_mode("openai"))
        self.assertEqual(default_model_for_mode("cmux_codex"), "cmux:codex")
        self.assertEqual(default_model_for_mode("cmux_agy"), "cmux:agy")
        self.assertEqual(default_model_for_mode("cmux_auto", "qwen2.5-coder:7b"), "cmux:auto+qwen2.5-coder:7b")

    def test_read_aitm_quotas_readonly_and_reserve_selection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "usage-v011.sqlite3"
            con = sqlite3.connect(db)
            con.execute(
                "CREATE TABLE quota(profile TEXT, short REAL, weekly REAL, checked TEXT, short_reset TEXT, weekly_reset TEXT)"
            )
            con.execute("INSERT INTO quota VALUES('codex-01', 76.0, 81.0, '2026-12-30T00:00:00Z', NULL, NULL)")
            con.execute("INSERT INTO quota VALUES('agy-claude', 99.2, 99.6, '2026-12-30T00:00:00Z', NULL, NULL)")
            con.execute("INSERT INTO quota VALUES('agy-gemini', 100.0, 6.4, '2026-12-30T00:00:00Z', NULL, NULL)")
            con.commit()
            con.close()

            before = db.read_bytes()
            quotas = read_aitm_quotas(db)
            self.assertEqual(db.read_bytes(), before)
            self.assertEqual(quotas["codex"], 76.0)
            self.assertEqual(quotas["agy"], 99.2)

            self.assertEqual(select_cmux_provider_order(quotas, stage_kind="analysis"), ["agy", "codex"])
            self.assertEqual(select_cmux_provider_order(quotas, stage_kind="review"), ["codex", "agy"])

            # 20% reserve protection
            self.assertEqual(select_cmux_provider_order({"codex": 15.0, "agy": 80.0}, stage_kind="analysis"), ["agy"])
            self.assertEqual(select_cmux_provider_order({"codex": 18.0, "agy": 12.0}, stage_kind="analysis"), [])

    def test_codex_and_agy_direct_modes_and_fail_closed(self) -> None:
        seen_cmds: list[str] = []

        def fake_runner(args, timeout=90.0):
            cmd = args[-1]
            seen_cmds.append(cmd)
            if "codex" in cmd and "exec" in cmd:
                return subprocess.CompletedProcess(args, 0, stdout="Codex analizi hazır.", stderr="")
            if "/agy " in cmd:
                payload = json.dumps({
                    "status": "SUCCESS",
                    "conversation_id": "conv-123",
                    "num_turns": 1,
                    "response": "Antigravity raporu hazır.",
                    "usage": {"input_tokens": 1200, "output_tokens": 150},
                })
                return subprocess.CompletedProcess(args, 0, stdout=payload, stderr="")
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="unexpected")

        req = AdapterInvocationRequest(
            tenant_id="t1",
            project_id="p1",
            workitem_id="wi1",
            task_id="t2_analysis",
            prompt="Pazar analizi yap",
            model_name="cmux:codex",
            max_output_tokens=128,
            max_budget_micro_usd=500,
        )

        codex_adapter = CmuxAgentAdapter(strategy="codex", runner=fake_runner, ensure_session=False)
        res_c = LocalModelGatewayRouter(primary=codex_adapter).invoke_with_budget_and_fallback(req)
        self.assertEqual(res_c.provider, ProviderKind.CMUX)
        self.assertEqual(res_c.model_name, "cmux:codex")
        self.assertFalse(res_c.is_mock)
        self.assertFalse(res_c.is_real_local_model)
        self.assertEqual(res_c.estimated_cost_micro_usd, 0)
        self.assertIn("-s read-only", seen_cmds[-1])

        agy_adapter = CmuxAgentAdapter(strategy="agy", runner=fake_runner, ensure_session=False)
        res_a = LocalModelGatewayRouter(primary=agy_adapter).invoke_with_budget_and_fallback(req)
        self.assertEqual(res_a.provider, ProviderKind.CMUX)
        self.assertEqual(res_a.model_name, "cmux:agy")
        self.assertEqual(res_a.input_tokens, 1200)
        self.assertEqual(res_a.output_tokens, 150)
        self.assertEqual(res_a.estimated_cost_micro_usd, 0)

        # Fail-closed on nonzero exit
        def failing_runner(args, timeout=90.0):
            return subprocess.CompletedProcess(args, 2, stdout="", stderr="auth missing")

        bad_codex = CmuxAgentAdapter(strategy="codex", runner=failing_runner, ensure_session=False)
        with self.assertRaises(ModelAdapterError) as ctx:
            bad_codex.invoke(req)
        self.assertIn("CMUX_CODEX_FAILED_HOLD", ctx.exception.code)

    def test_hybrid_workflow_distributes_ollama_agy_codex_across_stages(self) -> None:
        fake_ollama = _FakeOllamaAdapter()

        def fake_runner(args, timeout=90.0):
            cmd = args[-1]
            if "/agy " in cmd:
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout=json.dumps({
                        "status": "SUCCESS",
                        "conversation_id": "conv-hyb",
                        "num_turns": 1,
                        "response": "Antigravity analiz bulguları.",
                        "usage": {"input_tokens": 900, "output_tokens": 110},
                    }),
                    stderr="",
                )
            return subprocess.CompletedProcess(args, 0, stdout="Codex nihai yönetici raporu.", stderr="")

        gateway, mode, model = resolve_execution_gateway(
            "cmux",
            model_name="qwen2.5-coder:3b",
            ollama_factory=lambda: fake_ollama,
            runner=fake_runner,
            quota_reader=lambda: {"codex": 76.0, "agy": 99.0},
        )
        self.assertEqual(mode, "cmux_auto")
        self.assertTrue(model.startswith("cmux:auto"))

        out = run_multi_agent_local_ai_workflow(
            tenant_id="pilot-local",
            project_id="proj-pilot",
            workitem_id="wi-hyb-1",
            user_request="Şirket büyüme stratejisi hazırla",
            router=gateway,
            model_name=model,
            qa_reviewer_id="qa-independent-pilot",
            total_budget_micro_usd=20000,
            max_output_tokens_per_stage=128,
        )
        self.assertEqual(out["qa_verdict"]["verdict"], "PASS")
        self.assertFalse(out["any_mock_used"])
        self.assertEqual([s["model_name"] for s in out["stages"]], [
            "ollama:qwen2.5-coder:3b",
            "cmux:agy",
            "cmux:codex",
        ])

    def test_pilot_guide_preserves_selected_cmux_mode(self) -> None:
        captured: dict = {}

        def fake_execute(body, specialists, progress):
            captured.update(body)
            return {
                "workitem_id": "wi-g1",
                "mode": body["mode"],
                "model_name": body["model_name"],
                "final_report": "CMUX rapor çıktısı",
                "all_real_local_model": False,
                "any_mock_used": False,
                "total_tokens": 300,
                "stages": [{"role": "researcher", "output_text": "a", "latency_ms": 10}] * 3,
                "qa_verdict": {"verdict": "PASS"},
            }

        plan = pilot_guide.guide({"action": "plan", "goal": "Yeni ürün stratejisi yaz", "mode": "cmux_auto"}, fake_execute)
        self.assertEqual(plan["mode"], "cmux_auto")
        res = pilot_guide.guide(
            {"action": "approve", "key": plan["key"], "goal": plan["goal"], "team": plan["team"], "approved": True},
            fake_execute,
        )
        self.assertEqual(captured["mode"], "cmux_auto")
        self.assertEqual(res["mode"], "cmux_auto")

    def test_fastapi_status_and_simulate_endpoints_support_cmux(self) -> None:
        client = TestClient(app)
        with patch.object(pilot_local_ai_router, "cmux_runtime_status", return_value={
            "distro": "Ubuntu-AITM",
            "session": "aios-company",
            "wsl_running": True,
            "quotas_pct": {"codex": 76.0, "agy": 99.2},
            "recommended_primary": "agy",
            "supported_modes": ["ollama", "cmux_auto", "cmux_codex", "cmux_agy", "mock"],
            "sandbox_mode": "read-only",
            "spend_allowed": False,
        }):
            r = client.get("/api/v1/pilot/cmux-status")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["recommended_primary"], "agy")

        from app.api.ceo_command_router import get_ceo_service
        from app.api.company_session import CompanySession, company_session

        fixture = CompanySession(get_ceo_service(), "human-ceo-h01", 4, 256, t1_dispatch_authorized=True)
        with patch.dict(app.dependency_overrides, {company_session: lambda: fixture}):
            sim = client.post(
                "/api/v1/ceo/directives/simulate",
                json={"directive": "Pazar stratejisi çıkar", "blueprint": "core_4", "mode": "cmux_auto"},
            )
        self.assertEqual(sim.status_code, 200)
        self.assertEqual(sim.json()["mode"], "cmux_auto")
        self.assertGreater(sim.json()["estimated_latency_sec"], 0)


if __name__ == "__main__":
    unittest.main()
