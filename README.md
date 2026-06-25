# ClarityAgent：透明可控的本地执行型智能体工作台

ClarityAgent 是一个面向 Agent 开发、调试和作品展示的本地智能体工作台。它的目标不是只做一个“能回答问题的聊天机器人”，而是把 Agent 真正工作的过程打开：每一步计划、每次工具调用、每段记忆写入、每个高风险操作审批，都能被看见、被记录、被复盘。

一句话定位：ClarityAgent 是一个“看得见行为过程、管得住执行边界、沉淀得下任务记忆”的本地 Agent Runtime。

## 为什么做这个项目

很多 Agent 项目在演示时看起来很聪明，但真正调试和落地时会遇到几个问题：

- Agent 为什么这样做？中间步骤看不清。
- 工具调用是否安全？执行命令、访问外部工具前缺少审批。
- 记忆写在哪里？后续任务能否复用历史上下文不明确。
- 一次任务结束后，能不能生成可复盘的报告？
- 如果要把业务 Agent 做成实习作品，怎样体现工程能力，而不只是套一层 LLM API？

ClarityAgent 就是围绕这些问题做的。它把 Agent 的运行过程拆成可观察、可控制、可审计的模块，让用户既能通过 Web 页面直观看到 Agent 行为，也能通过 CLI 在终端里快速执行任务。

## 和 TripPilot 旅行智能体的关系

TripPilot 是一个垂直业务型旅行 Agent：它面向旅行规划场景，可以根据用户偏好、预算、城市、天数等信息生成行程方案。

ClarityAgent 则更像是 Agent 基础设施项目：它不绑定某一个业务，而是负责让 Agent 的执行过程变得透明、安全、可复盘。

两者可以组合成一个更完整的实习项目叙事：

- TripPilot 展示“业务 Agent 能解决什么问题”：旅行规划、偏好理解、行程生成、多轮调整。
- ClarityAgent 展示“Agent 系统怎样被工程化”：Trace 时间线、工具审批、记忆管理、审计日志、会话报告、Web/CLI 双入口。
- 把 TripPilot 接入 ClarityAgent 后，可以观察一次旅行规划从用户输入到最终方案的完整链路：意图识别、计划生成、工具调用、结果整理、记忆沉淀。

也就是说，TripPilot 是一个具体会干活的旅行智能体，ClarityAgent 是让这类智能体“干活过程可见、风险可控、结果可追踪”的透明运行层。

## 核心功能

### 1. Web 可视化工作台

ClarityAgent 提供中文 Web 页面，可以直接查看和操作 Agent：

- 对话输入：向 Agent 发送自然语言任务。
- Trace 时间线：展示 Agent 每一步执行过程。
- 工具面板：查看当前可用工具、技能和外部工具。
- 记忆面板：查看 Agent 写入的长期记忆。
- 审批队列：高风险命令不会直接执行，需要用户确认。
- 会话报告：把一次任务整理成 Markdown 报告。

这个设计的重点是“透明窗”：用户不只看到最终答案，也能看到 Agent 是怎样一步一步得到答案的。

### 2. CLI 终端入口

除了 Web 页面，项目也提供 `clarity.py` 命令行入口，适合在服务器或开发环境中快速使用：

```bash
python clarity.py ask "总结一下当前工作区"
python clarity.py memory
python clarity.py tools
python clarity.py task list
python clarity.py heartbeat --interval 10
```

CLI 的意义是让 Agent 不依赖浏览器也能工作，适合展示“开发者工具型 Agent”的能力。

### 3. 安全执行与审批机制

ClarityAgent 对工具调用做了分级处理：

- 普通工具可以直接执行，例如时间查询、简单计算、工作区摘要。
- 高风险操作会进入审批队列，例如 shell 命令、外部工具调用。
- 审批记录会写入审计日志，方便后续复盘。

这让 Agent 可以真正执行任务，同时避免“模型想做什么就直接做什么”的风险。

### 4. 记忆系统

Agent 可以把用户偏好、项目背景、任务结论写入记忆区。记忆不是黑盒，而是可以在 Web 页面和 CLI 中直接查看。

适合用于：

- 保存用户项目偏好。
- 记录长期任务背景。
- 沉淀 Agent 执行经验。
- 为后续任务提供上下文。

### 5. 技能与外部工具扩展

项目内置了 Skill Runtime 和 External Tool Registry：

- `workspace/skills/`：放置可声明的 Agent 技能。
- `workspace/external_tools/`：注册外部工具能力。
- 示例技能：工作区摘要。
- 示例外部工具：工作区目录树。

这让 ClarityAgent 不只是一个固定 Demo，而是可以扩展成自己的 Agent 工具平台。

### 6. LLM 路由

项目支持通过 `.env` 配置 LLM：

```env
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://your-llm-endpoint
LLM_MODEL_ID=your_model_id
```

开发时可以让 ClarityAgent 与 TripPilot 复用同一套 LLM 配置，因此两个项目能够共享模型服务，便于对比业务 Agent 与 Agent Runtime 的差异。

### 7. 审计日志与会话报告

ClarityAgent 会把关键行为写入 JSONL 审计日志，并支持生成 Markdown 会话报告。对实习项目来说，这部分很适合体现工程思维：

- 可观测：知道 Agent 做了什么。
- 可追溯：出现问题能回看步骤。
- 可展示：可以把一次任务输出成报告。
- 可扩展：未来可以接入更多日志分析或可视化模块。

## 项目结构

```text
ClarityAgent/
├── backend/                 # FastAPI 后端
│   └── app/main.py          # Agent Runtime、工具、审批、记忆、API
├── frontend/
│   └── index.html           # 中文 Web 工作台
├── workspace/
│   ├── files/               # Agent 安全工作区
│   ├── skills/              # 技能声明
│   ├── external_tools/      # 外部工具注册
│   └── logs/                # 审计日志目录
├── clarity.py               # CLI 入口
├── demo_check.py            # 核心流程检查脚本
├── requirements.txt         # Python 依赖
├── start.sh                 # 启动脚本
└── .env.example             # 环境变量示例，不包含真实密钥
```

## 快速开始

### 1. 创建环境

```bash
conda create -n clarity-agent python=3.11 -y
conda activate clarity-agent
pip install -r requirements.txt
```

### 2. 配置 LLM

复制环境变量示例：

```bash
cp .env.example .env
```

然后填写自己的模型服务：

```env
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://your-llm-endpoint
LLM_MODEL_ID=your_model_id
```

注意：`.env` 不应该提交到 GitHub。

### 3. 启动 Web 服务

```bash
./start.sh
```

默认服务地址：

```text
http://127.0.0.1:8010
```

如果端口被占用，可以修改启动脚本或使用其他端口运行。

### 4. 运行自检

```bash
python demo_check.py
```

自检会覆盖 Agent 的核心流程，例如记忆、工具、审批、报告生成等。

## 可以如何演示

推荐的演示路径：

1. 打开 Web 页面，输入一个任务，例如“请记住我正在做 Agent 开发实习项目”。
2. 查看记忆面板，确认信息被写入。
3. 输入“帮我运行 ls -la”，观察命令进入审批队列。
4. 批准后查看 Trace 时间线，确认每一步都被记录。
5. 使用“生成会话报告”，导出 Markdown 总结。
6. 再展示 TripPilot：说明旅行智能体可以作为业务 Agent 接入 ClarityAgent 的透明执行层。

这样展示时，项目不只是“能调用大模型”，而是体现了 Agent 工程化能力。

## 和普通 Agent Demo 的区别

普通 Agent Demo 通常只展示最终答案，而 ClarityAgent 更关注 Agent 的执行系统：

| 能力 | 普通 Demo | ClarityAgent |
| --- | --- | --- |
| 最终回答 | 支持 | 支持 |
| 执行过程可视化 | 通常较弱 | Trace 时间线完整展示 |
| 高风险操作审批 | 通常没有 | 内置审批队列 |
| 记忆查看 | 不透明 | Web/CLI 可查看 |
| 审计日志 | 较少 | JSONL 行为日志 |
| Web + CLI | 不一定 | 同时支持 |
| 可扩展技能 | 较弱 | Skills / External Tools |
| 可与业务 Agent 组合 | 不突出 | 可作为 TripPilot 等 Agent 的透明运行层 |

## 实习项目包装亮点

如果把它写进简历，可以这样描述：

> 设计并实现 ClarityAgent，一个透明可控的本地 Agent Runtime。项目基于 FastAPI 构建后端，提供 Web 与 CLI 双入口，支持 LLM 路由、工具调用审批、记忆管理、Trace 时间线、外部工具注册、审计日志与会话报告生成。项目可作为 TripPilot 旅行智能体等业务 Agent 的可观测执行层，用于展示 Agent 的任务链路、安全边界和工程化能力。

这个项目可以突出三个能力：

- Agent 产品设计：把“透明执行”和“安全审批”作为核心体验。
- 后端工程能力：FastAPI、状态管理、日志、接口设计。
- Agent Infra 思维：不只做业务场景，还做可复用的运行层。

## 后续可以继续增强

- 把 TripPilot 的真实规划链路接入 ClarityAgent Trace。
- 增加多 Agent 协作视图，展示不同 Agent 的分工。
- 增加 RAG 知识库，让 Agent 可以读取本地文档。
- 增加 Docker 部署方式。
- 增加更细粒度的权限策略，例如按工具、路径、命令类型审批。
- 增加任务回放功能，把历史 Trace 重新播放成演示动画。

## 安全说明

本仓库不会提交真实 `.env`、API Key、数据库文件或个人运行日志。仓库中只保留 `.env.example` 作为配置模板。

如果你基于本项目继续开发，请确认：

- `.env` 已加入 `.gitignore`。
- 不上传真实 Token。
- 不上传本地数据库、审计日志、缓存文件。
- 对 shell 和外部工具调用保持审批机制。

## License

MIT
