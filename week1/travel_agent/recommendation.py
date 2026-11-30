"""用 Python 计算到会约束和排序，不把时间计算交给模型。"""
from datetime import datetime, timedelta
from .models import TravelRequest

# 演示假设：下车/下机至会议地点的总用时，非真实导航结果。
TRANSFER_MINUTES = {"train": 60, "flight": 90}
POLICY = {
    "timezone": "Asia/Shanghai", "meeting_same_day": True,
    "transfer_minutes": TRANSFER_MINUTES,
    "ranking": "有票且按时到会 → 交通偏好 → 票价 → 到会时间 → 候选ID",
    "notice": "接驳为演示假设；不包含出发前到站/机场、安检与登乘准备，请自行保证赶上出发。",
}


def required_tools(request: TravelRequest) -> list[str]:
    if request.transport_preference == "train_only":
        return ["search_trains"]
    if request.transport_preference == "flight_only":
        return ["search_flights"]
    return ["search_trains", "search_flights"]


def compare(request: TravelRequest, calls: list[dict]) -> dict:
    meeting = datetime.fromisoformat(f"{request.departure_date}T{request.meeting_time}")
    deadline = meeting - timedelta(minutes=request.advance_minutes)
    candidates = {}
    for call in calls:
        if not call["ok"]:
            continue
        mode, rows, number_key = ("train", "trains", "train_number") if call["name"] == "search_trains" else ("flight", "flights", "flight_number")
        # 同一工具重试时以最后一次成功查询为准。
        candidates = {key: value for key, value in candidates.items() if value["mode"] != mode}
        for row in call["result"][rows]:
            arrival = datetime.fromisoformat(row["arrival_datetime"])
            venue = arrival + timedelta(minutes=TRANSFER_MINUTES[mode])
            reasons = []
            if not row["available"]:
                reasons.append("已售罄")
            if venue > deadline:
                reasons.append("加接驳后超过最晚到会时间")
            candidate = {
                "id": f"{mode}:{row[number_key]}", "mode": mode,
                "departure_datetime": row["departure_datetime"], "arrival_datetime": row["arrival_datetime"],
                "venue_arrival": venue.isoformat(timespec="minutes"),
                "transfer_minutes": TRANSFER_MINUTES[mode],
                "price": row["price"], "currency": row["currency"], "remaining_tickets": row["remaining_tickets"],
                "feasible": not reasons, "exclusions": reasons, "is_demo": True,
            }
            candidates[candidate["id"]] = candidate
    preferred = {"train_preferred": "train", "flight_preferred": "flight"}.get(request.transport_preference)
    def rank(item):
        return (bool(preferred and item["mode"] != preferred), item["price"], item["venue_arrival"], item["id"])
    feasible = sorted((item for item in candidates.values() if item["feasible"]), key=rank)
    return {
        "meeting_datetime": meeting.isoformat(timespec="minutes"),
        "arrival_deadline": deadline.isoformat(timespec="minutes"),
        "candidates": list(candidates.values()), "best_id": feasible[0]["id"] if feasible else None,
        "policy": POLICY, "is_demo": True,
    }
