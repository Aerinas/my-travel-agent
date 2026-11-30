import json
import unittest
from travel_agent import Tool, TravelAgent
from travel_agent.models import TravelRequest, validate_request
from travel_agent.recommendation import compare
from user_tools import get_tools

BASE = {"departure": "上海", "destination": "北京", "departure_date": "2026-12-10",
        "meeting_time": "14:00", "advance_minutes": 30, "transport_preference": "train_preferred"}

def call(name, **arguments):
    return {"type": "tool_call", "name": name, "arguments": arguments or {
        "origin": "上海", "destination": "北京", "date": "2026-12-10"}}

def final(candidate="train:DEMO-G303"):
    return {"type": "final", "recommended_id": candidate, "reason": "演示数据：按接驳假设，高铁优先且能准时到会。"}

class ScriptedModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.messages = []
    def __call__(self, messages):
        self.messages.append(messages)
        return next(self.responses)

class AgentTests(unittest.TestCase):
    def test_missing_date_waits_without_any_tool_or_planning_call(self):
        model = ScriptedModel({**BASE, "departure_date": None})
        result = TravelAgent(model, get_tools()).run("原话没日期")
        self.assertEqual(result.status, "needs_input")
        self.assertEqual(result.tool_calls, [])
        self.assertIn("出发日期", result.question)
        self.assertEqual(len(model.messages), 1)

    def test_followup_retains_history_and_tool_results_reach_next_round(self):
        model = ScriptedModel(BASE, call("search_trains"), call("search_flights"), final())
        result = TravelAgent(model, get_tools()).run("2026年12月10日", history=["上海到北京，下午两点开会提前30分钟，高铁优先飞机也可"])
        self.assertEqual(result.status, "completed")
        self.assertEqual(len(result.request.to_dict()), 6)
        self.assertEqual(result.recommended_id, "train:DEMO-G303")
        self.assertEqual(len(result.tool_calls), 2)
        extracted = json.loads(model.messages[0][1]["content"])
        self.assertEqual(len(extracted["employee_messages"]), 2)
        observation = json.loads(model.messages[2][-1]["content"])
        self.assertEqual(observation["tool_result"]["name"], "search_trains")
        self.assertIn("DEMO-G303", json.dumps(observation))
        self.assertIn('"flights"', model.messages[3][-1]["content"])

    def test_arrival_deadline_equality_soldout_late_and_overnight(self):
        result = TravelAgent(ScriptedModel(BASE, call("search_trains"), call("search_flights"), final()), get_tools()).run("测试")
        rows = {row["id"]: row for row in result.comparison["candidates"]}
        self.assertEqual(result.comparison["arrival_deadline"], "2026-12-10T13:30")
        self.assertTrue(rows["train:DEMO-G303"]["feasible"])
        self.assertFalse(rows["train:DEMO-G305"]["feasible"])
        self.assertIn("已售罄", rows["train:DEMO-G307"]["exclusions"])
        self.assertEqual(rows["flight:DEMO-MU507"]["arrival_datetime"], "2026-12-11T01:30")
        self.assertFalse(rows["flight:DEMO-MU507"]["feasible"])

    def test_preference_does_not_override_feasibility(self):
        req = TravelRequest(**{**BASE, "meeting_time": "12:00", "advance_minutes": 0})
        calls = [{"name": tool.name, "ok": True, "result": tool.handler("上海", "北京", "2026-12-10")} for tool in get_tools()]
        self.assertEqual(compare(req, calls)["best_id"], "flight:DEMO-MU501")

    def test_hard_preference_queries_one_mode(self):
        model = ScriptedModel({**BASE, "transport_preference": "train_only"}, call("search_trains"), final())
        result = TravelAgent(model, get_tools()).run("只坐高铁")
        self.assertEqual(len(result.tool_calls), 1)
        self.assertEqual(result.status, "completed")

    def test_premature_final_and_fabricated_recommendation_are_rejected(self):
        model = ScriptedModel(BASE, final(), call("search_trains"), call("search_flights"), final("train:DEMO-G305"), final())
        events = []
        result = TravelAgent(model, get_tools()).run("测试", on_event=events.append)
        self.assertEqual(result.status, "completed")
        self.assertEqual(len([event for event in events if event["type"] == "validation_error"]), 2)

    def test_query_arguments_cannot_change_route_or_date(self):
        model = ScriptedModel(BASE, call("search_trains", origin="上海", destination="北京", date="2026-12-11"))
        result = TravelAgent(model, get_tools(), max_steps=1).run("测试")
        self.assertEqual(result.status, "step_limit")
        self.assertFalse(result.tool_calls[0]["ok"])

    def test_tool_error_is_an_observation_and_may_be_retried(self):
        tools = get_tools()
        count = []
        original = tools[0]
        def flaky(**kwargs):
            count.append(True)
            if len(count) == 1:
                raise RuntimeError("查询失败")
            return original.handler(**kwargs)
        tools[0] = Tool(original.name, original.description, original.parameters, flaky)
        model = ScriptedModel(BASE, call("search_trains"), call("search_trains"), call("search_flights"), final())
        result = TravelAgent(model, tools).run("测试")
        self.assertFalse(result.tool_calls[0]["ok"])
        self.assertIn("查询失败", model.messages[2][-1]["content"])
        self.assertEqual(result.status, "completed")

    def test_no_results_is_not_tool_error_and_has_no_recommendation(self):
        raw = {**BASE, "departure_date": "2026-12-20"}
        args = {"origin": "上海", "destination": "北京", "date": "2026-12-20"}
        result = TravelAgent(ScriptedModel(raw, call("search_trains", **args), call("search_flights", **args), final(None)), get_tools()).run("测试")
        self.assertEqual(result.status, "completed")
        self.assertIsNone(result.recommended_id)
        self.assertTrue(all(call["ok"] for call in result.tool_calls))

    def test_missing_other_fields_and_unavailable_tools(self):
        result = TravelAgent(ScriptedModel({**BASE, "advance_minutes": None}), get_tools()).run("未指定提前时间")
        self.assertEqual(result.status, "needs_input")
        self.assertIn("提前到会分钟数", result.question)
        result = TravelAgent(ScriptedModel(BASE), get_tools()[:1]).run("测试")
        self.assertEqual(result.status, "configuration_error")
        self.assertEqual(result.tool_calls, [])

    def test_schema_validation(self):
        for field, value in [("departure_date", "明天"), ("departure_date", "2026-02-30"),
                             ("meeting_time", "25:00"), ("advance_minutes", True),
                             ("advance_minutes", -1), ("transport_preference", "高铁")]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_request({**BASE, field: value})
        with self.assertRaises(ValueError):
            validate_request({"departure": "上海"})
        with self.assertRaises(ValueError):
            TravelAgent(ScriptedModel()).run(" ")
        self.assertEqual(validate_request({**BASE, "advance_minutes": 0}).advance_minutes, 0)
        tool = get_tools()[0]
        with self.assertRaises(ValueError):
            TravelAgent(ScriptedModel(), [tool, tool])
