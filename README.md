# ClarityAgent

ClarityAgent is a transparent and controllable local agent workspace. It lets an agent execute tasks inside a safe workspace while making every tool call, memory update, approval decision, and final result observable, reviewable, and replayable.

> Let agents act, but never hide.

## Highlights

- Web + CLI interfaces: use the browser workspace or the `clarity` terminal command.
- LLM intent router: routes natural-language requests to a small set of approved actions.
- Safe workspace: file and shell actions are constrained to `workspace/files`.
- Trace timeline: records user messages, plans, tool calls, skill calls, approvals, and answers.
- Approval queue: high-risk shell/external-tool actions wait for user approval.
- Memory viewer: long-term memories are visible, toggleable, and linked to source sessions.
- Session summary: generates concise summaries for completed agent sessions.
- Session report: exports Markdown audit reports.
- Skill runtime: local skills declare permissions and risk levels in `skill.json`.
- External tool registry: MCP-style external tools declare command, permissions, and risk in `tool.json`.
- JSONL audit log: every trace event is also written to `workspace/logs/audit.jsonl`.
- Built-in tools: file list/read/write, shell execution, current time, safe calculator, task heartbeat.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
./start.sh
```

Open `http://127.0.0.1:8010`.

Optional LLM routing uses OpenAI-compatible variables:

```env
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://your-openai-compatible-endpoint/v1
LLM_MODEL_ID=your_model
```

## CLI usage

```bash
python clarity.py health
python clarity.py chat
python clarity.py chat 帮我看看工作区有哪些文件
python clarity.py chat 请记住我喜欢可观测智能体项目
python clarity.py chat 帮我运行 ls -la
python clarity.py sessions
python clarity.py trace <session_id>
python clarity.py summary <session_id> --force
python clarity.py report <session_id> -o report.md
python clarity.py approval list
python clarity.py approval approve <approval_id>
python clarity.py memory list
python clarity.py skill list
python clarity.py skill run summarize_workspace
python clarity.py external-tool list
python clarity.py external-tool run workspace_tree
python clarity.py audit --limit 20
python clarity.py heartbeat --interval 1
```

## Demo prompts

```text
帮我看看工作区有哪些文件
读取 README.md
写一个文件
请记住我喜欢可观测Agent项目
帮我运行 ls -la
总结工作区
工作区树
当前时间
calc 25*48
```

## Architecture

```text
User / CLI / Web
      ↓
LLM Intent Router
      ↓
Safe Execution Layer
      ↓
Tools / Skills / External Tools
      ↓
Trace Timeline + Approval Queue + Memory + Audit Log
```

## Project structure

```text
ClarityAgent/
├── backend/app/main.py
├── frontend/index.html
├── clarity.py
├── start.sh
├── workspace/
│   ├── files/
│   ├── skills/
│   ├── external_tools/
│   ├── data/
│   └── logs/
├── .env.example
└── README.md
```

## Why this project

Most agent demos only show the final answer. ClarityAgent focuses on the execution process: what the agent decided, which tool it called, what arguments it passed, whether it touched memory, whether an action was risky, and whether the user approved it.

This makes ClarityAgent useful as a local agent debugging, auditing, and safety workbench.

## Resume description

ClarityAgent is a transparent local agent workspace built with FastAPI, SQLite, and an OpenAI-compatible LLM router. It supports Web/CLI usage, safe file operations, approval-gated shell execution, skill runtime, MCP-style external tools, memory management, trace timeline, session summary, JSONL audit logs, and Markdown report export. The project improves local agent safety and observability through a safe workspace, risk scoring, approval queue, and replayable execution traces.

## License

MIT