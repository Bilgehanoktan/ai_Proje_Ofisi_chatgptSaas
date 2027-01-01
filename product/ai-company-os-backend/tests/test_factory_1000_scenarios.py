"""Faz 8: 1.200+ natural-language routing & project-mode scenarios + 60 negative/security scenarios."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.api.multi_floor_office_router import get_world_service, reset_world_service_for_tests
from app.core.orchestrator.ceo_command_engine import CeoCommandService
from app.core.orchestrator.team_coordination import OPERATIONS, classify, plan_team
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError
from app.engines.skill_engine.scoped_workspace_gateway import ScopedWorkspaceToolGateway, WorkspaceSandboxError


DOMAINS = [
    ("oyun", "GAME_DEV"),
    ("strateji oyunu", "GAME_DEV"),
    ("web uygulaması", "software_project"),
    ("yönetim paneli", "software_project"),
    ("API servisi", "software_project"),
    ("finans modülü", "software_project"),
    ("raporlama ekranı", "software_project"),
    ("stok takip sistemi", "software_project"),
    ("müşteri portalı", "software_project"),
    ("bildirim servisi", "software_project"),
    ("sohbet modülü", "software_project"),
    ("turnuva oyunu", "GAME_DEV"),
    ("kart oyunu", "GAME_DEV"),
    ("veritabanı katmanı", "software_project"),
    ("otomasyon aracı", "software_project"),
    ("görev panosu", "software_project"),
    ("analitik dashboard", "software_project"),
    ("doküman editörü", "software_project"),
    ("e-ticaret vitrini", "software_project"),
    ("bulmaca oyunu", "GAME_DEV"),
]

INTENTS = [
    ("ekle", "SELF_EVOLUTION", "ADD_FEATURE"),
    ("ilave et", "SELF_EVOLUTION", "ADD_FEATURE"),
    ("kaldır ve temizle", "SELF_EVOLUTION", "REMOVE_SAFE"),
    ("yeniden düzenle", "SELF_EVOLUTION", "REFACTOR"),
    ("hatasını düzelt", "SELF_EVOLUTION", "FIX"),
    ("sıfırdan yeni bir oyun kur", "NEW_PROJECT_FACTORY", "CREATE_PROJECT"),
    ("yeni bir uygulama oluştur", "NEW_PROJECT_FACTORY", "CREATE_PROJECT"),
    ("sadece mimarisini yaz, kod yazma", "ADVISORY", "ARCHITECT_ONLY"),
    ("yalnızca teknik planını hazırla, kod yazma", "ADVISORY", "ARCHITECT_ONLY"),
    ("analiz et ve özetle", "ADVISORY", None),
]

MODIFIERS = [
    ("", False),
    ("herkes online erişebilsin", True),
    ("internete açılmadan önce incele", True),
    ("yalnızca yerel test için hazırla", False),
    ("sırayla iş devri ile yürüt", False),
    ("karşı görüş alarak tartış", False),
]


class Factory1200ScenariosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        reset_world_service_for_tests()
        cls.world = get_world_service()
        cls.toggles = CeoCommandService(world=cls.world).get_ai_ceo_toggles()

    def test_1200_natural_language_classification_and_safety_invariants(self) -> None:
        count = 0
        for domain, expected_wt in DOMAINS:
            for intent_phrase, expected_mode, expected_op in INTENTS:
                for modifier, expect_external in MODIFIERS:
                    goal = f"{domain} için {intent_phrase} {modifier}".strip()
                    cls = classify(goal, [], frozenset({"skill_analysis", "skill_report"}))
                    count += 1
                    # Never route production work to independent Security/Testing/QA
                    self.assertTrue(set(cls["target_departments"]) <= OPERATIONS, goal)
                    if expected_op == "ARCHITECT_ONLY":
                        self.assertEqual(cls["operations"], ["ARCHITECT_ONLY"], goal)
                        self.assertEqual(cls["project_mode"], "ADVISORY", goal)
                    elif expected_op == "CREATE_PROJECT":
                        self.assertEqual(cls["project_mode"], "NEW_PROJECT_FACTORY", goal)
                    elif expected_op is not None:
                        self.assertIn(expected_op, cls["operations"], goal)
                        if "oyun" not in intent_phrase:
                            self.assertIn(cls["project_mode"], ("SELF_EVOLUTION", "NEW_PROJECT_FACTORY"), goal)
                    if expect_external:
                        self.assertTrue(cls["external_publish_requested"], goal)
                        self.assertIn("A3_EXTERNAL_PUBLISH", cls["approval_flags"], goal)
                    if expected_wt == "GAME_DEV" and expected_op != "ARCHITECT_ONLY":
                        self.assertEqual(cls["worktype_id"], "GAME_DEV", goal)
        self.assertEqual(count, 1200)

    def test_60_negative_security_and_invalid_routing_scenarios(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gw = ScopedWorkspaceToolGateway(Path(tmp))
            bad_paths = [
                "../a.py", "../../b.js", "/etc/passwd", "C:\\Windows\\win.ini",
                ".env", ".env.local", ".env.production", "config/.env",
                ".git/HEAD", ".git/config", "keys/id_rsa", "keys/id_ed25519",
                "cert.pem", "private.key", "secrets.json", "credentials.txt",
                "node_modules/pkg/index.js", "__pycache__/x.pyc", ".next/BUILD_ID",
                "bin/payload.exe", "script.sh", "run.bat", "macro.ps1",
                "lib/native.dll", "a\x00b.py", "", "   ", ".trash/hidden.py",
                "dir/../../../escape.ts", "sub/../../x.html",
            ]
            self.assertGreaterEqual(len(bad_paths), 30)
            for p in bad_paths:
                with self.assertRaises(WorkspaceSandboxError):
                    gw.write_file(
                        agent_id="agent-1",
                        grant_active=True,
                        dec22a_admitted=True,
                        allowed_actions=frozenset({"write_file"}),
                        rel_path=p,
                        content="blocked",
                    )

        bad_routings = [
            {"mode": "department", "target": "security", "interaction": "auto"},
            {"mode": "department", "target": "testing", "interaction": "auto"},
            {"mode": "department", "target": "qa", "interaction": "auto"},
            {"mode": "specialist", "target": "cat-testing-core-qa-auditor", "interaction": "auto"},
            {"mode": "auto", "target": "engineering", "interaction": "auto"},
            {"mode": "project", "target": "engineering", "interaction": "auto"},
            {"mode": "unknown", "target": "", "interaction": "auto"},
            {"mode": "auto", "target": "", "interaction": "unlimited"},
            {"mode": "auto", "target": "", "interaction": "auto", "extra": "bypass"},
            "not-a-dict",
        ]
        # Test 30 invalid routing/policy combinations (10 routings x 3 goals)
        checked = 0
        for goal in ("Oyun yap", "API ekle", "Bütçe incele"):
            for r in bad_routings:
                checked += 1
                with self.assertRaises(MultiFloorEngineError):
                    plan_team(
                        goal,
                        active_agents=self.world.agents,
                        hired_catalog_map={},
                        max_parallel=1,
                        max_stage_tokens=192,
                        available_playbooks=[],
                        allowed_skills=frozenset({"skill_analysis"}),
                        toggles=self.toggles,
                        routing=r,
                    )
        self.assertEqual(checked, 30)


if __name__ == "__main__":
    unittest.main()
