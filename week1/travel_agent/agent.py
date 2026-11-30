"""提取 → 缺信息返回追问 → 手写模型/工具循环 → 校验推荐。"""
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

from .models import JsonModel, TravelRequest, LABELS, validate_request
from .tools import Tool
from .prompts import AGENT_PROMPT, PARSER_PROMPT
from .recommendation import POLICY, compare, required_tools


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class AgentResult:
    request: TravelRequest
    status: str
    summary: str
    question: str = ""
    missing_fields: list[str] = field(default_factory=list)
    comparison: dict = field(default_factory=dict)
    recommended_id: str | None = None
    tool_calls: list[dict] = field(default_factory=list)


class TravelAgent:
    def __init__(self, model: JsonModel, tools: Iterable[Tool] = (), max_steps: int = 10):
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps must be a positive integer")
        self.model = model
        self.tools = {}
        for tool in tools:
            if not tool.name.strip() or tool.name in self.tools:
                raise ValueError("Tool names must be nonempty and unique")
            self.tools[tool.name] = tool
        self.max_steps = max_steps

    def _call(self, messages, on_event=None, phase="planning", step=None):
        if on_event:
            on_event({"type": "model_request", "phase": phase, "step": step,
                      "messages": [dict(message) for message in messages]})
        try:
            response = self.model([dict(message) for message in messages])
            if not isinstance(response, dict):
                raise ValueError("Model must return a decoded JSON object")
            encode(response)
        except Exception as error:
            if on_event:
                on_event({"type": "model_error", "phase": phase, "step": step,
                          "error_type": type(error).__name__, "message": str(error)})
            raise
        if on_event:
            on_event({"type": "model_output", "phase": phase, "step": step, "output": response})
        return response

    def parse(self, text: str, on_event=None, history: Iterable[str] = (), reference_date: str | None = None):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("请输入非空差旅需求或补充信息")
        turns = list(history) + [text]
        if any(not isinstance(turn, str) or not turn.strip() for turn in turns):
            raise ValueError("历史输入必须为非空字符串")
        today = reference_date or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        raw = self._call([
            {"role": "system", "content": PARSER_PROMPT},
            {"role": "user", "content": encode({"reference_date": today, "employee_messages": turns})},
        ], on_event=on_event, phase="parsing")
        return validate_request(raw)

    def run(self, text: str, on_event: Callable | None = None, history: Iterable[str] = (),
            reference_date: str | None = None) -> AgentResult:
        def emit(kind, **data):
            if on_event:
                on_event({"type": kind, **data})

        emit("parsing")
        request = self.parse(text, on_event, history, reference_date)
        emit("parsed", request=request.to_dict())
        missing = request.missing_fields()
        if missing:
            question = "请问出发日期是哪一天？请补充年月日。" if "departure_date" in missing else "请补充：" + "、".join(LABELS[name] for name in missing) + "。会议需在出发当天。"
            emit("needs_input", missing_fields=missing, question=question)
            return AgentResult(request, "needs_input", "信息未齐，尚未查询车票或机票。", question, missing)
        needed = required_tools(request)
        unavailable = [name for name in needed if name not in self.tools]
        if unavailable:
            summary = "请启用所需工具：" + "、".join(unavailable)
            emit("configuration_error", message=summary)
            return AgentResult(request, "configuration_error", summary)
        messages = [
            {"role": "system", "content": AGENT_PROMPT},
            {"role": "user", "content": encode({"request": request.to_dict(),
                "tools": [self.tools[name].specification() for name in needed], "comparison_policy": POLICY})},
        ]
        calls = []
        comparison = compare(request, calls)
        for step in range(1, self.max_steps + 1):
            emit("model_start", step=step)
            action = self._call(messages, on_event=on_event, step=step)
            messages.append({"role": "assistant", "content": encode(action)})
            if action.get("type") == "final":
                try:
                    queried = {call["name"] for call in calls if call["ok"]}
                    if set(needed) - queried:
                        raise ValueError("尚未成功查询所有必要工具：" + ", ".join(sorted(set(needed) - queried)))
                    if "recommended_id" not in action or action["recommended_id"] != comparison["best_id"]:
                        raise ValueError("recommended_id 必须等于 comparison.best_id（无可行方案时为null）")
                    if not isinstance(action.get("reason"), str) or not action["reason"].strip():
                        raise ValueError("reason 必须为非空字符串")
                    if "演示" not in action["reason"]:
                        raise ValueError("reason 必须明确注明演示数据")
                except ValueError as error:
                    emit("validation_error", step=step, error=str(error))
                    messages.append({"role": "user", "content": encode({"error": str(error), "comparison": comparison})})
                    continue
                emit("completed", step=step)
                return AgentResult(request, "completed", action["reason"], comparison=comparison,
                                   recommended_id=comparison["best_id"], tool_calls=calls)
            if action.get("type") != "tool_call":
                emit("validation_error", step=step, error="Expected type tool_call or final")
                messages.append({"role": "user", "content": encode({"error": "Expected type tool_call or final"})})
                continue
            name, arguments = action.get("name"), action.get("arguments")
            try:
                if not isinstance(name, str) or name not in needed:
                    raise ValueError("Unknown or disallowed tool")
                expected = {"origin": request.departure, "destination": request.destination, "date": request.departure_date}
                if arguments != expected:
                    raise ValueError("工具参数必须准确对应差旅单的 origin、destination、date")
                emit("tool_start", step=step, name=name, arguments=arguments)
                result = self.tools[name].handler(**arguments)
                observation = {"ok": True, "result": result}
                encode(observation)
                # 验证结果可以用于比较；异常不会被误记为查询成功。
                compare(request, calls + [{"name": name, "arguments": arguments, **observation}])
            except Exception as error:
                observation = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            record = {"name": name, "arguments": arguments, **observation}
            calls.append(record)
            comparison = compare(request, calls)
            emit("tool_result", step=step, record=record)
            emit("comparison", step=step, comparison=comparison)
            messages.append({"role": "user", "content": encode({"tool_result": record, "comparison": comparison})})
        emit("step_limit")
        return AgentResult(request, "step_limit", "达到循环上限，尚未完成推荐。", comparison=comparison, tool_calls=calls)
