# Agent 复习题库

这份题库供以后回看，不需要现在作答。题目对应当前项目实现；每组答案默认折叠。

建议顺序：[概念复习](agent-basics.md) → [源码阅读指南](source-reading-guide.md) → 自测。第一次只回答概念，第二次在源码中找到依据。

## 一、Prompt 与 Schema

- [ ] **Q1.** Prompt 中写了“只能使用已注册工具”，程序是否还需要检查工具名？为什么？
- [ ] **Q2.** 模型返回合法 JSON，是否就保证 `advance_minutes` 是非负整数？项目在哪里检查？
- [ ] **Q3.** 工具参数符合 Schema，是否意味着目标日期有票、返回价格正确？

<details>
<summary>展开 Q1–Q3 的参考答案</summary>

1. 需要。Prompt 用来指导模型，程序负责约束实际执行。本项目在调用 handler 前检查工具是否存在。
2. 不保证。JSON 只约束格式，`{"advance_minutes":"半小时"}` 也合法；`validate_request()` 检查类型和取值。注意类型注解本身不会自动进行运行时校验。
3. 不意味着。Schema 约束结构，真实余票、价格和日期可用性取决于查询结果及业务校验。当前工具参数 Schema 只是发送给模型的说明，程序没有完整的 JSON Schema 校验器。

源码：[Prompt](../week1/travel_agent/prompts.py)、[输入校验](../week1/travel_agent/models.py)、[工具分发](../week1/travel_agent/agent.py)。

</details>

## 二、上下文与记忆

- [ ] **Q4.** 工具已查到票价，但程序没有把结果放进下一轮上下文，模型能据此回答吗？为什么？
- [ ] **Q5.** `messages` 和 `calls` 分别保存什么？哪个列表会发送给模型？
- [ ] **Q6.** 页面刷新后还能看到上次结果，是否意味着下一次运行的模型记得上次对话？

<details>
<summary>展开 Q4–Q6 的参考答案</summary>

4. 不能。工具的局部变量不会自动变成模型输入；程序必须明确把结果发送给模型。
5. `messages` 保存模型上下文；`calls` 保存工具调用记录，供最终结果和界面展示。程序把单次 `record` 包装为 `tool_result`，追加到 `messages` 后才在下一轮发送。
6. 不意味着。页面结果由 `st.session_state` 保存；每次 `run()` 都新建 `messages`。补充提交时由前端显式传入employee_messages，提取器才能看到原话；不是模型自动拥有跨次记忆。

源码：[上下文与调用记录](../week1/travel_agent/agent.py)、[页面状态](../week1/app.py)。

</details>

## 三、工具调用

- [ ] **Q7.** 模型返回 `tool_calls` 时，票价已经查到了吗？谁真正执行查询？
- [ ] **Q8.** `Tool.specification()` 为什么返回工具名、描述和参数结构，却不返回 `handler`？
- [ ] **Q9.** 当前项目怎样把工具结果交回模型？是否使用了 OpenAI 原生的 `function_call_output`？
- [ ] **Q10.** 工具不存在或查询服务报错时，循环会立即结束吗？

<details>
<summary>展开 Q7–Q10 的参考答案</summary>

7. 还没有。模型发出了调用请求，程序找到对应的 handler 并执行；真正的数据查询发生在你编写的工具函数内。模型给出函数名和参数不代表执行成功。
8. specification 是给模型看的说明，handler 是本地可调用对象。程序通过工具名找到 handler，模型既不执行这个 Python 对象，也不需要接收它。
9. 当前把 `{"tool_result": record}` 编码为 JSON，放进一条 `user` 消息，再次调用模型。当前自定义协议是 `{"type":"tool_call",...}`，没有使用原生 `function_call_output`；不要把两种协议混为一谈。
10. 这两类错误会变成 `ok: false` 的观察结果交回模型，让下一轮决定如何处理，并消耗循环轮数。模型 API 本身报错则会抛出循环，由界面捕获。

源码：[工具定义](../week1/travel_agent/tools/base.py)、[执行和回传](../week1/travel_agent/agent.py)、[自备工具入口](../week1/user_tools.py)。

</details>

## 四、ReAct 与停止条件

- [ ] **Q11.** 为什么需要最大循环轮数？它能中断一个一直阻塞的工具吗？
- [ ] **Q12.** 模型返回 `final` 就算完成了吗？如果模型推荐了会迟到的车次，会发生什么？
- [ ] **Q13.** 不接入真实票务服务，怎样验证循环，不把假数据当成真实票价？
- [ ] **Q14.** “解析一次 → 调用一次工具 → 返回最终推荐”会调用模型几次？为什么不是一次？
- [ ] **Q15.** 用户没给日期时，程序会查票吗？`needs_input` 与 `completed` 有何不同？

<details>
<summary>展开 Q11–Q15 的参考答案</summary>

11. 限制反复调用和修正，防止无限循环和持续用量。不能中断阻塞中的工具；工具需要自行设置超时。
12. 还要校验必要工具已成功查询、推荐ID等于Python计算的comparison.best_id。迟到候选不可能成为best_id，推荐不符则错误进入上下文继续修正，轮数用尽返回step_limit。
13. 用 `ScriptedModel` 预设模型响应，注册返回固定测试数据的函数，验证它确实被执行、观察确实进入下一轮消息。这只能验证控制流，不能验证真实查询服务。
14. 应用层共调用三次：第一次解析需求；第二次模型提出工具请求；第三次模型读到工具结果后给出最终推荐。SDK 的底层重试可能增加实际网络请求次数。解析不计入 `max_steps`。
15. 不查票。提取日期为null后，程序返回needs_input和追问；补齐再进入工具循环。completed表示查询与输出校验通过，但也可能所有候选都不可行，推荐为null，需要查看comparison和summary。

源码：[Agent 循环和最终校验](../week1/travel_agent/agent.py)、[脚本化模型测试](../week1/tests/test_agent.py)、[模型 SDK 配置](../week1/travel_agent/openai_model.py)。

</details>

## 回看记录

| 日期 | 已掌握的题号 | 需要再读的题号 | 在源码中找到的依据 |
| --- | --- | --- | --- |
| 待填写 | | | |

复习时只记录自己的理解和源码位置，不需要填入 API Key 或真实用户数据。
