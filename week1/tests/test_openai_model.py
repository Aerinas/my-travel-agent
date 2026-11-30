import unittest
from types import SimpleNamespace
from unittest.mock import patch

from travel_agent.openai_model import OpenAIJsonModel


class OpenAIModelTests(unittest.TestCase):
    @patch("travel_agent.openai_model.OpenAI")
    def test_responses_request_and_json_decode(self, client):
        client.return_value.responses.create.return_value = SimpleNamespace(
            status="completed", output_text='{"days": 3}',
        )
        model = OpenAIJsonModel("test-key", timeout=12)
        messages = [{"role": "user", "content": "Return JSON"}]
        self.assertEqual(model(messages), {"days": 3})
        payload = client.return_value.responses.create.call_args.kwargs
        self.assertEqual(payload["input"], messages)
        self.assertEqual(payload["text"], {"format": {"type": "json_object"}})
        self.assertFalse(payload["store"])
        model.close()
        client.return_value.close.assert_called_once()

    @patch("travel_agent.openai_model.OpenAI")
    def test_invalid_or_incomplete_responses(self, client):
        model = OpenAIJsonModel("test-key")
        for state, content in [("incomplete", "{}"), ("completed", ""),
                               ("completed", "not json"), ("completed", "[]")]:
            with self.subTest(state=state, content=content):
                client.return_value.responses.create.return_value = SimpleNamespace(
                    status=state, output_text=content,
                )
                with self.assertRaises(ValueError):
                    model([])

    def test_missing_key(self):
        with self.assertRaises(ValueError):
            OpenAIJsonModel(" ")
