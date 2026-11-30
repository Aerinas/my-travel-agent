# 火车查询工具：从本地表读取演示数据

这个工具用于看懂 Agent 的调用过程，不访问真实票务系统，不需要额外的工具 API Key。表中的车次、时间、价格和余票均为虚构数据。通过界面让模型决定调用时，仍需 OpenAI API Key 并产生模型用量。

## 从这三个文件开始

| 文件 | 职责 | 你通常改什么 |
| --- | --- | --- |
| [trains.csv](../week1/data/trains.csv) | 配置查询数据 | 添加车次、修改日期、票价、余票 |
| [tools/train.py](../week1/travel_agent/tools/train.py) | 查询函数，以及描述、参数 Schema 和工具工厂 | 修改查询规则、返回字段、描述或参数结构 |
| [user_tools.py](../week1/user_tools.py) | 统一注册需要开放给 Agent 的工具 | 在列表中添加或移除工具 |

通用的 `Tool` 定义放在 [tools/base.py](../week1/travel_agent/tools/base.py)。火车模块中的 `create_train_tool()` 负责将说明、Schema 和 handler 组装成一个 Tool；注册入口返回 `[create_train_tool(), create_flight_tool()]`。新增天气等工具时，在同一个工具包内增加独立模块，再到注册入口添加。

## 1. 表怎么配置

用文本编辑器或表格软件编辑 CSV，保持 UTF-8 编码和现有表头。每一行表示某日期、某车次、某席别的一条报价。

| 列 | 含义 | 示例 |
| --- | --- | --- |
| `date` | 发车日期 | `2026-12-10` |
| `train_number` | 虚构车次编号 | `DEMO-G101` |
| `origin_city` / `destination_city` | 出发城市 / 到达城市 | 上海 / 杭州 |
| `origin_station` / `destination_station` | 出发车站 / 到达车站 | 上海虹桥 / 杭州东 |
| `departure_time` / `arrival_time` | 表里的发车 / 到达时间，24 小时制 | `08:00` / `09:00` |
| `duration_minutes` | 行程时长，正整数分钟 | `60` |
| `seat_type` | 席别 | 二等座 |
| `price` / `currency` | 每人单程单席价格 / 币种 | `73.00` / `CNY` |
| `remaining_tickets` | 该席别的演示余票数，非负整数 | `20`；`0` 表示售罄 |

当前表配置了 2026-12-10 上海→杭州的三班车，其中一班售罄；还有 12-11 同方向、12-12 反方向以及上海→南京的数据，用于演示日期和线路筛选。

日期是固定样例，不会自动滚动为“今天”。以后可以直接改表中的日期与测试输入；修改后下一次查询会重新读表，不需要清缓存。若修改基准表，请同步维护依赖这些样例值的 [测试](../week1/tests/test_train_tools.py)。当前也配置了上海→北京的四班高铁，用于差旅到会演示。工具按出发日期时间+时长推算完整到达日期时间，并校验其HH:MM与表内arrival_time一致。

## 2. 给模型看的工具定义

工具名：`search_trains`。三个必需参数均为字符串：

```json
{
  "origin": "上海",
  "destination": "杭州",
  "date": "2026-12-10"
}
```

支持城市名或精确车站名。“上海市”可以匹配“上海”，“上海虹桥站”可以匹配“上海虹桥”。不会用“上海虹”模糊匹配“上海虹桥”。按城市查询可返回不同车站，按具体车站则进一步缩小范围。

Schema 描述参数名与结构，handler 校验具体类型和日历日期。缺少日期时，程序暂停并追问，不执行handler；直接调用handler传入缺失或非法日期仍会报错。

输入六字段中的`transport_preference`决定允许比较哪些方式；优先高铁仍需查询飞机，只坐高铁则只查询高铁。程序检查departure、destination、departure_date与工具origin、destination、date准确对应。差旅完整流程见[差旅Demo说明](business-trip-demo.md)。

## 3. 真正执行和返回结果

模型输出的动作示例：

```json
{
  "type": "tool_call",
  "name": "search_trains",
  "arguments": {"origin":"上海","destination":"杭州","date":"2026-12-10"}
}
```

到这里还没查表。[Agent 循环](../week1/travel_agent/agent.py) 查找注册工具并执行：

```python
result = self.tools[name].handler(**arguments)
```

本次相当于调用 `search_trains(origin="上海", destination="杭州", date="2026-12-10")`。函数校验输入，打开固定 CSV，检查表结构与字段，再按方向、日期和地点筛选，按发车时间排序。

结果含 `is_demo: true`、来源、查询条件、匹配数量、可售车次数以及 `trains` 列表。每个车次有 `price`、`remaining_tickets`、`available` 等字段。当前样例返回 `count: 3`、`available_count: 2`；available_count 是有余票的车次数，不是余票总张数。

有匹配时 `status` 为 `found`，即使匹配车次全部售罄，也不代表有票。无匹配时是 `no_results` 加空列表，这表示本地表未配置，不能说成真实线路无车。非法参数、坏表头和坏数据则抛出异常，由循环包装为 `ok: false` 后交回模型。

程序把结果包装为 `tool_result`，追加到 `messages`；下一轮调用模型后，模型才能依据这些数据继续比较与推荐。handler 不会再次调用模型。Prompt 要求最终说明演示性质，但应用没有对最终文案做事实校验，所以页面侧栏也会固定提示演示数据。

## 4. 怎么测试

启用高铁和航班两个工具。先输入“我要从上海去北京参加下午两点的会议，需要提前30分钟到，高铁优先，飞机也可以。”确认追问且没查票，再补充“2026年12月10日”。应有两种工具记录，四班高铁和四班航班参与比较，推荐DEMO-G303，并注明虚构数据与接驳假设。

不经过模型也能直接运行工具。从项目根目录执行：

```bash
cd week1
../.venv/bin/python -c 'import json; from travel_agent.tools.train import search_trains; print(json.dumps(search_trains("上海", "杭州", "2026-12-10"), ensure_ascii=False, indent=2))'
```

无匹配场景：把输入日期改成 `2026-12-20`。站点筛选场景：改用“上海虹桥站→杭州东站”，会返回两条结果。工具测试无需 Key，也不会调用付费 API：

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -p test_train_tools.py -v
```

上面两段命令分别从项目根目录开始执行；若终端已经处于 week1，无需再次 cd。

## 5. 这个例子中的五个概念

- **Prompt**：要求查询后再回答、缺参数不编造、明确标注演示数据。
- **Schema**：规定 origin、destination、date 三个输入字段。
- **上下文**：保存需求、模型动作和工具观察结果。
- **工具**：本地 Python 函数负责读 CSV，不由模型直接打开表。
- **ReAct 循环**：模型决定查车 → 程序读表 → 把结果交回模型 → 模型继续比较或结束。

想回顾相关问题，见 [复习题库](review-questions.md)；想跟进主流程，见 [源码阅读指南](source-reading-guide.md)。
