# 差旅 Agent 源码阅读指南

目标：看懂员工原话如何成为六字段、如何暂停追问，以及工具结果如何进入下一轮。先读下面的主流程，再对照[两次真实运行记录](run-records/README.md)。

## 1. 阅读顺序

1. [prompts.py](../week1/travel_agent/prompts.py)：`PARSER_PROMPT`提取六字段，`AGENT_PROMPT`要求查票和解释推荐。
2. [models.py](../week1/travel_agent/models.py)：`TravelRequest`六字段；`validate_request`校验日期、时间、整数与枚举；`missing_fields`决定是否需要补充。
3. [tools/base.py](../week1/travel_agent/tools/base.py)：`Tool`将模型可读的说明和本地执行函数分开。
4. [tools/train.py](../week1/travel_agent/tools/train.py)、[tools/flight.py](../week1/travel_agent/tools/flight.py)：读取各自CSV、验证数据、按城市/站点和日期筛选。
5. [recommendation.py](../week1/travel_agent/recommendation.py)：到会截止时间、接驳假设、候选可行性、确定性排序。
6. [agent.py](../week1/travel_agent/agent.py)：`parse` → 缺字段暂停 → 手写循环 → final校验。
7. [openai_model.py](../week1/travel_agent/openai_model.py)：把messages发送到API，保留输出消息边界，解析JSON。
8. [app.py](../week1/app.py)：两次输入、会话状态、错误展示和下载；[debug_ui.py](../week1/debug_ui.py)：脱敏与折叠日志。
9. [test_agent.py](../week1/tests/test_agent.py)：`test_followup_retains_history_and_tool_results_reach_next_round`证明工具结果进入下次请求。

注册入口是[user_tools.py](../week1/user_tools.py)，配置数据放在[data/](../week1/data/)。执行代码与数据分开，新增工具时独立模块并在入口注册。

## 2. 主流程

```mermaid
flowchart TD
    U[员工原话或补充输入] --> P[原话历史 + 当前输入 + 提取Prompt]
    P --> V[六字段校验]
    V --> M{缺必填信息?}
    M -->|是| Q[返回needs_input和追问，工具调用为0]
    Q --> U
    M -->|否| C[按偏好检查必要工具已启用]
    C --> L[模型读取messages，返回动作]
    L -->|tool_call| T[校验查询参数，Python执行handler]
    T --> O[tool_result + Python计算的comparison]
    O --> A[追加user消息到messages]
    A --> L
    L -->|final| F[必要查询与推荐ID校验]
    F -->|通过| R[返回推荐和候选比较]
    F -->|失败| E[错误追加到messages，继续修正]
    E --> L
    L -->|轮数耗尽| S[step_limit，不冒充完成]
```

解析或API异常交给调用端；工具异常变成`ok:false`的观察，模型可以重试。轮数上限不等于超时，阻塞工具需要自行设置超时。

## 3. 两种上下文，不要混淆

**跨提交的提取历史**：前端保存`employee_messages`。第一次说完整需求但没日期，第二次只补日期，`run(..., history=[原话])`会把两条一起交给提取器。模型不会自行记住上一次请求。

**单次查票循环的messages**：建立系统Prompt、六字段和工具说明，每轮继续追加模型动作与工具观察。这份完整列表每次都重新发送。

```text
system：查票与推荐规则
user：request六字段 + tools说明 + comparison_policy
assistant：请求search_trains
user：tool_result高铁结果 + comparison
assistant：请求search_flights
user：tool_result航班结果 + comparison
assistant：final推荐
```

解析历史不会直接作为查票循环的原话重放；查票使用经过校验的六字段。前端`runs`和`trace`只是记录，只有程序明确加入messages的信息才会进入模型。

## 4. 看懂三个关键动作

模型返回`tool_call`后先保存它：

```python
messages.append({"role": "assistant", "content": encode(action)})
```

此时票还没查。接着Python真正执行：

```python
result = self.tools[name].handler(**arguments)
```

最后形成观察，送入下一轮：

```python
messages.append({"role": "user", "content": encode({
    "tool_result": record,
    "comparison": comparison,
})})
```

`calls.append(record)`只保存结果。`messages.append(...)`加上下轮`self._call(messages)`，才完成结果回传。handler只读取表格，不调用模型。

当前是自定义JSON协议，使用user角色承载工具观察，并非原生function calling。Schema展示参数结构，Python还会检查查询值必须准确对应差旅单，禁止模型偷偷换日期或线路。

## 5. 推荐为什么可信一些

时间计算由Python完成：最晚到会=会议时间−提前分钟数；预计到会=完整到达日期时间+接驳时间。先排除无票、迟到，再比较偏好、价格和到会时间。

模型不能仅返回final就结束：必要查询必须都成功，recommended_id必须与comparison.best_id相同，解释必须标明演示数据。否则错误进入上下文，继续修正。说明文字仍由模型生成，候选表与计算以程序为准，不等于真实票务核验。

状态包括：`needs_input`（等员工补充）、`configuration_error`（缺必要工具）、`completed`（查询和输出通过校验）、`step_limit`（循环耗尽）。无匹配可以完成，但推荐为null，不会虚构有票方案。

## 6. 结合测试阅读

从项目根目录：

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```

[test_agent.py](../week1/tests/test_agent.py)的脚本化模型记录每次收到的messages，断言高铁结果确实进入航班请求的上下文、航班结果进入最终请求。它证明控制流，不证明真实模型会遵循Prompt。

[test_app.py](../week1/tests/test_app.py)通过真实Agent和脚本化模型操作两次表单，验证追问、补充、两次记录保留，以及页面重绘不重复请求。

[run_demo.py](../week1/run_demo.py)调用真实API；[run-records/](run-records/)保留真实输出和完整可见交互。前端也可以展开“规划第2轮 → 发送给模型的完整上下文”核对tool_result。
