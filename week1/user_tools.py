"""统一注册工具；具体实现和 Schema 放在 travel_agent.tools 包中。"""

from travel_agent import Tool
from travel_agent.tools.train import create_train_tool
from travel_agent.tools.flight import create_flight_tool


def get_tools() -> list[Tool]:
    return [create_train_tool(), create_flight_tool()]
