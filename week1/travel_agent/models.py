from dataclasses import asdict, dataclass
from typing import Any, Protocol


class JsonModel(Protocol):
    def __call__(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        """Call a model and return its decoded JSON object."""
        ...


@dataclass(frozen=True)
class TravelRequest:
    original_input: str
    destination: str | None
    days: int | None
    departure: str | None
    start_date: str | None
    travelers: int | None
    budget: float | None
    currency: str | None
    preferences: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_request(raw: dict[str, Any], text: str) -> TravelRequest:
    values: dict[str, Any] = {"original_input": text}
    for field in ("destination", "departure", "start_date", "currency"):
        value = raw.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{field} must be a nonempty string or null")
        values[field] = value.strip() if isinstance(value, str) else None
    for field in ("days", "travelers"):
        value = raw.get(field)
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError(f"{field} must be a positive integer or null")
        values[field] = value
    budget = raw.get("budget")
    if budget is not None:
        import math

        if type(budget) not in (int, float) or not math.isfinite(budget) or budget < 0:
            raise ValueError("budget must be a finite nonnegative number or null")
    values["budget"] = budget
    preferences = raw.get("preferences", [])
    if not isinstance(preferences, list) or any(
        not isinstance(item, str) or not item.strip() for item in preferences
    ):
        raise ValueError("preferences must be a list of nonempty strings")
    values["preferences"] = tuple(item.strip() for item in preferences)
    return TravelRequest(**values)
