# 差旅 Agent · 第一周 Demo

把员工原话提取为六字段；缺日期时追问，补齐后用手写循环查询本地高铁和航班演示表，比较能否提前到会并给出推荐。前端为 Streamlit，模型通过 OpenAI Responses API 调用。

## 启动

Python 3.10+，项目根目录执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r week1/requirements.txt
cp week1/.env.example week1/.env
```

在本地 `week1/.env` 中填写 `OPENAI_API_KEY`，然后启动：

```bash
.venv/bin/python -m streamlit run week1/app.py --server.address 127.0.0.1
```

打开 http://localhost:8501 ，远程 VS Code 需转发 8501 端口。模型、超时、轮数和工具在侧栏配置。已有环境变量优先于 `.env`；如果终端残留旧 Key，可以用 `env -u OPENAI_API_KEY` 前缀启动以使用本地文件。Key 只在服务端读取，`.env` 不提交，日志脱敏。模型调用产生 API 用量。

## 两次测试

先运行默认原话：

> 我要从上海去北京参加下午两点的会议，需要提前30分钟到，高铁优先，飞机也可以。

应提取六字段，日期为 `null`，状态为 `needs_input`，追问出发日期，工具调用为 0。

再在补充框输入：

> 2026年12月10日。

应保留原来的五项信息，调用 `search_trains` 和 `search_flights`，按最晚到会时间13:30筛选。演示配置下推荐 `train:DEMO-G303`：12:30到站，加60分钟接驳，13:30到会，票价520元。高铁优先时先比较可行高铁，飞机可作为备选；售罄、迟到候选不能推荐。

会议约定在出发当天，全部为北京时间；到会接驳为演示假设：高铁60分钟、航班90分钟。出发前到站/机场、安检及登乘准备由员工自行确认。所有票务数据均为虚构，不支持购票。

## 交付与源码

- [提取 Prompt](week1/travel_agent/prompts.py) / [六字段与约束说明](docs/business-trip-demo.md)
- [可运行代码](week1/) / [启动和运行配置](week1/README.md)
- [两次真实运行记录](docs/run-records/README.md)
- [源码阅读指南](docs/source-reading-guide.md)
- [基础概念](docs/agent-basics.md) / [复习题库](docs/review-questions.md)
- [JSON 故障调查与可折叠日志](docs/json-response-investigation.md)

当前是自定义 JSON `tool_call` 协议，Python 真正执行工具，将结果追加到消息后再次请求模型。不是原生 function calling。JSON模式保证语法，六字段、查询参数、到会约束和推荐ID由程序校验。

## 验证与重放

离线测试，不调用付费 API：

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```

在根目录重放两次真实 API 运行并保存日志（产生用量）：

```bash
.venv/bin/python week1/run_demo.py --output docs/run-records
```
