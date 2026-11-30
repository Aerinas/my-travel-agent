import unittest
from types import SimpleNamespace
from unittest.mock import patch

from travel_agent.openai_model import OpenAIJsonModel


def response_with_messages(*texts):
    return SimpleNamespace(status="completed", output_text="".join(texts), output=[
        SimpleNamespace(type="message", role="assistant", phase=None,
                        content=[SimpleNamespace(type="output_text", text=text)]) for text in texts
    ])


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

    @patch("travel_agent.openai_model.OpenAI")
    def test_multiple_messages_execute_tool_before_premature_final(self, client):
        from travel_agent import TravelAgent
        from user_tools import get_tools
        import json

        tool_call = {"type": "tool_call", "name": "search_trains", "arguments": {
            "origin": "上海", "destination": "杭州", "date": "2026-12-10",
        }}
        final = {"type": "final", "recommended_id": "train:DEMO-G303",
                 "reason": "演示数据，接驳60分钟后按时到会。"}
        tool_call["arguments"]["destination"] = "北京"
        client.return_value.responses.create.side_effect = [
            response_with_messages(json.dumps({"departure":"上海","destination":"北京","departure_date":"2026-12-10",
                "meeting_time":"14:00","advance_minutes":30,"transport_preference":"train_only"})),
            response_with_messages(json.dumps(tool_call), json.dumps({**final, "reason": "提前回答，未查到票价"})),
            response_with_messages(json.dumps(final)),
        ]
        events = []
        result = TravelAgent(OpenAIJsonModel("test-key", on_event=events.append), get_tools()).run("查上海到杭州火车，一天")
        self.assertEqual(len(result.tool_calls), 1)
        self.assertTrue(result.tool_calls[0]["ok"])
        self.assertEqual(result.summary, final["reason"])
        self.assertEqual(client.return_value.responses.create.call_count, 3)
        selection = next(event for event in events if event["type"] == "api_message_selection")
        self.assertEqual(selection["ignored_messages"], [2])
        self.assertIn('"tool_result"', client.return_value.responses.create.call_args.kwargs["input"][-1]["content"])

    @patch("travel_agent.openai_model.OpenAI")
    def test_single_message_with_extra_json_is_rejected_with_position(self, client):
        client.return_value.responses.create.return_value = response_with_messages('{"days":1}{"days":2}')
        events = []
        model = OpenAIJsonModel("test-key", on_event=events.append)
        with self.assertRaisesRegex(ValueError, "Extra data"):
            model([])
        error = next(event for event in events if event["type"] == "api_parse_error")
        self.assertEqual(error["position"], 10)
        self.assertEqual(error["column"], 11)

    @patch("travel_agent.openai_model.OpenAI")
    def test_multiple_non_tool_messages_are_ambiguous(self, client):
        client.return_value.responses.create.return_value = response_with_messages('{"days":1}', '{"days":2}')
        with self.assertRaisesRegex(ValueError, "多条消息"):
            OpenAIJsonModel("test-key")([])
