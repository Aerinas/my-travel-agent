"""差旅单的六个字段；对模型提取结果做本地校验。"""
from dataclasses import asdict, dataclass
from datetime import date, time
import re
from typing import Any, Protocol

PREFERENCES = frozenset({"any", "train_preferred", "flight_preferred", "train_only", "flight_only"})
FIELDS = ("departure", "destination", "departure_date", "meeting_time", "advance_minutes", "transport_preference")
LABELS = dict(zip(FIELDS, ("出发地", "目的地", "出发日期", "会议时间", "提前到会分钟数", "交通偏好")))

class JsonModel(Protocol):
    def __call__(self, messages: list[dict[str, str]]) -> dict[str, Any]: ...

@dataclass(frozen=True)
class TravelRequest:
    departure: str | None = None
    destination: str | None = None
    departure_date: str | None = None
    meeting_time: str | None = None
    advance_minutes: int | None = None
    transport_preference: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def missing_fields(self) -> list[str]:
        # 先问日期；交通偏好缺省表示未指定，比较两种方式，不替员工推断偏好。
        required = ("departure_date", "departure", "destination", "meeting_time", "advance_minutes")
        return [field for field in required if getattr(self, field) is None]


def validate_request(raw: dict[str, Any], text: str = "") -> TravelRequest:
    if set(raw) != set(FIELDS):
        raise ValueError("提取结果必须恰好包含六个约定字段")
    values = dict(raw)
    for field in ("departure", "destination", "departure_date", "meeting_time", "transport_preference"):
        value = values[field]
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} 必须是非空字符串或 null")
            values[field] = value.strip()
    if values["departure_date"] is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", values["departure_date"]):
            raise ValueError("departure_date 必须是 YYYY-MM-DD 或 null")
        date.fromisoformat(values["departure_date"])
    if values["meeting_time"] is not None:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", values["meeting_time"]):
            raise ValueError("meeting_time 必须是 HH:MM 或 null")
        time.fromisoformat(values["meeting_time"])
    minutes = values["advance_minutes"]
    if minutes is not None and (type(minutes) is not int or not 0 <= minutes <= 1440):
        raise ValueError("advance_minutes 必须是 0 到 1440 的整数或 null")
    pref = values["transport_preference"]
    if pref is not None and pref not in PREFERENCES:
        raise ValueError("transport_preference 不是支持的偏好值")
    return TravelRequest(**values)
