"""在这里注册你自己准备的工具，重启应用后生效。"""

from travel_agent import Tool


def get_tools() -> list[Tool]:
    # 示例接入方式（替换为你的真实函数）：
    # return [Tool(
    #     name="search_attractions",
    #     description="查询城市景点",
    #     parameters={
    #         "type": "object",
    #         "properties": {"city": {"type": "string"}},
    #         "required": ["city"],
    #     },
    #     handler=search_attractions,
    # )]
    return []
