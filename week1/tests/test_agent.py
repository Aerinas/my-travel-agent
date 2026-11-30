import unittest

from travel_agent import Tool, TravelAgent


class ScriptedModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.messages = []

    def __call__(self, messages):
        self.messages.append(messages)
        return next(self.responses)


def final(days=2):
    return {
        "type": "final",
        "itinerary": [{"day": day, "activities": ["参观景点"]} for day in range(1, days + 1)],
        "summary": "行程已生成",
        "assumptions": [],
    }


class AgentTests(unittest.TestCase):
    def test_parse_tool_observation_and_daily_result(self):
        received = []

        def search(city):
            received.append(city)
            return ["西湖"]

        model = ScriptedModel(
            {"destination": "杭州", "days": 2, "preferences": ["美食"]},
            {"type": "tool_call", "name": "search", "arguments": {"city": "杭州"}},
            final(),
        )
        tool = Tool("search", "查询景点", {"type": "object"}, search)
        result = TravelAgent(model, [tool]).run("去杭州玩两天，想吃美食")
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.request.days, 2)
        self.assertEqual(result.request.preferences, ("美食",))
        self.assertEqual(received, ["杭州"])
        self.assertEqual(result.tool_calls[0]["result"], ["西湖"])
        self.assertIn("西湖", model.messages[-1][-1]["content"])

    def test_missing_fields_do_not_trigger_followup(self):
        model = ScriptedModel({}, final(0))
        result = TravelAgent(model).run("想出去走走")
        self.assertIsNone(result.request.days)
        self.assertEqual(result.itinerary, [])
        self.assertEqual(result.status, "completed")

    def test_unknown_tool_and_failure_are_returned_to_model(self):
        def broken():
            raise RuntimeError("service unavailable")

        model = ScriptedModel(
            {"days": 2},
            {"type": "tool_call", "name": "missing", "arguments": {}},
            {"type": "tool_call", "name": "broken", "arguments": {}},
            final(),
        )
        result = TravelAgent(model, [Tool("broken", "", {}, broken)]).run("两天旅行")
        self.assertEqual([call["ok"] for call in result.tool_calls], [False, False])
        self.assertIn("service unavailable", model.messages[-1][-1]["content"])

    def test_loop_is_bounded(self):
        model = ScriptedModel({"days": 2}, {"type": "ask"}, {"type": "ask"})
        result = TravelAgent(model, max_steps=2).run("两天旅行")
        self.assertEqual(result.status, "step_limit")
        self.assertEqual(len(model.messages), 3)

    def test_invalid_final_can_be_corrected(self):
        model = ScriptedModel({"days": 2}, final(1), final(2))
        result = TravelAgent(model).run("两天旅行")
        self.assertEqual(len(result.itinerary), 2)
        self.assertIn("error", model.messages[-1][-1]["content"])

    def test_invalid_input_is_rejected(self):
        for days in (0, -1, True, 1.5, "三天"):
            with self.subTest(days=days), self.assertRaises(ValueError):
                TravelAgent(ScriptedModel({"days": days})).parse("旅行")
        with self.assertRaises(ValueError):
            TravelAgent(ScriptedModel()).parse(" ")

    def test_duplicate_tools_are_rejected(self):
        tool = Tool("same", "", {}, lambda: None)
        with self.assertRaises(ValueError):
            TravelAgent(ScriptedModel(), [tool, tool])

    def test_invalid_arguments_do_not_execute_tool(self):
        invoked = []
        tool = Tool("search", "", {}, lambda: invoked.append(True))
        model = ScriptedModel(
            {}, {"type": "tool_call", "name": "search", "arguments": []}, final(0),
        )
        result = TravelAgent(model, [tool]).run("旅行")
        self.assertEqual(invoked, [])
        self.assertFalse(result.tool_calls[0]["ok"])


if __name__ == "__main__":
    unittest.main()
