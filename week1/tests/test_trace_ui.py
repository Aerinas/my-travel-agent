import unittest

from streamlit.testing.v1 import AppTest


class TraceUITests(unittest.TestCase):
    def test_normal_groups_collapse_and_failed_tool_group_opens(self):
        app = AppTest.from_string('''
from debug_ui import render_trace
events = [
    {"type":"parsed", "phase":"parsing", "index":1, "timestamp":"2026-11-30T00:00:00Z", "request":{}},
    {"type":"model_output", "phase":"planning", "step":1, "index":2, "timestamp":"2026-11-30T00:00:01Z", "output":{}},
    {"type":"tool_result", "phase":"planning", "step":1, "index":3, "timestamp":"2026-11-30T00:00:02Z", "record":{"ok":False,"error":"查询失败"}},
    {"type":"completed", "phase":"planning", "step":2, "index":4, "timestamp":"2026-11-30T00:00:03Z"},
]
render_trace(events)
''').run()
        self.assertFalse(app.exception)
        expanders = {item.label: item for item in app.expander}
        self.assertFalse(expanders["输入解析 · 1 条记录"].proto.expanded)
        self.assertTrue(expanders["规划第 1 轮 · 2 条记录 · 1 条异常"].proto.expanded)
        self.assertTrue(expanders["03 · 规划第 1 轮 · 工具返回结果"].proto.expanded)
        self.assertFalse(expanders["规划第 2 轮 · 1 条记录"].proto.expanded)
