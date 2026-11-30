# Travel Agent 源码阅读指南

目标：从点击“运行 Agent”开始，追踪自然语言如何变成结构化需求、工具调用和按天行程。这份指南对应当前仓库实现。

先读本指南第 1–4 节，理解主流程；再跟着第 5 节读测试里的完整例子。遇到概念问题回看 [Agent 基础](agent-basics.md)，以后用 [复习题库](review-questions.md) 自测。

## 1. 文件地图与推荐顺序

| 顺序 | 源码 | 读什么 | 读完应理解什么 |
| --- | --- | --- | --- |
| 1 | [prompts.py](../week1/travel_agent/prompts.py) | `PARSER_PROMPT`、`AGENT_PROMPT` | 模型分别负责提取需求和决定下一步 |
| 2 | [models.py](../week1/travel_agent/models.py) | `TravelRequest`、`validate_request()`、`JsonModel` | 输入如何保存、如何校验、模型接口是什么 |
| 3 | [tools/base.py](../week1/travel_agent/tools/base.py) | `Tool`、`specification()` | 工具说明和真正执行的函数如何分开 |
| 4 | [agent.py](../week1/travel_agent/agent.py) | `parse()` → `run()` → `_finish()` | 完整控制流、上下文与停止条件 |
| 5 | [test_agent.py](../week1/tests/test_agent.py) | `ScriptedModel` 与第一个测试 | 不调用 API 也能走完一次工具循环 |
| 6 | [openai_model.py](../week1/travel_agent/openai_model.py) | `OpenAIJsonModel.__call__()` | 怎样把模型接口接到真实 API |
| 7 | [app.py](../week1/app.py) | `submitted` 分支、`on_event()`、结果展示 | 页面怎样驱动 Agent 并显示进度 |
| 8 | [user_tools.py](../week1/user_tools.py) | `get_tools()` | 哪些工具被注册并开放给 Agent |

当前注册了一个本地 CSV 火车查询演示工具。继续阅读 [tools/train.py](../week1/travel_agent/tools/train.py) 和 [火车工具说明](train-tool-demo.md)，可以看到“工具函数怎样真正读取配置表”。它不查询真实票务服务。

工具包把通用定义放在 `base.py`，业务执行函数、描述和参数 Schema 放在 `train.py`；后者通过 `create_train_tool()` 返回完整的工具定义。`user_tools.py` 只负责统一组装工具列表。包的 `__init__.py` 导出 Tool，因此原有 `from travel_agent import Tool` 和 `from travel_agent.tools import Tool` 都能继续使用。

第一次阅读可以先略过页面布局与网络 SDK 的细节，把注意力放在 `messages`、`action`、`record` 这三个变量上。

## 2. 一张执行图

```mermaid
flowchart TD
    UI[app.py：用户提交需求] --> NEW[创建模型适配器与 TravelAgent]
    NEW --> RUN[run 调用 parse]
    RUN --> PARSE[解析 Prompt + 原始输入 → 模型]
    PARSE --> VALIDATE[validate_request → TravelRequest]
    VALIDATE --> CONTEXT[创建规划 messages]
    CONTEXT --> CALL[调用模型 → action]
    CALL --> TYPE{action.type}
    TYPE -->|tool_call| TOOL[检查工具名与参数对象，执行 handler]
    TOOL --> OBS[生成成功结果或错误 record]
    OBS --> APPEND[追加 tool_result 到 messages]
    APPEND --> LIMIT{还有轮数吗}
    LIMIT -->|有| CALL
    LIMIT -->|没有| STOP[返回 step_limit]
    TYPE -->|final| CHECK[_finish 校验行程]
    CHECK -->|通过| DONE[返回 AgentResult]
    CHECK -->|不通过| ERR[将校验错误加入 messages]
    TYPE -->|其他类型| ERR
    ERR --> LIMIT
    DONE --> VIEW[页面保存与展示结果]
    STOP --> VIEW
```

图中的模型调用和工具函数都可能抛出异常。工具执行区域的异常会被包装成观察结果；模型请求异常没有被 Agent 循环捕获，会交给页面处理。

## 3. 输入与输出长什么样

### 输入：字符串 → 字典 → TravelRequest

测试句：

> 从上海去杭州玩三天，两个人，总预算3000元，喜欢美食和自然风景。

`parse()` 把解析 Prompt 和这句话交给模型，得到 Python 字典。下面是便于理解的预期结构，实际响应可能在偏好措辞或货币表达上不同：

```json
{
  "destination": "杭州",
  "days": 3,
  "departure": "上海",
  "start_date": null,
  "travelers": 2,
  "budget": 3000,
  "currency": "CNY",
  "preferences": ["美食", "自然风景"]
}
```

然后读 [validate_request()](../week1/travel_agent/models.py)：

- 字符串字段非空则去掉首尾空格；缺失字段保留 `None`。
- `days` 和 `travelers` 必须是正整数；代码使用 `type(value) is int`，也排除了 Python 中属于 int 子类的布尔值。
- `budget` 必须是有限的非负数。
- `preferences` 由字符串列表转成 tuple。
- 原始输入由程序写入 `original_input`，不依赖模型返回原文。

最后构造 `TravelRequest`。注意：dataclass 和类型注解组织数据，真正的运行时校验发生在显式写出的条件判断中。这里不校验实际日期是否合法，也不替模型判断杭州是否真是用户想去的目的地。

### 输出：AgentResult

读 [AgentResult](../week1/travel_agent/agent.py)，把字段分成三组：

| 字段 | 用途 |
| --- | --- |
| `request` | 保留解析后的需求，便于检查模型是否理解正确 |
| `status`、`itinerary`、`summary`、`assumptions` | 返回运行状态、每日安排、说明和假设 |
| `tool_calls` | 保存工具调用记录，供调试与界面展示 |

这里的 `tool_calls` 是应用自己保存的记录列表，不是 OpenAI SDK 的原生工具调用对象。每条记录可能是成功执行的结果，也可能是未知工具或参数错误的记录。

`completed` 表示通过当前代码的完成校验，不保证所有事实经过真实查询；`step_limit` 表示循环轮数耗尽，当前实现返回空行程。模型请求异常则直接抛出，不会生成第三种 AgentResult 状态。

## 4. 精读 Agent：沿六个位置往下看

### A. 构造函数：先注册能力

`TravelAgent.__init__()` 接收模型、工具列表和轮数上限，把工具整理为按名字索引的字典：

```python
self.tools[tool.name] = tool
```

这一步没有调用模型，也没有执行工具。空名字或重复名字会报错。默认不传工具也能运行。

### B. _call：统一模型入口

`_call(messages)` 调用 `self.model(...)`，要求返回已解码的 Python dict，并检查能否编码为 JSON。它不负责网络细节，也不负责字段业务校验。

`JsonModel` 是可调用对象的接口约定，因此真实适配器和测试中的 `ScriptedModel` 都能传入。调用前只复制了每条消息字典；目前消息内容是字符串，这足够让测试模型保存已发送消息的快照。

### C. parse：先理解需求

`parse()` 检查输入非空，构造两条消息，调用一次模型，再进入 `validate_request()`。解析阶段没有工具调用循环；字段无效会直接抛错。

`run()` 内部会调用 `parse()`，所以正常运行只调用 `run(text)` 即可，不需要提前再解析一次。

### D. run：建立规划上下文

解析通过后，新建 `messages`：系统规划 Prompt，加上结构化需求和工具说明。解析阶段的完整对话不会原样带入，需求对象中的 `original_input` 会保留用户原文。

每一轮都把这份不断增长的列表交给模型，并把新返回的 `action` 作为 assistant 消息追加进去。

| 变量 | 内容 | 生命周期 |
| --- | --- | --- |
| `messages` | 模型输入、历史动作、工具观察和校验错误 | 单次 run 内持续增长，每轮发送 |
| `action` | 本轮模型返回的 dict | 每轮更新 |
| `record` | 一次工具调用的名称、参数、结果或错误 | 保存到 calls，也加入 messages |
| `calls` | 本次运行累计的工具调用记录 | 最终进入 AgentResult |

### E. tool_call：谁真正执行工具

找到下面这一行，理解这正是模型决策转成程序执行的位置：

```python
result = self.tools[name].handler(**arguments)
```

例如 `arguments = {"city": "杭州"}`，`**arguments` 就是按关键字调用 `handler(city="杭州")`。`Tool` 中的 description 和 parameters 提供给模型；handler 只留在应用里执行。

程序先检查工具已注册、arguments 是 dict；当前不会按 parameters 执行完整 JSON Schema 校验。具体参数类型、业务规则、外部网络超时要由工具实现负责。

成功或失败都会形成 record，随后执行：

```python
messages.append({"role": "user", "content": encode({"tool_result": record})})
```

**只有下一次调用模型时，这份工具结果才进入模型输入。** `calls.append(record)` 本身只是保存记录。当前用 user 消息回传，是自定义 JSON 协议的选择；没有使用原生 function calling 消息。

### F. final：程序判断是否可以结束

模型返回 `type: "final"` 时，`_finish()` 要求：

- 行程长度等于已知天数；天数未知时长度为 0。
- 每天从 1 开始连续编号，每天至少一个非空活动字符串。
- summary 是非空字符串，assumptions 是字符串列表。

校验通过才返回结果；否则把错误放进上下文继续修正。当前校验不验证景点开放时间、活动是否可行、真实预算是否超标，也不强制 assumptions 非空。

循环最多执行 `max_steps` 轮，解析阶段的模型调用不计入。一次工具调用占一轮，一次无效输出也占一轮；不要把轮数理解成天数。

## 5. 跟着测试完整走一遍

打开 [test_agent.py](../week1/tests/test_agent.py)，读 `test_parse_tool_observation_and_daily_result()`。它预设了三个响应：

```text
第 1 次模型调用：返回 destination=杭州、days=2 的解析字典
第 2 次模型调用：返回 tool_call，请求 search(city="杭州")
第 3 次模型调用：返回两天的 final 行程
```

程序在第二、第三次模型调用之间执行本地 `search()`，返回测试数据 `["西湖"]`。测试里的几个断言分别证明：

1. `received == ["杭州"]`：函数确实被执行，而且收到了参数。
2. `result.tool_calls[0]["result"] == ["西湖"]`：结果进入了应用记录。
3. `"西湖" in model.messages[-1][-1]["content"]`：下一次模型调用确实收到工具观察。

这是阅读“调用请求—执行—回传”最直接的入口。固定响应仅用来验证控制流，不代表真实模型每次都会这样回答，也没有实际查询景点或票价。

可以只运行这个测试，不需要 API Key。从项目根目录执行：

```bash
cd week1
../.venv/bin/python -m unittest tests.test_agent.AgentTests.test_parse_tool_observation_and_daily_result -v
```

## 6. 再读 API 适配器和页面

### OpenAIJsonModel：让统一接口真正访问 API

读 [openai_model.py](../week1/travel_agent/openai_model.py) 时，关注三件事：把 messages 交给 `responses.create()`；读取 `output_text`；用 `json.loads()` 转回 dict。

当前请求使用 JSON 模式，未传入 API 原生 tools 参数。模型依据 Prompt 和消息中的工具说明返回自定义动作。响应未完成、文本为空、JSON 不合法或不是对象时会抛出 ValueError。SDK 最多自动重试一次，应用没有额外的模型请求重试循环。

### app.py：配置 → 提交 → 回调 → 保存 → 展示

按以下顺序查找：

1. `load_dotenv(...)`、`os.getenv(...)`：读取配置；环境变量优先于本地文件。
2. `get_tools()`、侧栏筛选：决定哪些工具传入本次 Agent。
3. `if submitted`：创建模型适配器与 Agent，调用 `run()`。
4. `on_event(event)`：实时展示解析结果、模型轮次、工具参数与结果。
5. `asdict(result)` 和 `st.session_state`：将结果保存给后续页面重绘使用。
6. 最后的 tabs：展示行程、输入字段和工具记录，提供 JSON 下载。

这里的“实时进度”是同步函数中的事件回调，不是模型 token 流式输出。`on_event` 用于界面展示，模型依赖的是 messages 中的内容；只显示事件不会自动把内容交回模型。

页面保留结果也不代表模型获得长期记忆。再次点击运行时，Agent 会重新解析、新建上下文。模型异常由页面分类显示，并在 finally 里关闭模型客户端。

## 7. 想改行为时，从哪里动手

| 目标 | 首先查看 | 同时留意 |
| --- | --- | --- |
| 修改解析规则或行程措辞 | [prompts.py](../week1/travel_agent/prompts.py) | Prompt 改动不能代替代码校验 |
| 新增需求字段 | [models.py](../week1/travel_agent/models.py) | 同步解析 Prompt、校验、展示和测试 |
| 添加自己的查询工具 | 参考 [tools/train.py](../week1/travel_agent/tools/train.py)，在工具包中新建模块，再在 [user_tools.py](../week1/user_tools.py) 注册 | 描述、参数结构、函数签名应一致，返回值需可 JSON 序列化 |
| 修改停止条件或错误处理 | [agent.py](../week1/travel_agent/agent.py) | 对应修改循环与异常测试 |
| 修改模型或超时 | [app.py](../week1/app.py)、[openai_model.py](../week1/travel_agent/openai_model.py) | 侧栏和环境变量都会影响配置 |
| 排查界面提交问题 | [test_app.py](../week1/tests/test_app.py) | 页面重绘不能无意触发新请求 |
| 排查 SDK 响应处理 | [test_openai_model.py](../week1/tests/test_openai_model.py) | 模拟测试不验证账户权限与真实网络 |

原生 function calling、完整工具参数校验、多轮追问、跨次记忆和真实查询工具，当前均未实现。阅读时先确认现有控制流，再决定要扩展哪一层。
