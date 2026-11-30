"""航班查询：仅读取本地演示表。"""
import csv
import math
from datetime import datetime, timedelta
from pathlib import Path
from .base import Tool
from .train import _validate_date, _matches_location

_TABLE_PATH = Path(__file__).resolve().parents[2] / "data" / "flights.csv"
_COLUMNS = {"date", "flight_number", "origin_city", "origin_airport", "destination_city", "destination_airport",
            "departure_time", "duration_minutes", "price", "currency", "remaining_tickets"}


def search_flights(origin: str, destination: str, date: str) -> dict:
    for name, value in (("origin", origin), ("destination", destination)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} 必须是非空城市或机场名")
    _validate_date(date)
    flights = []
    with _TABLE_PATH.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or set(reader.fieldnames) != _COLUMNS or len(reader.fieldnames) != len(_COLUMNS):
            raise ValueError("航班演示表列名错误")
        for line, raw in enumerate(reader, 2):
            try:
                if None in raw or any(not isinstance(value, str) or not value.strip() for value in raw.values()):
                    raise ValueError("空字段或多余字段")
                row = {key: value.strip() for key, value in raw.items()}
                _validate_date(row["date"])
                departure = datetime.strptime(f"{row['date']} {row['departure_time']}", "%Y-%m-%d %H:%M")
                row["price"] = float(row["price"])
                row["duration_minutes"] = int(row["duration_minutes"])
                row["remaining_tickets"] = int(row["remaining_tickets"])
                if not math.isfinite(row["price"]) or row["price"] < 0 or row["currency"] != "CNY":
                    raise ValueError("票价必须为非负有限数，币种必须为CNY")
                if row["duration_minutes"] <= 0 or row["remaining_tickets"] < 0:
                    raise ValueError("时长必须为正数，余票不能为负")
                row["departure_datetime"] = departure.isoformat(timespec="minutes")
                row["arrival_datetime"] = (departure + timedelta(minutes=row["duration_minutes"])).isoformat(timespec="minutes")
                row["available"] = row["remaining_tickets"] > 0
            except ValueError as error:
                raise ValueError(f"航班演示表第 {line} 行配置错误：{error}") from error
            if row["date"] == date and _matches_location(origin.strip(), row["origin_city"], row["origin_airport"]) and _matches_location(destination.strip(), row["destination_city"], row["destination_airport"]):
                flights.append(row)
    flights.sort(key=lambda row: (row["departure_datetime"], row["flight_number"]))
    return {"is_demo": True, "source": "local_csv_demo", "notice": "全部为虚构演示数据，不支持购票。",
            "query": {"origin": origin.strip(), "destination": destination.strip(), "date": date},
            "status": "found" if flights else "no_results", "count": len(flights),
            "available_count": sum(row["available"] for row in flights), "flights": flights,
            "message": "本地演示表结果；无匹配不代表真实无航班或无票。"}


def create_flight_tool() -> Tool:
    return Tool("search_flights", "按城市或精确机场名和日期查询本地虚构航班票价、余票；包含售罄航班，无匹配不代表真实无票。",
                {"type": "object", "properties": {
                    "origin": {"type": "string", "description": "出发城市或机场，如上海"},
                    "destination": {"type": "string", "description": "目的城市或机场，如北京"},
                    "date": {"type": "string", "description": "出发日期 YYYY-MM-DD"}},
                 "required": ["origin", "destination", "date"], "additionalProperties": False}, search_flights)
