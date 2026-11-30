"""OpenAI Responses API adapter for the agent's JSON message protocol."""

import json
from typing import Any

from openai import OpenAI


class OpenAIJsonModel:
    def __init__(self, api_key: str, model: str = "gpt-4.1-mini", timeout: float = 60):
        if not api_key.strip():
            raise ValueError("请设置 OPENAI_API_KEY。")
        if not model.strip() or timeout <= 0:
            raise ValueError("模型不能为空，超时必须大于 0。")
        self.model = model.strip()
        self.client = OpenAI(
            api_key=api_key.strip(), base_url="https://api.openai.com/v1",
            timeout=timeout, max_retries=1,
        )

    def __call__(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        response = self.client.responses.create(
            model=self.model,
            input=messages,
            text={"format": {"type": "json_object"}},
            max_output_tokens=4096,
            store=False,
        )
        if response.status != "completed":
            raise ValueError("模型响应未完成，请缩短旅行需求或更换模型后重试。")
        if not response.output_text:
            raise ValueError("模型未返回文本，可能拒绝了本次请求。")
        try:
            result = json.loads(response.output_text)
        except json.JSONDecodeError as error:
            raise ValueError("模型返回的 JSON 无法解析。") from error
        if not isinstance(result, dict):
            raise ValueError("模型必须返回 JSON 对象。")
        return result

    def close(self) -> None:
        self.client.close()
