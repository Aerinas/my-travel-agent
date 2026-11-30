# 差旅 Demo：提取与推荐约定

## 提取 Prompt 与 Schema

可执行的提取 Prompt 是 [PARSER_PROMPT](../week1/travel_agent/prompts.py)，代码校验见 [models.py](../week1/travel_agent/models.py)。模型返回恰好六个字段：

```json
{
  "departure": "上海",
  "destination": "北京",
  "departure_date": null,
  "meeting_time": "14:00",
  "advance_minutes": 30,
  "transport_preference": "train_preferred"
}
```

- 出发地/目的地：城市或明确站点，缺失为null。
- 出发日期：YYYY-MM-DD，缺失或无法确定为null。相对日期基于显式reference_date，时区Asia/Shanghai；只有月日时使用该年份。
- 会议时间：HH:MM。本Demo仅支持出发当天会议；明确跨天会议信息不能去掉日期后冒充同日。
- 提前到会分钟数：0~1440整数，未给出不能默认30。
- 交通偏好：`train_preferred`、`flight_preferred`、`train_only`、`flight_only`、`any`或null。优先允许比较另一种方式，只坐是硬限制。null表示员工未指定，比较两种方式。

缺日期时程序首先返回追问，不调用任何票务工具。补充输入与原话按顺序一起给提取模型，较新的更正覆盖旧值，其他信息保留。尚缺其他必填字段时继续追问。

## 推荐规则

会议14:00，提前30分钟，则最晚到会为13:30。高铁12:30到站，加60分钟接驳，恰好13:30，可行；13:00到站则14:00到会，不可行。航班落地加90分钟。接驳包括下车/下机到会议点的总用时，均为配置假设，不是地图或真实交通数据。

[recommendation.py](../week1/travel_agent/recommendation.py)计算所有候选，先排除售罄和迟到，再依次按交通偏好、票价、到会时间、候选ID排序。飞机更便宜并不覆盖“高铁优先”，但高铁都迟到时可以推荐可行飞机。全部不可行则不推荐。硬限制只查询指定方式。

时长用来推导完整到达日期时间，跨午夜不再只比较HH:MM。票价均为单人单程CNY。未计出发前到站/机场、安检和登乘准备，使用者需确认能赶上出发。

## 手写循环如何传递结果

模型只输出请求：`{"type":"tool_call","name":"search_trains","arguments":{...}}`，此时没有执行查询。

Python执行`handler(**arguments)`读取表格，把结果封装为`tool_result`，同时计算`comparison`，追加成一条`user`消息。下一次模型调用重新发送整个messages，因此包含原始需求、工具说明、上轮assistant请求和工具观察。

这是自定义JSON协议，所以结果通过user角色传递。原生function calling的结果格式不同，此工程未接入。前端日志只是展示，真正传递数据的是messages列表。

必要工具没有全部成功查询前，final会被拒绝；错误查询不当作无票，模型可以重试。模型只能选择comparison.best_id，不能推荐自己编造的车次。说明由模型生成，候选和时间计算以程序结果为准。

## 交付

- [提取与决策Prompt](../week1/travel_agent/prompts.py)
- [前端](../week1/app.py)和[循环](../week1/travel_agent/agent.py)
- [两次真实运行记录](./run-records/README.md)
