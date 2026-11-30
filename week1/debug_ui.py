"""Display observable model/tool interactions without credentials."""

import json
import re
from typing import Any

import streamlit as st


EVENT_NAMES = {
    "needs_input": "等待补充信息", "comparison": "到会约束与候选比较", "configuration_error": "工具配置不完整",
    "run_config": "运行参数", "parsing": "开始解析", "parsed": "需求解析结果",
    "model_start": "开始模型决策", "model_request": "发送给模型的完整上下文",
    "api_request": "API 请求参数", "api_response": "API 返回的可见消息", "model_output": "选定的 JSON 对象",
    "api_parse_error": "JSON 解析错误位置", "api_message_selection": "多消息处理",
    "model_error": "模型调用失败", "tool_start": "执行工具与参数",
    "tool_result": "工具返回结果", "validation_error": "输出校验失败",
    "completed": "完成", "step_limit": "达到轮数上限", "run_error": "运行异常",
}


def redact(value: Any, api_key: str) -> Any:
    if isinstance(value, str):
        if api_key:
            value = value.replace(api_key, "[REDACTED]")
        value = re.sub(r"sk-[A-Za-z0-9_.*-]+", "[REDACTED]", value)
        return re.sub(r"(?i)Bearer\s+\S+", "Bearer [REDACTED]", value)
    if isinstance(value, dict):
        return {key: redact(item, api_key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, api_key) for item in value]
    return value


def event_label(event: dict) -> str:
    stage = "输入解析" if event.get("phase") in ("parsing", None) else f"规划第 {event.get('step')} 轮"
    return f"{event['index']:02d} · {stage} · {EVENT_NAMES.get(event['type'], event['type'])}"


def is_error_event(event: dict) -> bool:
    return (
        event["type"] in {"api_parse_error", "model_error", "run_error", "validation_error", "step_limit", "configuration_error"}
        or (event["type"] == "tool_result" and event.get("record", {}).get("ok") is False)
        or (event["type"] == "api_response" and event.get("status") != "completed")
    )


def render_event(event: dict) -> None:
    st.caption(f"{event['timestamp']} · UTC")
    if event["type"] == "model_request":
        for number, message in enumerate(event["messages"], 1):
            st.caption(f"消息 {number} · {message['role']}")
            st.code(message["content"], language="text")
    elif event["type"] == "api_response":
        st.json({key: value for key, value in event.items() if key not in ("messages", "aggregated_output_text")}, expanded=False)
        for number, message in enumerate(event["messages"], 1):
            st.caption(f"返回消息 {number} · {message['role']} · {message.get('phase') or '未标注 phase'}")
            st.code(message["text"], language="json")
            if message["refusals"]:
                st.json({"refusals": message["refusals"]})
        with st.expander("SDK 聚合原文（排查消息拼接时展开）"):
            st.code(event["aggregated_output_text"], language="text")
    else:
        st.json(event)


def render_trace(events: list[dict]) -> None:
    st.subheader("模型交互日志")
    st.caption("按解析阶段和规划轮次分组，点击展开查看具体记录；异常默认展开。API Key 已隐藏，日志可能包含旅行信息。")
    groups: dict[str, list[dict]] = {}
    for event in events:
        stage = "输入解析" if event.get("phase") in ("parsing", None) else f"规划第 {event.get('step')} 轮"
        groups.setdefault(stage, []).append(event)
    for stage, group in groups.items():
        error_count = sum(is_error_event(event) for event in group)
        suffix = f" · {error_count} 条异常" if error_count else ""
        with st.expander(f"{stage} · {len(group)} 条记录{suffix}", expanded=bool(error_count)):
            for event in group:
                with st.expander(event_label(event), expanded=is_error_event(event)):
                    render_event(event)
    st.download_button("下载交互日志 JSON", json.dumps(events, ensure_ascii=False, indent=2),
                       file_name="agent-interactions.json", mime="application/json")
