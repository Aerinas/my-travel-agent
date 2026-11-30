"""从固定本地 CSV 查询虚构火车数据，不访问真实票务服务。"""

import csv
import math
import re
from datetime import date as calendar_date, datetime, timedelta
from pathlib import Path
from typing import Any

from .base import Tool


_TABLE_PATH = Path(__file__).resolve().parents[2] / "data" / "trains.csv"
_COLUMNS = {
    "date", "train_number", "origin_city", "origin_station", "destination_city",
    "destination_station", "departure_time", "arrival_time", "duration_minutes",
    "seat_type", "price", "currency", "remaining_tickets",
}


def _validate_date(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("date 必须使用 YYYY-MM-DD 格式，例如 2026-12-10")
    try:
        calendar_date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("date 必须是有效的日历日期") from error


def _read_trains() -> list[dict[str, Any]]:
    trains = []
    with _TABLE_PATH.open(encoding="utf-8-sig", newline="") as table:
        reader = csv.DictReader(table)
        if reader.fieldnames is None or set(reader.fieldnames) != _COLUMNS or len(reader.fieldnames) != len(_COLUMNS):
            raise ValueError("火车演示表的列名与预期不符，请检查 CSV 表头")
        for line, raw in enumerate(reader, 2):
            try:
                if None in raw or any(not isinstance(value, str) or not value.strip() for value in raw.values()):
                    raise ValueError("存在空字段或多余字段")
                row: dict[str, Any] = {key: value.strip() for key, value in raw.items()}
                _validate_date(row["date"])
                for field in ("departure_time", "arrival_time"):
                    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", row[field]):
                        raise ValueError(f"{field} 必须为 HH:MM")
                row["price"] = float(row["price"])
                row["remaining_tickets"] = int(row["remaining_tickets"])
                row["duration_minutes"] = int(row["duration_minutes"])
                if not math.isfinite(row["price"]) or row["price"] < 0:
                    raise ValueError("票价必须为有限的非负数")
                if row["remaining_tickets"] < 0 or row["duration_minutes"] <= 0:
                    raise ValueError("余票不能为负数，时长必须大于 0")
                if row["currency"] != "CNY":
                    raise ValueError("演示比较只支持CNY")
                departure = datetime.fromisoformat(f"{row['date']}T{row['departure_time']}")
                arrival = departure + timedelta(minutes=row["duration_minutes"])
                if arrival.strftime("%H:%M") != row["arrival_time"]:
                    raise ValueError("到达时间与出发时间、时长不一致")
                row["departure_datetime"] = departure.isoformat(timespec="minutes")
                row["arrival_datetime"] = arrival.isoformat(timespec="minutes")
                row["available"] = row["remaining_tickets"] > 0
                trains.append(row)
            except ValueError as error:
                raise ValueError(f"火车演示表第 {line} 行配置错误：{error}") from error
    return trains


def _matches_location(query: str, city: str, station: str) -> bool:
    return query.removesuffix("市") == city or query.removesuffix("站") == station


def search_trains(origin: str, destination: str, date: str) -> dict[str, Any]:
    """按城市或精确车站名、出发日期筛选；返回包含售罄车次的演示结果。"""
    for name, value in (("origin", origin), ("destination", destination)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} 必须是非空城市名或车站名")
    _validate_date(date)
    origin, destination = origin.strip(), destination.strip()
    matches = [
        train for train in _read_trains()
        if train["date"] == date
        and _matches_location(origin, train["origin_city"], train["origin_station"])
        and _matches_location(destination, train["destination_city"], train["destination_station"])
    ]
    matches.sort(key=lambda train: (train["departure_time"], train["train_number"]))
    return {
        "is_demo": True,
        "source": "local_csv_demo",
        "notice": "全部为虚构演示数据，不代表真实车次、票价或余票，不支持购票。",
        "query": {"origin": origin, "destination": destination, "date": date},
        "status": "found" if matches else "no_results",
        "count": len(matches),
        "available_count": sum(train["available"] for train in matches),
        "trains": matches,
        "message": "已返回本地表匹配车次（包含售罄车次）。" if matches else "本地演示表无匹配数据，不代表真实线路无车或无票。",
    }


def create_train_tool() -> Tool:
    """把火车查询函数与给模型看的描述、参数 Schema 组装在一起。"""
    return Tool(
        name="search_trains",
        description=(
            "从本地配置表查询虚构火车车次、票价和余票，支持城市名或精确车站名。"
            "用户要求查询火车且提供明确出发地、目的地、YYYY-MM-DD 日期时使用。"
            "日期或地点缺失时不编造参数；所有输出必须注明是演示数据。"
            "无匹配仅表示本地表未配置，不代表真实无车。返回结果包含售罄车次。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "出发城市或车站，例如上海、上海虹桥"},
                "destination": {"type": "string", "description": "到达城市或车站，例如杭州、杭州东"},
                "date": {"type": "string", "description": "出发日期，必须为 YYYY-MM-DD，例如 2026-12-10"},
            },
            "required": ["origin", "destination", "date"],
            "additionalProperties": False,
        },
        handler=search_trains,
    )
