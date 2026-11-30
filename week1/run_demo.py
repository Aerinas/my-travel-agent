"""重放两次真实 API 运行并保存可复查记录。根目录执行 python week1/run_demo.py。"""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from time import monotonic

from dotenv import load_dotenv
from travel_agent import TravelAgent
from travel_agent.openai_model import OpenAIJsonModel
from user_tools import get_tools
from debug_ui import redact

FIRST_INPUT = "我要从上海去北京参加下午两点的会议，需要提前30分钟到，高铁优先，飞机也可以。"
FOLLOWUP = "2026年12月10日。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="docs/run-records", help="运行记录目录")
    args = parser.parse_args()
    load_dotenv(Path(__file__).with_name(".env"))
    api_key = os.getenv("OPENAI_API_KEY", "")
    model_name = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
    directory = Path(args.output)
    directory.mkdir(parents=True, exist_ok=True)
    history = []
    for number, text in enumerate((FIRST_INPUT, FOLLOWUP), 1):
        events = []
        context = {"phase": "parsing", "step": None}
        def on_event(event):
            if event["type"] == "model_start":
                context.update(phase="planning", step=event["step"])
            elif event["type"] == "model_request":
                context.update(phase=event["phase"], step=event.get("step"))
            events.append(redact({**context, **event, "index": len(events) + 1,
                                 "timestamp": datetime.now(timezone.utc).isoformat()}, api_key))
        model = OpenAIJsonModel(api_key, model=model_name, on_event=on_event)
        started = monotonic()
        record = {"execution": "live_openai_api", "model": model_name, "employee_messages": history + [text],
                  "started_at": datetime.now(timezone.utc).isoformat()}
        try:
            result = TravelAgent(model, get_tools()).run(text, history=history, on_event=on_event)
            record["result"] = asdict(result)
        except Exception as error:
            record["error"] = {"type": type(error).__name__, "message": str(error)}
        finally:
            model.close()
        record["elapsed_seconds"] = round(monotonic() - started, 2)
        record["trace"] = events
        record = redact(record, api_key)
        path = directory / ("01-missing-date.json" if number == 1 else "02-query-after-followup.json")
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if "error" in record:
            print(f"运行{number}失败，错误已脱敏保存至 {path}")
            return 1
        print(f"运行{number}: {result.status}, 工具调用{len(result.tool_calls)}次, 推荐{result.recommended_id}, {record['elapsed_seconds']}秒")
        expected = "needs_input" if number == 1 else "completed"
        if result.status != expected:
            print(f"未达到预期状态 {expected}，请检查记录。")
            return 1
        history.append(text)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
