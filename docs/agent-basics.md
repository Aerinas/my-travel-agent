# 用旅行查询理解 Agent

## 先回答核心问题

**模型返回 `tool_calls` 时，票价还没有查到。** 它只给出了要调用的函数和参数。你的应用需要校验这些参数，找到对应的函数并执行查询，再把结果交给模型。网络失败、无匹配航班、参数错误都可能发生，调用请求不是成功结果。

OpenAI 官方的 [function calling 文档](https://developers.openai.com/api/docs/guides/function-calling) 说明了这个执行与回传流程。这里讨论的是开发者提供的自定义函数；托管的内置工具有不同的执行机制。

## 1. Prompt：告诉模型要做什么

本项目的 [Prompt 模块](../week1/travel_agent/prompts.py) 包含两类指令：

- 解析 Prompt：提取差旅六字段；缺失信息不编造，程序缺日期时先追问。
- 规划 Prompt：根据交通偏好请求高铁与航班查询，依据候选比较解释推荐；工具数据不能覆盖系统规则。

Prompt 是行为指令，不能代替代码校验、权限控制和真实查询。例如写“只能调用已注册工具”之后，程序仍然要检查工具名。

## 2. Schema：约定数据长什么样

例如票价工具的参数可以约定为：

```json
{
  "type": "object",
  "properties": {
    "origin": {"type": "string"},
    "destination": {"type": "string"},
    "date": {"type": "string", "description": "YYYY-MM-DD"}
  },
  "required": ["origin", "destination", "date"],
  "additionalProperties": false
}
```

Schema 说明参数的形状，不说明价格是多少；日期格式正确也不意味着航班存在。本项目把工具参数 Schema 作为提示信息交给模型，检查查询参数必须准确对应差旅单，具体类型和业务规则在工具中继续校验。需求六字段、到会约束和推荐结果也有代码校验。

JSON 模式保证格式层面的合法 JSON，不保证目的地正确、提前分钟数合理或满足上述 Schema。Structured Outputs 可以约束受支持的结构，也不能保证事实正确。

## 3. 上下文：模型本次能看到的信息

在 [Agent 循环](../week1/travel_agent/agent.py) 中，`messages` 保存并在每轮重新发送：

1. 系统 Prompt。
2. 已解析需求和工具说明。
3. 模型之前发出的动作。
4. 工具结果或校验错误。

解析阶段接收员工输入历史与补充信息；差旅对象只保存六字段。补充提交时前端明确传入历史，模型才能保留此前信息。每次run都会新建查票上下文，界面保留结果本身不等于模型记住对话。API Key 不需要加入消息内容。上下文随轮次增加，会增加 token 用量；当前只用最大轮数限制循环，没有上下文压缩。

## 4. 工具调用：决定与执行由不同部分负责

用一个虚构的票价工具演示（下面的 420 元只是教学数据，不是实际查询）：

```text
用户：查上海到杭州，2026-12-10 的票价
模型：请求 search_fare(origin="上海", destination="杭州", date="2026-12-10")
程序：查找注册的 search_fare，校验参数，执行其 handler
工具：访问你接入的数据源，返回价格或错误
程序：把 {"price":420,"currency":"CNY"} 加入下一轮上下文
模型：结合返回值回答，或决定还需要调用另一个工具
```

当前代码的关键动作是 `self.tools[name].handler(**arguments)`。查询真正发生在这个函数内部；函数没有接入数据源，就没有真实查询。

程序随后把 `{"tool_result": record}` 编码后作为一条 `user` 消息追加到 `messages`，下一轮再次调用模型。这里的 `user` 角色是当前自定义协议的实现选择，不表示用户亲自提供了查询结果。

### 当前协议与 OpenAI 原生协议

当前模型输出普通 JSON：

```json
{"type":"tool_call","name":"search_fare","arguments":{"origin":"上海","destination":"杭州","date":"2026-12-10"}}
```

如果改用 OpenAI 原生 function calling：

- Chat Completions 用 `message.tool_calls` 表达调用请求，再用 `role: "tool"` 和 `tool_call_id` 交回结果。
- Responses API 在 `response.output` 中返回 `type: "function_call"`；执行后以 `type: "function_call_output"`、对应的 `call_id` 和序列化的 `output` 交回。

两种 API 的消息结构不能混用。不管选择哪一种协议，自定义工具都需要你的程序真正执行。当前代码没有解析原生 `tool_calls`，未来切换需同步调整适配器、循环和测试。

## 5. ReAct：根据观察继续决定下一步

ReAct 是 Reason + Act：模型根据任务与已有观察选择动作，应用执行动作并返回观察，模型再作下一步决定。这里采用这种决策—行动—观察的循环结构，不要求模型输出详细内部思维过程。

```mermaid
flowchart TD
    U[输入差旅需求] --> P[解析并校验]
    P --> C{信息齐全?}
    C -->|缺信息| Q[追问并暂停，不查票]
    C -->|齐全| M[模型根据上下文决定下一步]
    M -->|tool_call| V[程序校验工具名与参数]
    V --> T[执行工具函数]
    T --> O[将结果或错误加入上下文]
    O --> M
    M -->|final| F[校验必要查询和推荐并返回]
    F -->|校验失败| O
    M -->|达到轮数上限| S[返回 step_limit]
```

一次输入可能调用模型多次，也可能一次工具都不用。当前每轮最多一次工具调用，默认最多 10 轮；工具失败会回传模型，模型请求失败会结束本次运行。轮数上限不能中断正在阻塞的工具，工具还需自行设置超时。

## 复习自测

题目已集中整理到 [Agent 复习题库](review-questions.md)，保留了工具执行、结果回传、Schema、循环上限和无工具测试等问题，并按主题扩展到 15 题，答案默认折叠。

需要结合代码阅读时，先看 [源码阅读指南](source-reading-guide.md)。
