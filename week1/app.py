import json
import os
from dataclasses import asdict
from pathlib import Path
from time import monotonic

import streamlit as st
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError

from travel_agent import TravelAgent
from travel_agent.openai_model import OpenAIJsonModel
from user_tools import get_tools


load_dotenv(Path(__file__).with_name(".env"))
st.set_page_config(page_title="旅行 Agent 测试台", page_icon="🧭", layout="wide")
st.title("🧭 旅行 Agent 测试台")
st.caption("输入旅行需求，检查解析字段、工具执行过程与按天生成的行程。")

with st.sidebar:
    st.header("运行配置")
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    st.success("已读取 API Key") if api_key else st.warning("请在本地 .env 中设置 OPENAI_API_KEY")
    model_name = st.text_input("OpenAI 模型", value=os.getenv("OPENAI_MODEL") or "gpt-4.1-mini")
    max_steps = st.number_input("最大循环轮数", min_value=1, max_value=30, value=10)
    try:
        default_timeout = max(5, min(300, int(os.getenv("OPENAI_TIMEOUT", "60"))))
    except ValueError:
        default_timeout = 60
    timeout = st.number_input("单次 API 超时（秒）", min_value=5, max_value=300, value=default_timeout)
    tools = get_tools()
    selected = st.multiselect("启用工具", options=[tool.name for tool in tools], default=[tool.name for tool in tools])
    if not tools:
        st.info("尚未注册工具，可先测试解析与行程生成。")
    if "search_trains" in selected:
        st.info("火车工具读取本地配置表，车次、票价和余票均为虚构演示数据。")
    st.caption("每次点击运行均发起独立请求，并产生 API 用量。")
    if st.button("清空结果"):
        st.session_state.pop("result", None)
        st.session_state.pop("elapsed", None)

with st.form("travel_request"):
    text = st.text_area("旅行需求", value="从上海去杭州玩三天，两个人，总预算3000元，喜欢美食和自然风景。", height=120)
    submitted = st.form_submit_button("运行 Agent", type="primary", disabled=not api_key)

if submitted:
    st.session_state.pop("result", None)
    st.session_state.pop("elapsed", None)
    if not text.strip() or not model_name.strip():
        st.error("请输入旅行需求和模型名称。")
    else:
        started = monotonic()
        model = None
        with st.status("正在解析需求…", expanded=True) as status:
            def on_event(event):
                kind = event["type"]
                if kind == "parsed":
                    st.write("输入解析完成")
                    st.json(event["request"])
                elif kind == "model_start":
                    status.update(label=f"第 {event['step']} 轮：正在生成下一步…")
                elif kind == "tool_start":
                    status.update(label=f"正在调用工具：{event['name']}")
                    st.write({"tool": event["name"], "arguments": event["arguments"]})
                elif kind == "tool_result":
                    st.json(event["record"])
                elif kind == "validation_error":
                    st.warning(f"第 {event['step']} 轮输出无效，正在修正：{event['error']}")

            try:
                model = OpenAIJsonModel(api_key=api_key, model=model_name, timeout=float(timeout))
                agent = TravelAgent(model, [tool for tool in tools if tool.name in selected], int(max_steps))
                result = agent.run(text, on_event=on_event)
                st.session_state.result = asdict(result)
                st.session_state.elapsed = round(monotonic() - started, 2)
                status.update(
                    label="运行完成" if result.status == "completed" else "达到循环上限",
                    state="complete" if result.status == "completed" else "error", expanded=False,
                )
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
                st.error(message)
            finally:
                if model is not None:
                    model.close()

if "result" in st.session_state:
    result = st.session_state.result
    a, b, c = st.columns(3)
    a.metric("状态", "已完成" if result["status"] == "completed" else "达到上限")
    b.metric("工具调用", len(result["tool_calls"]))
    c.metric("耗时（秒）", st.session_state.elapsed)
    plan_tab, request_tab, tools_tab = st.tabs(["每日行程", "解析结果", "工具调用记录"])
    with plan_tab:
        st.write(result["summary"])
        for day in result["itinerary"]:
            with st.container(border=True):
                st.subheader(f"第 {day['day']} 天")
                for activity in day["activities"]:
                    st.write(f"• {activity}")
        if result["assumptions"]:
            st.info("假设与限制：\n\n" + "\n\n".join(result["assumptions"]))
    with request_tab:
        st.json(result["request"])
    with tools_tab:
        if not result["tool_calls"]:
            st.caption("本次运行没有调用工具。")
        for index, call in enumerate(result["tool_calls"], 1):
            with st.expander(f"{index}. {call['name']} · {'成功' if call['ok'] else '失败'}"):
                st.json(call)
    st.download_button(
        "下载完整结果 JSON", json.dumps(result, ensure_ascii=False, indent=2),
        file_name="travel-result.json", mime="application/json",
    )
