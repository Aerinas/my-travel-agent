import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import streamlit as st
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError

from travel_agent import TravelAgent
from travel_agent.openai_model import OpenAIJsonModel
from user_tools import get_tools
from debug_ui import event_label, redact, render_event, render_trace


load_dotenv(Path(__file__).with_name(".env"))
st.set_page_config(page_title="差旅 Agent 测试台", page_icon="🧭", layout="wide")
st.title("🧭 差旅 Agent 测试台")
st.caption("提取六字段，缺日期先追问，补齐后比较高铁与航班。会议约定在出发当天，时间均为北京时间。")

# 版本切换时清理不兼容的旧旅游结果。
if st.session_state.get("schema_version") != "business-trip-v1":
    for key in ("result", "trace", "parsed_request", "last_error", "elapsed", "employee_messages", "runs", "pending"):
        st.session_state.pop(key, None)
    st.session_state["schema_version"] = "business-trip-v1"

with st.sidebar:
    st.header("运行配置")
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key:
        st.success("已读取 API Key")
    else:
        st.warning("请在本地 .env 中设置 OPENAI_API_KEY")
    model_name = st.text_input(
        "OpenAI 模型", value=os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        help="负责理解需求和决定下一步的模型。初始值来自 OPENAI_MODEL，可在这里修改。",
    )
    max_steps = st.number_input(
        "最大循环轮数", min_value=1, max_value=30, value=10,
        help="限制解析之后的模型决策次数。工具调用、最终回答或无效输出均占一轮；不含解析调用。",
    )
    try:
        default_timeout = max(5, min(300, int(os.getenv("OPENAI_TIMEOUT", "60"))))
    except ValueError:
        default_timeout = 60
    timeout = st.number_input(
        "单次 API 超时（秒）", min_value=5, max_value=300, value=default_timeout,
        help="OpenAI 单次网络请求的超时配置，不是整个 Agent 的总时长；SDK 最多自动重试一次。",
    )
    tools = get_tools()
    selected = st.multiselect(
        "启用工具", options=[tool.name for tool in tools], default=[tool.name for tool in tools],
        help="未限定单一方式时需启用高铁和航班两个工具，以便完整比较。",
    )
    if not tools:
        st.info("尚未注册工具。请先注册高铁和航班查询工具。")
    if selected:
        st.info("工具读取本地表，所有票价、车次、航班及余票均为虚构演示数据。到会接驳假设：高铁60分钟、航班90分钟。")
    st.caption("点击运行或提交补充信息会调用 API，产生用量；补充信息会与之前的员工原话一起解析。")
    if st.button("清空结果"):
        st.session_state.pop("result", None)
        st.session_state.pop("elapsed", None)
        st.session_state.pop("trace", None)
        st.session_state.pop("parsed_request", None)
        st.session_state.pop("last_error", None)
        st.session_state.pop("employee_messages", None)
        st.session_state.pop("runs", None)
        st.session_state.pop("pending", None)

pending = st.session_state.get("pending", False)
if pending:
    st.info(st.session_state.get("result", {}).get("question", "请补充缺失信息"))
    with st.expander("此前的员工输入"):
        for message in st.session_state.get("employee_messages", []):
            st.write(message)

with st.form("travel_request"):
    text = st.text_area(
        "补充信息" if pending else "员工原话",
        value="" if pending else "我要从上海去北京参加下午两点的会议，需要提前30分钟到，高铁优先，飞机也可以。",
        height=120, key="supplement_" + str(len(st.session_state.get("employee_messages", []))) if pending else "initial_input",
    )
    st.caption("演示：先运行不含日期的默认原话，再补充“2026年12月10日”。该日期匹配上海→北京的双工具演示表。")
    submitted = st.form_submit_button("提交补充并继续" if pending else "运行 Agent", type="primary", disabled=not api_key)

if submitted:
    history = st.session_state.get("employee_messages", []) if pending else []
    if not pending:
        st.session_state["runs"] = []
        st.session_state["employee_messages"] = []
    st.session_state.pop("result", None)
    st.session_state.pop("elapsed", None)
    st.session_state["trace"] = []
    st.session_state.pop("parsed_request", None)
    st.session_state.pop("last_error", None)
    if not text.strip() or not model_name.strip():
        st.error("请输入差旅需求或补充信息，以及模型名称。")
    else:
        started = monotonic()
        model = None
        with st.status("正在解析需求…", expanded=True) as status:
            context = {"phase": "parsing", "step": None}

            def on_event(event):
                kind = event["type"]
                if kind == "model_start":
                    context.update(phase="planning", step=event["step"])
                elif kind == "model_request":
                    context.update(phase=event["phase"], step=event.get("step"))
                record = redact({**context, **event,
                                 "index": len(st.session_state["trace"]) + 1,
                                 "timestamp": datetime.now(timezone.utc).isoformat()}, api_key)
                st.session_state["trace"].append(record)
                with st.expander(event_label(record)):
                    render_event(record)
                if kind == "parsed":
                    st.session_state["parsed_request"] = record["request"]
                    st.write("输入解析完成")
                elif kind == "model_start":
                    status.update(label=f"第 {event['step']} 轮：正在生成下一步…")
                elif kind == "tool_start":
                    status.update(label=f"正在调用工具：{event['name']}")
                elif kind == "validation_error":
                    st.warning(f"第 {event['step']} 轮输出无效，正在修正：{record['error']}")

            try:
                on_event({"type": "run_config", "model": model_name, "max_steps": int(max_steps),
                          "timeout": float(timeout), "enabled_tools": selected})
                model = OpenAIJsonModel(api_key=api_key, model=model_name, timeout=float(timeout), on_event=on_event)
                agent = TravelAgent(model, [tool for tool in tools if tool.name in selected], int(max_steps))
                result = agent.run(text, on_event=on_event, history=history)
                st.session_state.result = redact(asdict(result), api_key)
                st.session_state.elapsed = round(monotonic() - started, 2)
                st.session_state["employee_messages"] = history + [text]
                st.session_state["pending"] = result.status == "needs_input"
                st.session_state.setdefault("runs", []).append({
                    "employee_messages": redact(history + [text], api_key),
                    "result": st.session_state.result, "trace": list(st.session_state["trace"]),
                    "elapsed_seconds": st.session_state.elapsed,
                })
                labels = {"completed": "运行完成", "needs_input": "等待补充信息", "configuration_error": "工具配置不完整", "step_limit": "达到循环上限"}
                status.update(label=labels[result.status],
                              state="complete" if result.status in ("completed", "needs_input") else "error", expanded=False)
                st.rerun()
            except Exception as error:
                status.update(label="运行失败", state="error")
                if isinstance(error, AuthenticationError):
                    message = "API Key 验证失败，请检查本地配置。"
                elif isinstance(error, RateLimitError):
                    message = "API 请求受限，请检查账户额度或稍后重试。"
                elif isinstance(error, APITimeoutError):
                    message = "API 请求超时，请稍后重试或调整超时设置。"
                elif isinstance(error, APIConnectionError):
                    message = "无法连接 OpenAI API，请检查网络连接。"
                elif isinstance(error, APIStatusError):
                    message = f"OpenAI API 返回 HTTP {error.status_code}，请检查模型权限和账户状态。"
                elif isinstance(error, ValueError):
                    message = str(error)
                else:
                    message = f"运行失败（{type(error).__name__}），请检查模型及工具实现。"
                message = redact(message, api_key)
                st.session_state["last_error"] = message
                on_event({"type": "run_error", "error_type": type(error).__name__, "message": message})
            finally:
                if model is not None:
                    model.close()

if st.session_state.get("last_error"):
    st.error(st.session_state["last_error"])

if "result" not in st.session_state and "parsed_request" in st.session_state:
    st.subheader("解析结果（后续规划未完成）")
    st.json(st.session_state["parsed_request"])

if "result" in st.session_state:
    result = st.session_state.result
    a, b, c = st.columns(3)
    labels = {"completed": "已完成", "needs_input": "待补充", "configuration_error": "配置错误", "step_limit": "达到上限"}
    a.metric("状态", labels[result["status"]])
    b.metric("工具调用", len(result["tool_calls"]))
    c.metric("耗时（秒）", st.session_state.elapsed)
    plan_tab, request_tab, tools_tab = st.tabs(["候选比较与推荐", "六字段解析", "工具调用记录"])
    with plan_tab:
        st.write(result["summary"])
        comparison = result["comparison"]
        if comparison:
            st.write("最晚到会时间：", comparison["arrival_deadline"])
            st.write("推荐候选：", result["recommended_id"] or "暂无推荐／无可行方案")
            st.dataframe(comparison["candidates"], hide_index=True, width="stretch")
            st.info("演示接驳假设：高铁到站后60分钟、航班落地后90分钟到会。会议在出发当天。请自行保证出发前到站、安检和登乘的准备时间。")
    with request_tab:
        st.json(result["request"])
    with tools_tab:
        if not result["tool_calls"]:
            st.caption("本次运行没有调用工具。")
        for index, call in enumerate(result["tool_calls"], 1):
            with st.expander(f"{index}. {call['name']} · {'成功' if call['ok'] else '失败'}"):
                st.json(call)
    st.download_button("下载本次结果 JSON", json.dumps(result, ensure_ascii=False, indent=2),
                       file_name="trip-result.json", mime="application/json")

if st.session_state.get("runs"):
    with st.expander("本次会话运行记录（包含缺日期与补齐后的结果）"):
        for number, run in enumerate(st.session_state["runs"], 1):
            with st.expander(f"运行 {number} · {run['result']['status']}"):
                st.json(run["result"])
    st.download_button("下载会话全部运行记录", json.dumps(st.session_state["runs"], ensure_ascii=False, indent=2),
                       file_name="trip-session-runs.json", mime="application/json")

if st.session_state.get("trace"):
    render_trace(st.session_state["trace"])
