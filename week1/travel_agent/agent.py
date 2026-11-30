import json
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .models import JsonModel, TravelRequest, validate_request
from .tools import Tool
from .prompts import AGENT_PROMPT, PARSER_PROMPT


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class AgentResult:
    request: TravelRequest
    status: str
    itinerary: list[dict[str, Any]]
    summary: str
    assumptions: list[str]
    tool_calls: list[dict[str, Any]]


class TravelAgent:
    def __init__(self, model: JsonModel, tools: Iterable[Tool] = (), max_steps: int = 10):
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps must be a positive integer")
        self.model = model
        self.tools: dict[str, Tool] = {}
        for tool in tools:
            if not tool.name.strip() or tool.name in self.tools:
                raise ValueError("Tool names must be nonempty and unique")
            self.tools[tool.name] = tool
        self.max_steps = max_steps

    def _call(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        response = self.model([dict(message) for message in messages])
        if not isinstance(response, dict):
            raise ValueError("Model must return a decoded JSON object")
        encode(response)
        return response

    def parse(self, text: str) -> TravelRequest:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Travel input must be a nonempty string")
        raw = self._call([
            {"role": "system", "content": PARSER_PROMPT},
            {"role": "user", "content": text},
        ])
        return validate_request(raw, text)

    def run(self, text: str, on_event: Callable[[dict[str, Any]], None] | None = None) -> AgentResult:
        def emit(kind: str, **data: Any) -> None:
            if on_event is not None:
                on_event({"type": kind, **data})

        emit("parsing")
        request = self.parse(text)
        emit("parsed", request=request.to_dict())
        messages = [
            {"role": "system", "content": AGENT_PROMPT},
            {"role": "user", "content": encode({
                "request": request.to_dict(),
                "tools": [tool.specification() for tool in self.tools.values()],
            })},
        ]
        calls: list[dict[str, Any]] = []
        for step in range(1, self.max_steps + 1):
            emit("model_start", step=step)
            action = self._call(messages)
            messages.append({"role": "assistant", "content": encode(action)})
            if action.get("type") == "final":
                try:
                    result = self._finish(request, action, calls)
                except ValueError as error:
                    emit("validation_error", step=step, error=str(error))
                    messages.append({"role": "user", "content": encode({"error": str(error)})})
                    continue
                emit("completed", step=step)
                return result
            if action.get("type") != "tool_call":
                emit("validation_error", step=step, error="Expected type tool_call or final")
                messages.append({"role": "user", "content": encode({
                    "error": "Expected type tool_call or final; do not ask questions",
                })})
                continue
            name, arguments = action.get("name"), action.get("arguments")
            try:
                if not isinstance(name, str) or name not in self.tools:
                    raise ValueError("Unknown tool")
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be an object")
                emit("tool_start", step=step, name=name, arguments=arguments)
                result = self.tools[name].handler(**arguments)
                observation = {"ok": True, "result": result}
                encode(observation)
            except Exception as error:
                observation = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            record = {"name": name, "arguments": arguments, **observation}
            calls.append(record)
            emit("tool_result", step=step, record=record)
            messages.append({"role": "user", "content": encode({"tool_result": record})})
        emit("step_limit")
        return AgentResult(request, "step_limit", [], "达到循环上限，尚未生成完整行程。", [], calls)

    @staticmethod
    def _finish(request: TravelRequest, action: dict[str, Any], calls: list[dict[str, Any]]) -> AgentResult:
        itinerary = action.get("itinerary")
        if not isinstance(itinerary, list) or len(itinerary) != (request.days or 0):
            raise ValueError("itinerary length must equal days, or 0 if days is unknown")
        for day, item in enumerate(itinerary, 1):
            if not isinstance(item, dict) or type(item.get("day")) is not int or item["day"] != day:
                raise ValueError("itinerary days must be sequential integers starting at 1")
            activities = item.get("activities")
            if not isinstance(activities, list) or not activities or any(
                not isinstance(activity, str) or not activity.strip() for activity in activities
            ):
                raise ValueError("Each day requires a nonempty list of activity strings")
        summary, assumptions = action.get("summary"), action.get("assumptions")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("summary must be a nonempty string")
        if not isinstance(assumptions, list) or any(not isinstance(item, str) for item in assumptions):
            raise ValueError("assumptions must be a list of strings")
        return AgentResult(request, "completed", itinerary, summary, assumptions, calls)
