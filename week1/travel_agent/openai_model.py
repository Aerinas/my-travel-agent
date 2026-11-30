"""OpenAI Responses API adapter for the agent's JSON message protocol."""

import json
from typing import Any, Callable

from openai import OpenAI


class OpenAIJsonModel:
    def __init__(self, api_key: str, model: str = "gpt-4.1-mini", timeout: float = 60,
                 on_event: Callable[[dict[str, Any]], None] | None = None):
        if not api_key.strip():
            raise ValueError("请设置 OPENAI_API_KEY。")
        if not model.strip() or timeout <= 0:
            raise ValueError("模型不能为空，超时必须大于 0。")
        self.model = model.strip()
        self.on_event = on_event
        self.client = OpenAI(
            api_key=api_key.strip(), base_url="https://api.openai.com/v1",
            timeout=timeout, max_retries=1,
        )

    def __call__(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        if self.on_event is not None:
            self.on_event({"type": "api_request", "model": self.model,
                           "text_format": {"type": "json_object"},
                           "max_output_tokens": 4096, "store": False})
        response = self.client.responses.create(
            model=self.model,
            input=messages,
            text={"format": {"type": "json_object"}},
            max_output_tokens=4096,
            store=False,
        )
        # output_text aggregates all output messages. Keep message boundaries so
        # a tool request is executed before considering any premature final text.
        messages = []
        for item in getattr(response, "output", []) or []:
            if item.type == "message":
                messages.append({
                    "role": getattr(item, "role", "assistant"),
                    "phase": getattr(item, "phase", None),
                    "text": "".join(part.text for part in item.content if part.type == "output_text"),
                    "refusals": [part.refusal for part in item.content if part.type == "refusal"],
                })
        if not messages and response.output_text:
            messages = [{"role": "assistant", "phase": None, "text": response.output_text, "refusals": []}]
        usage = getattr(response, "usage", None)
        if self.on_event is not None:
            self.on_event({
                "type": "api_response", "response_id": getattr(response, "id", None),
                "model": getattr(response, "model", self.model), "status": response.status,
                "incomplete_details": (
                    response.incomplete_details.model_dump(mode="json")
                    if getattr(response, "incomplete_details", None) is not None else None
                ),
                "usage": usage.model_dump(mode="json") if usage is not None else None,
                "messages": messages, "aggregated_output_text": response.output_text,
            })
        if response.status != "completed":
            raise ValueError("模型响应未完成，请缩短旅行需求或更换模型后重试。")
        if not messages or not messages[0]["text"]:
            raise ValueError("模型未返回文本，可能拒绝了本次请求。")
        try:
            result = json.loads(messages[0]["text"])
        except json.JSONDecodeError as error:
            details = {"type": "api_parse_error", "message": error.msg,
                       "line": error.lineno, "column": error.colno, "position": error.pos}
            if self.on_event is not None:
                self.on_event(details)
            raise ValueError(f"模型返回的 JSON 无法解析：{error.msg}（第 {error.lineno} 行，第 {error.colno} 列）。") from error
        if not isinstance(result, dict):
            raise ValueError("模型必须返回 JSON 对象。")
        if len(messages) > 1:
            if result.get("type") != "tool_call":
                raise ValueError("模型一次返回了多条消息，无法确定唯一动作。请查看交互日志。")
            if self.on_event is not None:
                self.on_event({
                    "type": "api_message_selection", "selected_message": 1,
                    "ignored_messages": list(range(2, len(messages) + 1)),
                    "reason": "先执行首条工具请求；其余提前生成的回答没有看到工具结果，不用于完成本轮。",
                })
        return result

    def close(self) -> None:
        self.client.close()
