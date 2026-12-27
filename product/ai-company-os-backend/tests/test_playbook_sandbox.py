"""Tests for Faz 21 #2.3 Playbook Builder & Isolated Python Sandbox (fail-closed)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from app.engines.skill_engine.playbook_sandbox import (
    IsolatedPythonSandbox,
    PlaybookRegistry,
    PlaybookSandboxError,
)


class PlaybookSandboxTests(unittest.TestCase):
    def test_sandbox_requires_explicit_authorization_fail_closed(self) -> None:
        sb = IsolatedPythonSandbox()
        with self.assertRaises(PlaybookSandboxError) as ctx:
            sb.execute("result = 2 + 2", sandbox_authorized=False)
        self.assertEqual(ctx.exception.code, "SANDBOX_EXECUTION_NOT_AUTHORIZED_HOLD")
        self.assertEqual(ctx.exception.decision, "HOLD")

    def test_sandbox_blocks_imports_dunder_escape_while_and_file_io(self) -> None:
        sb = IsolatedPythonSandbox()
        attacks = [
            "import os\nresult = os.listdir('.')",
            "from pathlib import Path\nresult = str(Path('.'))",
            "result = open('secret.txt').read()",
            "result = ().__class__.__base__.__subclasses__()",
            "while True:\n    pass",
            "result = eval('1+1')",
            "result = [i for i in range(500000)]",
        ]
        for bad_code in attacks:
            with self.assertRaises(PlaybookSandboxError):
                sb.execute(bad_code, sandbox_authorized=True)

    def test_sandbox_executes_pure_calculations_safely(self) -> None:
        sb = IsolatedPythonSandbox()
        res = sb.execute(
            "vals = inputs['costs']\nprint('ok')\nresult = {'total': sum(vals), 'avg': round(stats.mean(vals), 2)}",
            inputs={"costs": [120, 180, 300]},
            sandbox_authorized=True,
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.status, "OK")
        self.assertEqual(res.result, {"total": 600, "avg": 200.0})
        self.assertEqual(res.stdout.strip(), "ok")
        self.assertFalse(res.network_access)
        self.assertFalse(res.filesystem_access)
        self.assertFalse(res.auto_execute)

    def test_playbook_registry_rejects_unsafe_code_persists_and_runs_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "playbooks.json"
            reg1 = PlaybookRegistry(storage_path=store)
            seeded = reg1.seed_default_playbooks(tenant_id="tenant-a", now_epoch=4_000_000)
            self.assertEqual(len(seeded), 2)

            # Unsafe python_calc step rejected at creation time
            with self.assertRaises(PlaybookSandboxError):
                reg1.create_playbook(
                    tenant_id="tenant-a",
                    playbook_id="bad-pb",
                    title="Güvensiz",
                    department_slug="finance",
                    description="Test",
                    steps=[
                        {
                            "step_id": "s1",
                            "title": "Bad",
                            "kind": "python_calc",
                            "department_slug": "finance",
                            "config": {"code": "import subprocess\nresult = 1"},
                        }
                    ],
                )

            # Reload from disk and dry-run monthly-budget-variance
            reg2 = PlaybookRegistry(storage_path=store)
            with self.assertRaises(PlaybookSandboxError) as unauth:
                reg2.run_playbook_dry_run(
                    tenant_id="tenant-a",
                    playbook_id="monthly-budget-variance",
                    inputs={"planned_usd": 2000, "actual_usd": 1500},
                    sandbox_authorized=False,
                )
            self.assertEqual(unauth.exception.decision, "HOLD")

            run = reg2.run_playbook_dry_run(
                tenant_id="tenant-a",
                playbook_id="monthly-budget-variance",
                inputs={"planned_usd": 2000, "actual_usd": 1500},
                sandbox_authorized=True,
            )
            self.assertEqual(run["status"], "COMPLETED_DRY_RUN")
            self.assertFalse(run["auto_execute"])
            self.assertTrue(run["h01_approval_required"])
            self.assertEqual(run["step_results"][0]["result"]["variance_usd"], 500.0)
            self.assertEqual(run["step_results"][-1]["status"], "WAITING_H01_APPROVAL")


if __name__ == "__main__":
    unittest.main()
