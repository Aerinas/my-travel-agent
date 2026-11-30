import os
import unittest
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from test_agent import BASE, ScriptedModel, call, final

APP = str(Path(__file__).resolve().parents[1] / "app.py")

def button(app, label):
    return next(item for item in app.button if item.label == label)

class AppTests(unittest.TestCase):
    @patch.dict(os.environ, {"OPENAI_API_KEY": ""})
    def test_missing_key_disables_run(self):
        app = AppTest.from_file(APP).run()
        self.assertFalse(app.exception)
        self.assertTrue(button(app, "运行 Agent").disabled)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
    @patch("travel_agent.openai_model.OpenAIJsonModel")
    def test_missing_date_then_followup_retains_both_runs(self, adapter):
        model = ScriptedModel({**BASE, "departure_date": None}, BASE, call("search_trains"), call("search_flights"), final())
        adapter.return_value.side_effect = model
        app = AppTest.from_file(APP).run()
        button(app, "运行 Agent").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["result"]["status"], "needs_input")
        self.assertEqual(len(model.messages), 1)
        self.assertEqual(app.text_area[0].label, "补充信息")
        app.text_area[0].set_value("2026年12月10日")
        button(app, "提交补充并继续").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["result"]["recommended_id"], "train:DEMO-G303")
        self.assertEqual(len(app.session_state["runs"]), 2)
        self.assertEqual(len(app.session_state["employee_messages"]), 2)
        before = len(model.messages)
        app.run()
        self.assertEqual(len(model.messages), before)
        button(app, "清空结果").click().run()
        self.assertNotIn("result", app.session_state)
        self.assertFalse(app.exception)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
    @patch("travel_agent.openai_model.OpenAIJsonModel")
    def test_failure_is_redacted_and_keeps_trace(self, adapter):
        adapter.return_value.side_effect = ValueError("JSON无法解析 test-key")
        app = AppTest.from_file(APP).run()
        button(app, "运行 Agent").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("[REDACTED]" in item.value for item in app.error))
        self.assertEqual(app.session_state["trace"][-1]["type"], "run_error")
        adapter.return_value.close.assert_called_once()
