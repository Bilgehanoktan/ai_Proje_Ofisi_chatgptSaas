"""Tests for Faz 21 #2.2 Scheduled Company Routines (fail-closed, tenant-isolated, persistent)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from app.core.orchestrator.scheduled_company_routines import CompanyRoutineScheduler, RoutineSchedulerError


class ScheduledCompanyRoutinesTests(unittest.TestCase):
    def test_seed_defaults_and_fail_closed_invariants(self) -> None:
        sched = CompanyRoutineScheduler()
        seeded = sched.seed_default_routines(tenant_id="tenant-a", now_epoch=1_000_000)
        self.assertEqual(len(seeded), 3)
        for r in seeded:
            self.assertFalse(r["auto_execute"])
            self.assertTrue(r["h01_approval_required"])
            self.assertFalse(r["outbound_send_allowed"])

        # Idempotent seeding does not duplicate routines
        seeded_again = sched.seed_default_routines(tenant_id="tenant-a", now_epoch=1_000_010)
        self.assertEqual(len(seeded_again), 3)

    def test_due_tick_runs_only_due_unpaused_and_isolates_tenants(self) -> None:
        sched = CompanyRoutineScheduler()
        sched.create_routine(
            tenant_id="tenant-a",
            routine_id="hourly-qa",
            title="Saatlik QA Kontrolü",
            routine_kind="qa_readiness",
            department_slug="qa",
            cadence="hourly",
            now_epoch=1_000_000,
        )
        sched.create_routine(
            tenant_id="tenant-a",
            routine_id="paused-digest",
            title="Duraklatılmış Özet",
            routine_kind="department_digest",
            department_slug="engineering",
            cadence="hourly",
            now_epoch=1_000_000,
        )
        sched.set_paused(tenant_id="tenant-a", routine_id="paused-digest", paused=True)

        sched.create_routine(
            tenant_id="tenant-b",
            routine_id="other-tenant-brief",
            title="Diğer Kiracı Brifingi",
            routine_kind="executive_briefing",
            department_slug="operations",
            cadence="hourly",
            now_epoch=1_000_000,
        )

        # Before due time: nothing runs
        early = sched.run_due_routines(tenant_id="tenant-a", now_epoch=1_000_500)
        self.assertEqual(early, [])

        # At due time (+3600s): only hourly-qa runs for tenant-a (not paused-digest, not tenant-b)
        runs = sched.run_due_routines(
            tenant_id="tenant-a",
            now_epoch=1_003_600,
            context_provider=lambda: {"pending_decisions_count": 2, "errored_agents": 1},
        )
        self.assertEqual([r["routine_id"] for r in runs], ["hourly-qa"])
        self.assertEqual(runs[0]["status"], "COMPLETED_DRAFT")
        self.assertFalse(runs[0]["auto_execute"])
        self.assertTrue(runs[0]["h01_approval_required"])
        self.assertFalse(runs[0]["outbound_send_allowed"])

        # tenant-b has zero runs
        self.assertEqual(sched.list_runs(tenant_id="tenant-b"), [])

    def test_manual_preview_respects_paused_state_and_validates_inputs(self) -> None:
        sched = CompanyRoutineScheduler()
        with self.assertRaises(RoutineSchedulerError) as bad_cadence:
            sched.create_routine(
                tenant_id="tenant-a",
                routine_id="bad-1",
                title="Geçersiz",
                routine_kind="budget_audit",
                department_slug="finance",
                cadence="every_second",
            )
        self.assertEqual(bad_cadence.exception.code, "ROUTINE_INVALID_CADENCE_DENY")

        sched.create_routine(
            tenant_id="tenant-a",
            routine_id="fin-check",
            title="Finans Kontrolü",
            routine_kind="budget_audit",
            department_slug="finance",
            cadence="interval_minutes",
            interval_minutes=30,
            now_epoch=2_000_000,
        )
        sched.set_paused(tenant_id="tenant-a", routine_id="fin-check", paused=True)
        skipped = sched.run_routine_now(tenant_id="tenant-a", routine_id="fin-check", now_epoch=2_000_100)
        self.assertEqual(skipped["status"], "SKIPPED_PAUSED")

        sched.set_paused(tenant_id="tenant-a", routine_id="fin-check", paused=False)
        ran = sched.run_routine_now(
            tenant_id="tenant-a",
            routine_id="fin-check",
            now_epoch=2_000_200,
            context_provider=lambda: {"budget_used_ratio": 0.42},
        )
        self.assertEqual(ran["status"], "COMPLETED_DRAFT")
        self.assertIn("%42.0", ran["summary"])

    def test_persists_routines_and_run_history_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "routines.json"
            s1 = CompanyRoutineScheduler(storage_path=store)
            s1.seed_default_routines(tenant_id="tenant-a", now_epoch=3_000_000)
            s1.run_routine_now(tenant_id="tenant-a", routine_id="daily-ceo-briefing", now_epoch=3_000_100)

            s2 = CompanyRoutineScheduler(storage_path=store)
            self.assertEqual(len(s2.list_routines(tenant_id="tenant-a")), 3)
            runs = s2.list_runs(tenant_id="tenant-a")
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["routine_id"], "daily-ceo-briefing")


if __name__ == "__main__":
    unittest.main()
