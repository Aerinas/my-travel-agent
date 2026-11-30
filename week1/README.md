# 第一周：差旅单解析与查票循环

启动、两次测试输入见 [根 README](../README.md)。Python 3.10+，依赖在 [requirements.txt](./requirements.txt)，本地配置参照 [.env.example](./.env.example)。已有终端环境变量优先于 `.env`，API Key 不写进代码或记录。

## 运行配置

侧栏可设置模型、最大决策轮数（默认10，不含每次提取）、单次API超时（默认60秒）和工具。未限定单一方式时，必须启用高铁与航班两个工具。配置不完整返回 `configuration_error`，不冒充完成。网络请求最多重试一次。

输入六字段为：出发地、目的地、出发日期、会议时间、提前到会分钟数、交通偏好。缺日期时先问日期，缺其他必要字段继续追问；偏好没指定为null，比较两种方式。会议限定在出发当天、北京时间。相对日期按服务端传入的上海当前日期解析。

`needs_input` 不是失败，前端保存此前员工输入，展示补充框。提交时把旧输入与补充信息一起给提取器，不会只解析一个孤立日期。每次运行的结果和脱敏日志可展开或下载；修改侧栏不会触发API。清空结果会重置当前会话输入与记录。

## 调用入口

```python
from travel_agent import TravelAgent
from travel_agent.openai_model import OpenAIJsonModel
from user_tools import get_tools
import os

model = OpenAIJsonModel(os.environ["OPENAI_API_KEY"])
try:
    agent = TravelAgent(model, get_tools())
    original = "我要从上海去北京参加下午两点的会议，需要提前30分钟到，高铁优先，飞机也可以。"
    first = agent.run(original)
    assert first.status == "needs_input"
    second = agent.run("2026年12月10日。", history=[original])
    print(second.status, second.recommended_id, second.summary)
finally:
    model.close()
```

`run()`自行提取，不需要先调用`parse()`。返回`request/status/summary/question/missing_fields/comparison/recommended_id/tool_calls`。这次已用差旅结果替换旧的每日行程字段。

## 工具与推荐

[tools/](./travel_agent/tools/) 各模块保存工具函数、Schema和工厂，[user_tools.py](./user_tools.py)负责注册。工具只查本地表：[trains.csv](./data/trains.csv)、[flights.csv](./data/flights.csv)。无匹配是成功的空查询，不代表真实无票；工具异常则以`ok:false`反馈模型。

[recommendation.py](./travel_agent/recommendation.py)负责接驳、到会截止时间、余票筛选和排序。只在有票且按时到会的候选中，依次比较交通偏好、票价、到会时间和ID。接驳配置`TRANSFER_MINUTES`可调整；高铁60分钟、航班90分钟均为演示假设。

[agent.py](./travel_agent/agent.py)保留手写循环：模型请求工具 → Python调用handler → 将tool_result和comparison加入messages → 下一轮。`final`必须通过必要查询完成、推荐ID一致、说明非空且标明演示等校验。不合格就反馈错误让模型修正；最多10轮，超限返回`step_limit`。

模型仍使用JSON模式，工具参数Schema由模型阅读；工具执行前Python检查参数必须匹配差旅单，工具函数检查字段值。没有引入Agent框架或原生function calling。

## 测试与记录

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```

测试使用脚本化模型和模拟SDK，不产生API用量。覆盖追问暂停、补充上下文、双工具回传、提前结束、查询篡改、失败重试、售罄、跨天、接驳边界、无可行候选及前端两次提交。

[run_demo.py](./run_demo.py)则调用真实模型，保存两次运行及完整脱敏交互。见[运行记录](../docs/run-records/README.md)。
