from unittest import TestCase
from unittest.mock import Mock, patch
from fastapi import HTTPException
from app.api.pilot_guide import guide


class TestPilotGuide(TestCase):
    def setUp(self):
        self.run = Mock()
        self.plan = guide(dict(action="plan",goal="Synthetic research report"), self.run)
        self.approve = dict(self.plan, action="approve", approved=True)
        self.run.assert_not_called()

    def test_invalid_and_cancel(self):
        for change in [dict(approved=1),dict(goal="changed"),dict(team=[])]:
            with self.assertRaises(HTTPException):
                guide({**self.approve, **change}, self.run)
        guide(dict(self.plan,action="cancel"), self.run)
        with self.assertRaises(HTTPException):
            guide(self.approve,self.run)
        self.run.assert_not_called()

    def test_expiry(self):
        with patch("app.api.pilot_guide.monotonic",return_value=float("inf")):
            with self.assertRaises(HTTPException) as e:
                guide(self.approve,self.run)
            self.assertEqual(e.exception.status_code,410)
        self.run.assert_not_called()

    def test_once_and_progress(self):
        def execute(body, team, progress):
            self.assertEqual(tuple(self.plan["team"]),team)
            self.assertEqual(body["mode"],"ollama")
            progress(2)
            self.assertEqual(guide(dict(self.plan,action="status"),self.run)["stage"],2)
            with self.assertRaises(HTTPException):
                guide(self.approve,self.run)
            return "ok"
        self.run.side_effect = execute
        self.assertEqual(guide(self.approve,self.run),"ok")
        with self.assertRaises(HTTPException):
            guide(self.approve,self.run)
        self.run.assert_called_once()

    def test_self_improvement_intent_and_smart_depth(self):
        plan = guide(
            dict(
                action="plan",
                goal="kendinigelistirebiliyor musun?hangi konularda geliştirmeliyiz",
                depth="smart",
                follow_up_context="Önceki turda UI sadeleştirildi.",
            ),
            self.run,
        )
        self.assertEqual(plan["team"], ["Baş Orkestratör", "Çekirdek Sistem Mühendisi", "Kalite & Kanıt Denetçisi"])
        self.assertEqual(plan["depth"], "smart")
        self.assertEqual(len(plan["suggestions"]), 3)

        def execute(body, team, progress):
            self.assertEqual(body["model_name"], "qwen2.5-coder:7b")
            self.assertEqual(body["max_output_tokens_per_stage"], 384)
            self.assertIn("AI Company OS", body["context_hint"])
            self.assertIn("UI sadeleştirildi", body["context_hint"])
            return {"final_report": "1. Öneri", "all_real_local_model": True}

        self.run.side_effect = execute
        res = guide(dict(plan, action="approve", approved=True), self.run)
        self.assertEqual(len(res["next_suggestions"]), 3)
