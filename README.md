# Travel Agent

一个用于学习 Agent 基础的 Python 项目：Streamlit 界面、OpenAI Responses API、需求解析，以及按天生成旅行行程的工具调用循环。暂不追问，缺失信息保留为空。

## 启动

Python 3.10+，在项目根目录使用 Bash：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r week1/requirements.txt
read -rsp 'OpenAI API Key: ' OPENAI_API_KEY
echo
export OPENAI_API_KEY
export OPENAI_MODEL=gpt-5.4-mini
python -m streamlit run week1/app.py --server.address 127.0.0.1
```

打开 [http://localhost:8501](http://localhost:8501)，点击“运行 Agent”。远程 VS Code 用户需转发 8501 端口。Key 保存在当前终端环境变量中，输入时不回显；新开终端需重新设置。API 调用会产生用量。

也可以参考 [配置模板](week1/.env.example) 在本地创建 `week1/.env`，现有环境变量优先于该文件。遇到 401 时检查终端是否残留旧 Key。密钥和虚拟环境已加入忽略规则，不能提交到 GitHub。

## 用这句话测试

> 从上海去杭州玩三天，两个人，总预算3000元，喜欢美食和自然风景。

检查：目的地为杭州、出发地为上海、天数为 3、人数为 2、预算为 3000，并返回连续三天的行程。模型结果存在不确定性，需要查看解析字段与行程验证结果。

已注册本地 CSV 火车查询演示工具，车次、票价和余票全部虚构。用“2026-12-10 从上海去杭州玩三天，两个人，请先查火车票价和余票，再安排每天行程并注明演示数据”测试完整调用。表格配置与执行过程见 [火车工具说明](docs/train-tool-demo.md)。其他工具仍由你准备并在 [user_tools.py](week1/user_tools.py) 注册。

## 代码与学习

工具集中在 [travel_agent/tools/](week1/travel_agent/tools/)：通用定义是 [base.py](week1/travel_agent/tools/base.py)，火车查询函数、描述和参数 Schema 在 [train.py](week1/travel_agent/tools/train.py)，统一注册入口是 [user_tools.py](week1/user_tools.py)。新增业务工具时增加独立模块，并在注册入口启用。

- [Prompt](week1/travel_agent/prompts.py)：解析规则、工具选择和行程输出要求。
- [输入结构与校验](week1/travel_agent/models.py)：字段类型和缺失值处理。
- [Agent 循环](week1/travel_agent/agent.py)：执行工具、回传观察结果、校验行程、限制轮数。
- [OpenAI 适配器](week1/travel_agent/openai_model.py)：Responses API 的 JSON 模式。
- [Agent 基础复习](docs/agent-basics.md)：Prompt、Schema、上下文、工具调用与 ReAct。
- [源码阅读指南](docs/source-reading-guide.md)：推荐阅读顺序、执行流程、数据结构及测试追踪。
- [复习题库](docs/review-questions.md)：15 道分类题目、折叠答案与回看记录。
- [详细接入说明](week1/README.md)。

当前使用自定义 JSON `tool_call` 协议，不是 OpenAI 原生 function calling；JSON 模式不保证字段满足 Schema，工具参数具体校验由工具实现负责。

## 自动测试（不调用付费 API）

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```
