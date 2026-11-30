import os
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from travel_agent.models import TravelRequest
from travel_agent.agent import AgentResult


APP = str(Path(__file__).resolve().parents[1] / "app.py")


class AppTests(unittest.TestCase):
    @patch.dict(os.environ, {"OPENAI_API_KEY": "", "OPENAI_MODEL": "gpt-4.1-mini"})
    def test_missing_key_disables_run(self):
        app = AppTest.from_file(APP).run()
        self.assertFalse(app.exception)
        self.assertTrue(next(button for button in app.button if button.label == "运行 Agent").disabled)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
    @patch("travel_agent.openai_model.OpenAIJsonModel")
    @patch("travel_agent.TravelAgent")
    def test_submission_renders_and_persists_result(self, agent, model):
        request = TravelRequest("杭州两天", "杭州", 2, None, None, None, None, None, ())
        result = AgentResult(request, "completed", [
            {"day": 1, "activities": ["西湖"]},
            {"day": 2, "activities": ["灵隐寺"]},
        ], "两天行程", [], [])

        def run(text, on_event):
            on_event({"type": "parsed", "request": request.to_dict()})
            on_event({"type": "model_start", "step": 1})
            return result

        agent.return_value.run.side_effect = run
        app = AppTest.from_file(APP).run()
        app.text_area[0].set_value("杭州两天")
        next(button for button in app.button if button.label == "运行 Agent").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["result"]["request"]["days"], 2)
        self.assertTrue(any(heading.value == "第 2 天" for heading in app.subheader))
        app.run()
        self.assertFalse(app.exception)
        agent.return_value.run.assert_called_once()
        model.return_value.close.assert_called_once()

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
    @patch("travel_agent.openai_model.OpenAIJsonModel")
    @patch("travel_agent.TravelAgent")
    def test_failure_is_displayed(self, agent, model):
        agent.return_value.run.side_effect = ValueError("模型未返回文本")
        app = AppTest.from_file(APP).run()
        next(button for button in app.button if button.label == "运行 Agent").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("模型未返回文本" in error.value for error in app.error))
        model.return_value.close.assert_called_once()
