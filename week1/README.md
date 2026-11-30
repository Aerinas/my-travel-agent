# 旅行 Agent：输入解析与工具循环

Python 3.10+，使用 Streamlit 测试界面和 OpenAI Python SDK。已接入 OpenAI Responses API，外部工具由你准备。

## 启动界面

从项目根目录执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r week1/requirements.txt
cp week1/.env.example week1/.env
```

在本地 `.env` 填入 `OPENAI_API_KEY`，然后运行：

```bash
.venv/bin/python -m streamlit run week1/app.py --server.address 127.0.0.1
```

打开 http://localhost:8501 。如果通过 VS Code 连接远程环境，在 Ports 面板转发 8501 端口。
已有环境变量优先于 `.env`，不需要重复填写 Key。Key 只在服务端读取，不展示或写入结果。`.env` 已加入忽略规则。

默认模型 `gpt-4.1-mini`，可在侧栏修改为账户可用且支持 Responses API / JSON 模式的模型。
侧栏还可以设置每次 API 调用超时、循环轮数和启用的工具。一次运行会调用多次 API，产生实际用量；SDK 最多自动重试一次。

界面实时显示解析、模型运行轮次及工具结果。完成后可查看每日行程、完整字段和工具记录，支持下载 JSON；修改侧栏不会重新调用模型，只有点击运行才会请求。

在 [user_tools.py](./user_tools.py) 的 `get_tools()` 中注册你的工具。当前已注册本地 CSV 火车查询演示工具，数据全部虚构。配置表、测试输入和调用流程见 [火车工具说明](../docs/train-tool-demo.md)。可在侧栏关闭工具以验证无工具行程。

工具代码集中在 [travel_agent/tools/](./travel_agent/tools/)：`base.py` 定义通用 Tool，`train.py` 保存火车函数、Schema 和 `create_train_tool()` 工厂。`user_tools.py` 只负责调用工厂并返回注册列表。演示数据继续放在 [data/trains.csv](./data/trains.csv)，与执行代码分开。

OpenAI 适配器使用 [Responses API 的 JSON 模式](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)，以兼容当前动态工具参数协议；它保证 JSON 格式，字段语义仍由应用校验。请求设置 `store=False`。目前不是 OpenAI 原生 function calling，工具选择由模型输出的 JSON 驱动。

流程：自然语言 → 模型解析需求 → 校验字段 → 模型选择工具 → 执行工具并回传结果 → 继续循环 → 输出按天组织的行程。

- 天数为正整数，例如“三天两晚”解析为 3 天；不做小时级调度。
- 缺失字段保留为 `None`，不向用户追问。天数缺失时不生成每日安排，返回说明。
- 工具由你自己提供；未注册的工具无法执行。
- 每轮最多执行一次工具调用，默认最多 10 轮（不含首次输入解析）。
- 工具异常会回传模型；无效行程也会要求模型修正，均计入轮数。达到上限返回 `step_limit`，不冒充完成。
- 模型调用或解析字段失败直接抛出异常，供调用端处理。

## 接入

在本目录运行 Python，导入 `TravelAgent` 和 `Tool`：

```python
from travel_agent import Tool, TravelAgent

# 由你的模型 SDK 适配器实现：接收 role/content 消息列表，返回已解码的 JSON dict。
# 模型需要支持 system/user/assistant 消息；提示词要求其输出 JSON。
def model(messages):
    ...  # 调用你的模型，并将响应 JSON 解析成 dict 后 return

# 由你实现工具函数，返回可 JSON 序列化的数据。
def search_attractions(city: str):
    ...

tools = [
    Tool(
        name="search_attractions",
        description="查询指定城市的景点信息",
        parameters={
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
            "additionalProperties": False,
        },
        handler=search_attractions,
    ),
]

agent = TravelAgent(model=model, tools=tools, max_steps=10)
request = agent.parse("从上海去杭州玩三天，两个人，总预算3000元，喜欢美食")
print(request.to_dict())

# run 内部会自行解析，不需要事先调用 parse。
result = agent.run("从上海去杭州玩三天，两个人，总预算3000元，喜欢美食")
print(result.status, result.itinerary, result.assumptions)
```

上述函数体是接入位置，需要替换为你的实现。工具参数描述会提供给模型；当前校验参数必须为对象，具体参数校验由工具函数负责，不提供完整 JSON Schema 校验。工具适配器也应自行配置网络超时；轮数上限不能中断阻塞的模型或工具调用。

结果含解析后的需求、完成状态、每日安排、说明、假设和工具调用记录。调用记录保留工具返回数据，请由应用决定如何展示和保存。

## 验证

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```

自动测试使用脚本化模型、模拟 SDK 和 Streamlit AppTest，不调用付费 API。覆盖输入校验、工具回传、异常处理、循环上限、行程天数、API 响应处理及界面提交与结果展示。
