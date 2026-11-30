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

目前工具列表为空，工具由你自己准备并在 [user_tools.py](week1/user_tools.py) 注册。没有查询工具时，输出只能作为未实时核实的旅行建议，不能用于验证真实票价。

## 代码与学习

- [Prompt](week1/travel_agent/prompts.py)：解析规则、工具选择和行程输出要求。
- [输入结构与校验](week1/travel_agent/models.py)：字段类型和缺失值处理。
- [Agent 循环](week1/travel_agent/agent.py)：执行工具、回传观察结果、校验行程、限制轮数。
- [OpenAI 适配器](week1/travel_agent/openai_model.py)：Responses API 的 JSON 模式。
- [Agent 基础复习](docs/agent-basics.md)：Prompt、Schema、上下文、工具调用与 ReAct。
- [详细接入说明](week1/README.md)。

当前使用自定义 JSON `tool_call` 协议，不是 OpenAI 原生 function calling；JSON 模式不保证字段满足 Schema，工具参数具体校验由工具实现负责。

## 自动测试（不调用付费 API）

```bash
cd week1
../.venv/bin/python -m unittest discover -s tests -v
```
