from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import urllib.request
import urllib.error
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT / "workspace"
FILES_DIR = WORKSPACE / "files"
DATA_DIR = WORKSPACE / "data"
SKILLS_DIR = WORKSPACE / "skills"
EXTERNAL_TOOLS_DIR = WORKSPACE / "external_tools"
DB_PATH = DATA_DIR / "clarity.db"
FRONTEND_DIR = ROOT / "frontend"
AUDIT_LOG = WORKSPACE / "logs" / "audit.jsonl"

for path in [FILES_DIR, DATA_DIR, SKILLS_DIR, EXTERNAL_TOOLS_DIR, WORKSPACE / "logs"]:
    path.mkdir(parents=True, exist_ok=True)


def load_local_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line or line.strip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

load_local_env()

app = FastAPI(title="ClarityAgent", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR)), name="assets")

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None

class MemoryRequest(BaseModel):
    content: str
    source_session_id: Optional[str] = None

class ApprovalDecision(BaseModel):
    approved: bool

class SkillRunRequest(BaseModel):
    session_id: Optional[str] = None
    args: Dict[str, Any] = {}

class ExternalToolRunRequest(BaseModel):
    session_id: Optional[str] = None
    args: Dict[str, Any] = {}

def now() -> str:
    return datetime.now().isoformat(timespec="seconds")

def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db() -> None:
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS trace_events (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL, event_type TEXT NOT NULL, title TEXT NOT NULL, content TEXT,
            tool_name TEXT, tool_args TEXT, tool_result TEXT, risk_level TEXT DEFAULT 'low', status TEXT DEFAULT 'success', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY, content TEXT NOT NULL, memory_type TEXT NOT NULL DEFAULT 'long_term', source_session_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS approvals (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL, tool_name TEXT NOT NULL, tool_args TEXT NOT NULL, reason TEXT NOT NULL,
            risk_level TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', result TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS session_summaries (
            session_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            event_count INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)

def row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    if data.get("tool_args"):
        try:
            data["tool_args"] = json.loads(data["tool_args"])
        except Exception:
            pass
    return data

def create_session(title: str) -> str:
    session_id = str(uuid.uuid4())[:8]
    with connect() as conn:
        conn.execute("INSERT INTO sessions(id, title, status, created_at) VALUES (?, ?, ?, ?)", (session_id, title[:80] or "Untitled Session", "active", now()))
    return session_id

def log_event(session_id: str, event_type: str, title: str, content: str = "", tool_name: Optional[str] = None, tool_args: Optional[Dict[str, Any]] = None, tool_result: Optional[str] = None, risk_level: str = "low", status: str = "success") -> None:
    event_id = str(uuid.uuid4())[:8]
    ts = now()
    args_json = json.dumps(tool_args or {}, ensure_ascii=False)
    with connect() as conn:
        conn.execute("""
        INSERT INTO trace_events(id, session_id, event_type, title, content, tool_name, tool_args, tool_result, risk_level, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (event_id, session_id, event_type, title, content, tool_name, args_json, tool_result, risk_level, status, ts))
    AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "id": event_id,
            "ts": ts,
            "session_id": session_id,
            "event": event_type,
            "title": title,
            "content": content,
            "tool": tool_name,
            "args": tool_args or {},
            "result_summary": (tool_result or "")[:1000],
            "risk_level": risk_level,
            "status": status,
        }, ensure_ascii=False) + "\n")

def safe_path(relative_path: str) -> Path:
    base = FILES_DIR.resolve()
    target = (base / relative_path).resolve()
    if os.path.commonpath([str(base), str(target)]) != str(base):
        raise PermissionError("Path escapes workspace/files")
    return target


def get_current_time_tool() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def calculator_tool(expression: str) -> str:
    import ast
    import operator as op
    allowed = {
        ast.Add: op.add,
        ast.Sub: op.sub,
        ast.Mult: op.mul,
        ast.Div: op.truediv,
        ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod,
        ast.Pow: op.pow,
        ast.USub: op.neg,
        ast.UAdd: op.pos,
    }
    def eval_node(node):
        if isinstance(node, ast.Expression):
            return eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in allowed:
            return allowed[type(node.op)](eval_node(node.left), eval_node(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in allowed:
            return allowed[type(node.op)](eval_node(node.operand))
        raise ValueError("unsupported expression")
    tree = ast.parse(expression, mode="eval")
    return str(eval_node(tree))

def risk_for_tool(tool_name: str, args: Dict[str, Any]) -> str:
    if tool_name in {"list_files", "read_file", "get_current_time", "calculator"}:
        return "low"
    if tool_name in {"write_file", "save_memory"}:
        return "medium"
    if tool_name == "run_shell":
        command = args.get("command", "")
        dangerous = ["rm ", "sudo", "curl ", "wget ", "ssh ", "chmod", "chown", ">", "|", "&&", ";"]
        return "blocked" if any(x in command for x in dangerous) else "high"
    return "medium"

def list_files(path: str = ".") -> str:
    target = safe_path(path)
    if not target.exists():
        return f"Path not found: {path}"
    if target.is_file():
        return f"?? {target.name}"
    items = [f"{'DIR' if item.is_dir() else 'FILE'} {item.name}" for item in sorted(target.iterdir())]
    return "\n".join(items) if items else "Workspace is empty"

def read_file(path: str) -> str:
    target = safe_path(path)
    if not target.exists() or not target.is_file():
        return f"Path not found: {path}"
    text = target.read_text(encoding="utf-8", errors="replace")
    return text[:8000] + ("\n...[truncated]" if len(text) > 8000 else "")

def write_file(path: str, content: str) -> str:
    import difflib
    target = safe_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    before = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
    target.write_text(content, encoding="utf-8")
    diff = "".join(difflib.unified_diff(
        before.splitlines(True),
        content.splitlines(True),
        fromfile=f"before/{path}",
        tofile=f"after/{path}",
        lineterm="",
    ))
    if len(diff) > 1800:
        diff = diff[:1800] + "\n...[diff truncated]"
    return f"Write success: {path} (before {len(before)} chars, after {len(content)} chars)\n\nDiff:\n{diff}"

def run_shell(command: str) -> str:
    if ".." in command or command.startswith("/") or "~" in command:
        return "BLOCKED: command contains path escaping patterns"
    result = subprocess.run(command, shell=True, cwd=FILES_DIR, capture_output=True, text=True, timeout=20)
    output = f"exit_code={result.returncode}\n"
    if result.stdout:
        output += "STDOUT:\n" + result.stdout[-4000:] + "\n"
    if result.stderr:
        output += "STDERR:\n" + result.stderr[-4000:]
    return output.strip()

def save_memory(content: str, session_id: str) -> str:
    with connect() as conn:
        conn.execute("INSERT INTO memories(id, content, memory_type, source_session_id, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (str(uuid.uuid4())[:8], content, "long_term", session_id, 1, now(), now()))
    return f"Memory saved: {content}"

def execute_or_approve(session_id: str, tool_name: str, args: Dict[str, Any], reason: str) -> str:
    risk = risk_for_tool(tool_name, args)
    log_event(session_id, "tool_call", f"Tool Call: {tool_name}", reason, tool_name, args, risk_level=risk, status="pending" if risk == "high" else risk)
    if risk == "blocked":
        result = "Blocked by policy: command contains dangerous or path-escaping patterns."
        log_event(session_id, "tool_result", f"Blocked: {tool_name}", result, tool_name, args, result, risk, "blocked")
        return result
    if risk == "high":
        approval_id = str(uuid.uuid4())[:8]
        with connect() as conn:
            conn.execute("INSERT INTO approvals(id, session_id, tool_name, tool_args, reason, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (approval_id, session_id, tool_name, json.dumps(args, ensure_ascii=False), reason, risk, "pending", now(), now()))
        result = f"High-risk action is waiting for approval: {approval_id}. Please approve or reject it in Approval Queue."
        log_event(session_id, "approval", "Approval Required", result, tool_name, args, result, risk, "pending")
        return result
    if tool_name == "list_files":
        result = list_files(args.get("path", "."))
    elif tool_name == "get_current_time":
        result = get_current_time_tool()
    elif tool_name == "calculator":
        result = calculator_tool(args.get("expression", "0"))
    elif tool_name == "read_file":
        result = read_file(args.get("path", "README.md"))
    elif tool_name == "write_file":
        result = write_file(args.get("path", "note.txt"), args.get("content", ""))
    elif tool_name == "save_memory":
        result = save_memory(args.get("content", ""), session_id)
    else:
        result = f"Unknown tool: {tool_name}"
    log_event(session_id, "tool_result", f"Tool Result: {tool_name}", result[:1000], tool_name, args, result[:2000], risk, "success")
    return result


def ensure_builtin_skills() -> None:
    skill_dir = SKILLS_DIR / "summarize_workspace"
    skill_dir.mkdir(parents=True, exist_ok=True)
    manifest = skill_dir / "skill.json"
    if not manifest.exists():
        manifest.write_text(json.dumps({
            "name": "summarize_workspace",
            "description": "Inspect files in the safe workspace and generate a project summary.",
            "permissions": ["list_files", "read_file"],
            "risk": "low",
            "entry": "builtin:summarize_workspace"
        }, ensure_ascii=False, indent=2), encoding="utf-8")


def load_skills() -> list[Dict[str, Any]]:
    ensure_builtin_skills()
    skills = []
    for manifest in sorted(SKILLS_DIR.glob("*/skill.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["folder"] = manifest.parent.name
            skills.append(data)
        except Exception as exc:
            skills.append({"name": manifest.parent.name, "description": f"Invalid skill manifest: {exc}", "permissions": [], "risk": "blocked"})
    return skills


def get_skill(name: str) -> Dict[str, Any]:
    for skill in load_skills():
        if skill.get("name") == name or skill.get("folder") == name:
            return skill
    raise HTTPException(404, f"skill not found: {name}")


def run_builtin_skill(name: str, args: Dict[str, Any]) -> str:
    if name == "summarize_workspace":
        files = []
        for item in sorted(FILES_DIR.rglob("*")):
            if item.is_file():
                rel = item.relative_to(FILES_DIR).as_posix()
                text = item.read_text(encoding="utf-8", errors="replace")[:600]
                files.append(f"## {rel}\n{text}")
        if not files:
            return "Workspace has no files to summarize."
        return "Workspace summary generated by summarize_workspace skill:\n\n" + "\n\n".join(files[:8])
    return f"Unknown builtin skill: {name}"


def run_skill(session_id: str, skill_name: str, args: Dict[str, Any]) -> str:
    skill = get_skill(skill_name)
    risk = skill.get("risk", "medium")
    permissions = skill.get("permissions", [])
    log_event(session_id, "skill_call", f"Skill Call: {skill.get('name')}", skill.get("description", ""), "skill_runtime", {"skill": skill.get("name"), "permissions": permissions, "args": args}, risk_level=risk, status="running")
    if risk == "blocked":
        result = "Skill blocked by policy."
        log_event(session_id, "skill_result", "Skill Blocked", result, "skill_runtime", {"skill": skill.get("name")}, result, risk, "blocked")
        return result
    entry = skill.get("entry", "")
    if entry.startswith("builtin:"):
        result = run_builtin_skill(entry.split(":", 1)[1], args)
    else:
        result = "Only builtin skills are enabled in this MVP. External skill execution will be added with approval policy."
    log_event(session_id, "skill_result", f"Skill Result: {skill.get('name')}", result[:1200], "skill_runtime", {"skill": skill.get("name")}, result[:2000], risk, "success")
    return result



def summarize_session(session_id: str, force: bool = False) -> str:
    with connect() as conn:
        events = conn.execute("SELECT * FROM trace_events WHERE session_id=? ORDER BY created_at, rowid", (session_id,)).fetchall()
        existing = conn.execute("SELECT * FROM session_summaries WHERE session_id=?", (session_id,)).fetchone()
    if not events:
        return "No events yet."
    if existing and not force and existing["event_count"] == len(events):
        return existing["summary"]

    compact_lines = []
    for e in events[-30:]:
        content = (e["content"] or "").replace("\n", " ")[:300]
        tool = f" tool={e['tool_name']}" if e["tool_name"] else ""
        compact_lines.append(f"{e['event_type']} status={e['status']} risk={e['risk_level']}{tool}: {e['title']} {content}")
    compact = "\n".join(compact_lines)

    summary = None
    if llm_available():
        base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
        api_key = os.getenv("LLM_API_KEY", "")
        model = os.getenv("LLM_MODEL_ID", "")
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "Summarize this ClarityAgent session in Chinese. Keep it concise. Include user goal, tools used, risk/approval decisions, memory changes, and final outcome. Do not expose secrets."},
                {"role": "user", "content": compact},
            ],
            "temperature": 0,
        }
        try:
            req = urllib.request.Request(
                base_url + "/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            summary = data["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            print(f"[Summary] LLM fallback: {exc}")

    if not summary:
        tool_calls = [e for e in events if e["event_type"] in {"tool_call", "skill_call"}]
        approvals = [e for e in events if e["event_type"] in {"approval", "approval_decision"}]
        memories = [e for e in events if e["tool_name"] == "save_memory"]
        summary = (
            f"本会话共有 {len(events)} 个事件，调用工具/技能 {len(tool_calls)} 次，"
            f"审批相关事件 {len(approvals)} 个，记忆相关事件 {len(memories)} 个。"
        )

    with connect() as conn:
        conn.execute(
            "INSERT INTO session_summaries(session_id, summary, event_count, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(session_id) DO UPDATE SET summary=excluded.summary, event_count=excluded.event_count, updated_at=excluded.updated_at",
            (session_id, summary, len(events), now()),
        )
    log_event(session_id, "system_action", "Session Summary Updated", summary, risk_level="low", status="success")
    return summary


def ensure_builtin_external_tools() -> None:
    tool_dir = EXTERNAL_TOOLS_DIR / "workspace_tree"
    tool_dir.mkdir(parents=True, exist_ok=True)
    manifest = tool_dir / "tool.json"
    script = tool_dir / "run.py"
    if not manifest.exists():
        manifest.write_text(json.dumps({
            "name": "workspace_tree",
            "description": "List files in the safe workspace as a compact tree. This simulates an external MCP-style tool.",
            "permissions": ["list_files"],
            "risk": "low",
            "command": "/root/miniconda3/envs/trippilot/bin/python run.py"
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    if not script.exists():
        script.write_text("""from pathlib import Path\nbase = Path('../../files').resolve()\nfor p in sorted(base.rglob('*')):\n    rel = p.relative_to(base)\n    print(('DIR  ' if p.is_dir() else 'FILE ') + str(rel))\n""", encoding="utf-8")


def load_external_tools() -> list[Dict[str, Any]]:
    ensure_builtin_external_tools()
    tools = []
    for manifest in sorted(EXTERNAL_TOOLS_DIR.glob("*/tool.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["folder"] = manifest.parent.name
            tools.append(data)
        except Exception as exc:
            tools.append({"name": manifest.parent.name, "description": f"Invalid tool manifest: {exc}", "permissions": [], "risk": "blocked"})
    return tools


def get_external_tool(name: str) -> Dict[str, Any]:
    for tool in load_external_tools():
        if tool.get("name") == name or tool.get("folder") == name:
            return tool
    raise HTTPException(404, f"external tool not found: {name}")


def run_external_tool(session_id: str, tool_name: str, args: Dict[str, Any]) -> str:
    tool = get_external_tool(tool_name)
    risk = tool.get("risk", "medium")
    log_event(session_id, "external_tool_call", f"External Tool Call: {tool.get('name')}", tool.get("description", ""), "external_tool_runtime", {"tool": tool.get("name"), "args": args, "permissions": tool.get("permissions", [])}, risk_level=risk, status="pending" if risk == "high" else "running")
    if risk == "blocked":
        result = "External tool blocked by policy."
        log_event(session_id, "external_tool_result", "External Tool Blocked", result, "external_tool_runtime", {"tool": tool.get("name")}, result, risk, "blocked")
        return result
    if risk == "high":
        approval_id = str(uuid.uuid4())[:8]
        payload = {"external_tool": tool.get("name"), "command": tool.get("command"), "args": args}
        with connect() as conn:
            conn.execute("INSERT INTO approvals(id, session_id, tool_name, tool_args, reason, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (approval_id, session_id, "external_tool", json.dumps(payload, ensure_ascii=False), tool.get("description", "External tool execution"), risk, "pending", now(), now()))
        result = f"High-risk external tool is waiting for approval: {approval_id}."
        log_event(session_id, "approval", "External Tool Approval Required", result, "external_tool_runtime", payload, result, risk, "pending")
        return result

    command = tool.get("command", "")
    if not command:
        return "External tool has no command."
    result = subprocess.run(command, shell=True, cwd=EXTERNAL_TOOLS_DIR / tool["folder"], capture_output=True, text=True, timeout=30)
    output = f"exit_code={result.returncode}\n"
    if result.stdout:
        output += "STDOUT:\n" + result.stdout[-4000:] + "\n"
    if result.stderr:
        output += "STDERR:\n" + result.stderr[-4000:]
    log_event(session_id, "external_tool_result", f"External Tool Result: {tool.get('name')}", output[:1200], "external_tool_runtime", {"tool": tool.get("name")}, output[:2000], risk, "success" if result.returncode == 0 else "error")
    return output.strip()

def build_session_report(session_id: str) -> str:
    with connect() as conn:
        session = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        events = conn.execute("SELECT * FROM trace_events WHERE session_id=? ORDER BY created_at, rowid", (session_id,)).fetchall()
        memories = conn.execute("SELECT * FROM memories WHERE source_session_id=? ORDER BY created_at", (session_id,)).fetchall()
        approvals = conn.execute("SELECT * FROM approvals WHERE session_id=? ORDER BY created_at", (session_id,)).fetchall()
    if not session:
        raise HTTPException(404, "session not found")
    summary = summarize_session(session_id)
    lines = [
        f"# ClarityAgent Session Report",
        "",
        f"- Session: `{session_id}`",
        f"- Title: {session['title']}",
        f"- Created at: {session['created_at']}",
        f"- Events: {len(events)}",
        f"- Memories created: {len(memories)}",
        f"- Approvals: {len(approvals)}",
        "",
        "## Session Summary",
        summary,
        "",
        "## Timeline",
    ]
    for e in events:
        lines.append(f"\n### {e['created_at']} · {e['event_type']} · {e['status']} · risk={e['risk_level']}")
        lines.append(f"**{e['title']}**")
        if e['content']:
            lines.append(str(e['content'])[:1200])
        if e['tool_name']:
            lines.append(f"- tool: `{e['tool_name']}`")
            lines.append(f"- args: `{e['tool_args']}`")
    if memories:
        lines.append("\n## Memory Changes")
        for m in memories:
            lines.append(f"- {m['content']} ({m['created_at']})")
    if approvals:
        lines.append("\n## Approval Decisions")
        for a in approvals:
            lines.append(f"- {a['tool_name']} · {a['risk_level']} · {a['status']} · {a['created_at']}")
    return "\n".join(lines)



def llm_available() -> bool:
    return bool(os.getenv("LLM_API_KEY") and os.getenv("LLM_BASE_URL") and os.getenv("LLM_MODEL_ID"))


def route_with_llm(message: str) -> Optional[Dict[str, Any]]:
    """Route natural language to a safe action using the shared TripPilot LLM config.

    Returns a dict like {"action": "read_file", "args": {...}}.
    This function is intentionally narrow: the model chooses only among existing safe actions.
    """
    if not llm_available():
        return None
    base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
    api_key = os.getenv("LLM_API_KEY", "")
    model = os.getenv("LLM_MODEL_ID", "")
    url = base_url + "/chat/completions"
    system = (
        "You are the intent router for ClarityAgent. "
        "Return ONLY valid compact JSON, no markdown. "
        "Allowed actions: list_files, read_file, write_file, run_shell, save_memory, run_skill, run_external_tool, get_current_time, calculator. "
        "For read_file use args {path}. For run_shell use args {command}. "
        "For save_memory use args {content}. For run_skill use args {skill_name}. "
        "For write_file use args {path, content}. For run_skill use args {skill_name}. For run_external_tool use args {tool_name}. For calculator use args {expression}. get_current_time uses empty args. "
        "If unsure, use list_files. Never invent actions."
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": message},
        ],
        "temperature": 0,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.lower().startswith("json"):
                content = content[4:].strip()
        routed = json.loads(content)
        if routed.get("action") not in {"list_files", "read_file", "write_file", "run_shell", "save_memory", "run_skill", "run_external_tool", "get_current_time", "calculator"}:
            return None
        routed.setdefault("args", {})
        return routed
    except Exception as exc:
        print(f"[LLM Router] fallback to rules: {exc}")
        return None


def execute_action(session_id: str, action: str, args: Dict[str, Any], source: str = "rule") -> str:
    log_event(session_id, "agent_plan", "Intent Routed", f"source={source}, action={action}, args={json.dumps(args, ensure_ascii=False)}")
    if action == "list_files":
        result = execute_or_approve(session_id, "list_files", {"path": args.get("path", ".")}, "Inspect safe workspace.")
        return "I inspected the safe workspace first:\n" + result
    if action == "get_current_time":
        result = execute_or_approve(session_id, "get_current_time", {}, "Get current system time.")
        return "Current time: " + result
    if action == "calculator":
        result = execute_or_approve(session_id, "calculator", {"expression": args.get("expression", "0")}, "Calculate a math expression.")
        return "Calculation result: " + result
    if action == "read_file":
        result = execute_or_approve(session_id, "read_file", {"path": args.get("path", "README.md")}, "Read a workspace file.")
        return f"Read result:\n{result[:1500]}"
    if action == "write_file":
        result = execute_or_approve(
            session_id,
            "write_file",
            {"path": args.get("path", "hello.txt"), "content": args.get("content", "Hello from ClarityAgent!\n")},
            "Write a workspace file.",
        )
        return result
    if action == "run_shell":
        result = execute_or_approve(session_id, "run_shell", {"command": args.get("command", "ls -la")}, "Shell execution requires approval.")
        return result
    if action == "save_memory":
        result = execute_or_approve(session_id, "save_memory", {"content": args.get("content", "")}, "Save long-term memory.")
        return "Saved this item into Memory Viewer.\n" + result
    if action == "run_skill":
        skill_name = args.get("skill_name", "summarize_workspace")
        return run_skill(session_id, skill_name, args)
    if action == "run_external_tool":
        tool_name = args.get("tool_name", "workspace_tree")
        return run_external_tool(session_id, tool_name, args)
    result = execute_or_approve(session_id, "list_files", {"path": "."}, "Fallback action.")
    return "I inspected the safe workspace first:\n" + result

def mini_agent(session_id: str, message: str) -> str:
    log_event(session_id, "user_message", "User Message", message)
    lower = message.lower().strip()
    log_event(session_id, "agent_plan", "Agent Plan", "Parse user intent, choose a safe tool, and route high-risk actions to approval.")

    # Deterministic priority for high-signal commands, then LLM router for fuzzy language.
    if any(x in lower for x in ["external tool", "workspace tree", "mcp tool"]) or any(x in message for x in ["外部工具", "工具树", "工作区树"]):
        answer = execute_action(session_id, "run_external_tool", {"tool_name": "workspace_tree"}, source="priority-rule")
        log_event(session_id, "assistant_message", "Assistant Answer", answer)
        return answer
    if any(x in lower for x in ["time", "current time"]) or any(x in message for x in ["几点", "时间", "当前时间"]):
        answer = execute_action(session_id, "get_current_time", {}, source="priority-rule")
        log_event(session_id, "assistant_message", "Assistant Answer", answer)
        return answer
    if any(x in lower for x in ["calculate", "calculator", "calc"]):
        expr = lower.replace("calculate", "").replace("calculator", "").replace("calc", "").strip(" :") or "0"
        answer = execute_action(session_id, "calculator", {"expression": expr}, source="priority-rule")
        log_event(session_id, "assistant_message", "Assistant Answer", answer)
        return answer
    if any(x in lower for x in ["summarize", "summary"]) or any(x in message for x in ["总结", "概括", "分析工作区"]):
        answer = execute_action(session_id, "run_skill", {"skill_name": "summarize_workspace"}, source="priority-rule")
        log_event(session_id, "assistant_message", "Assistant Answer", answer)
        return answer

    routed = route_with_llm(message)
    if routed:
        answer = execute_action(session_id, routed.get("action", "list_files"), routed.get("args", {}), source="llm")
        log_event(session_id, "assistant_message", "Assistant Answer", answer)
        return answer

    zh_remember = "\u8bb0\u4f4f" in message or "\u4fdd\u5b58\u8bb0\u5fc6" in message
    zh_read = "\u8bfb\u53d6" in message or "\u770b\u4e00\u4e0b" in message
    zh_write = "\u5199" in message or "\u521b\u5efa\u6587\u4ef6" in message
    zh_run = "\u8fd0\u884c" in message or "\u6267\u884c" in message
    zh_skill = "\u603b\u7ed3\u5de5\u4f5c\u533a" in message or "\u8fd0\u884c\u6280\u80fd" in message

    if "remember" in lower or lower.startswith("memory") or "save memory" in lower or zh_remember:
        content = message
        for prefix in ["remember", "memory", "save memory", "\u8bb0\u4f4f", "\u4fdd\u5b58\u8bb0\u5fc6"]:
            if content.startswith(prefix):
                content = content[len(prefix):].strip(" :\uff1a")
                break
        result = execute_or_approve(session_id, "save_memory", {"content": content}, "User asked the agent to save long-term memory.")
        answer = "Saved this item into Memory Viewer.\n" + result
    elif "read" in lower or zh_read:
        path = "README.md"
        parts = message.replace(",", " ").replace("\uff0c", " ").replace("\u3002", " ").split()
        for token in parts:
            if "." in token and not token.startswith("http"):
                path = token.strip("`'\\\"")
        result = execute_or_approve(session_id, "read_file", {"path": path}, "The agent needs to read a workspace file to answer the user.")
        answer = f"Read result:\n{result[:1500]}"
    elif "write" in lower or "create file" in lower or zh_write:
        result = execute_or_approve(
            session_id,
            "write_file",
            {"path": "hello.txt", "content": "Hello from ClarityAgent!\nThis file was created through the safe workspace tool.\n"},
            "User asked the agent to write a demo file. This is a medium-risk action and is traced.",
        )
        answer = result
    elif "summarize workspace" in lower or "project summary" in lower or "run skill" in lower or zh_skill:
        result = run_skill(session_id, "summarize_workspace", {})
        answer = result
    elif lower.startswith("run ") or lower.startswith("shell ") or "run shell" in lower or zh_run:
        command = message.strip()
        if command.lower().startswith("run shell"):
            command = command[9:].strip()
        elif command.lower().startswith("run "):
            command = command[4:].strip()
        elif command.lower().startswith("shell "):
            command = command[6:].strip()
        for prefix in ["\u8fd0\u884c", "\u6267\u884c", "\u547d\u4ee4"]:
            if command.startswith(prefix):
                command = command[len(prefix):].strip(" :\uff1a")
        command = command or "ls -la"
        result = execute_or_approve(session_id, "run_shell", {"command": command}, "User requested shell execution. This high-risk action requires approval.")
        answer = result
    else:
        result = execute_or_approve(session_id, "list_files", {"path": "."}, "Default action: inspect the safe workspace before doing anything else.")
        answer = "I inspected the safe workspace first:\n" + result

    log_event(session_id, "assistant_message", "Assistant Answer", answer)
    return answer

@app.on_event("startup")
def on_startup() -> None:
    init_db()
    ensure_builtin_skills()
    ensure_builtin_external_tools()

@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")

@app.get("/api/health")
def health():
    return {"status": "healthy", "name": "ClarityAgent", "workspace": str(FILES_DIR), "llm_router": "enabled" if llm_available() else "disabled", "llm_model": os.getenv("LLM_MODEL_ID", "")}

@app.post("/api/chat")
def chat(req: ChatRequest):
    session_id = req.session_id or create_session(req.message)
    answer = mini_agent(session_id, req.message)
    return {"session_id": session_id, "answer": answer}

@app.get("/api/sessions")
def sessions():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM sessions ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.get("/api/sessions/{session_id}/trace")
def trace(session_id: str):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM trace_events WHERE session_id=? ORDER BY created_at, rowid", (session_id,)).fetchall()
    return [row_to_dict(r) for r in rows]

@app.get("/api/memories")
def memories():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM memories ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/api/memories")
def add_memory(req: MemoryRequest):
    memory_id = str(uuid.uuid4())[:8]
    with connect() as conn:
        conn.execute("INSERT INTO memories(id, content, memory_type, source_session_id, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (memory_id, req.content, "long_term", req.source_session_id, 1, now(), now()))
    return {"id": memory_id, "content": req.content}

@app.patch("/api/memories/{memory_id}/toggle")
def toggle_memory(memory_id: str):
    with connect() as conn:
        row = conn.execute("SELECT enabled FROM memories WHERE id=?", (memory_id,)).fetchone()
        if not row:
            raise HTTPException(404, "memory not found")
        enabled = 0 if row["enabled"] else 1
        conn.execute("UPDATE memories SET enabled=?, updated_at=? WHERE id=?", (enabled, now(), memory_id))
    return {"id": memory_id, "enabled": enabled}



@app.get("/api/audit/recent")
def recent_audit(limit: int = 50):
    if not AUDIT_LOG.exists():
        return []
    lines = AUDIT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except Exception:
            pass
    return events


@app.get("/api/external-tools")
def external_tools():
    return load_external_tools()

@app.post("/api/external-tools/{tool_name}/run")
def api_run_external_tool(tool_name: str, req: ExternalToolRunRequest):
    session_id = req.session_id or create_session(f"Run external tool: {tool_name}")
    result = run_external_tool(session_id, tool_name, req.args or {})
    log_event(session_id, "assistant_message", "Assistant Answer", result)
    return {"session_id": session_id, "result": result}

@app.get("/api/skills")
def skills():
    return load_skills()

@app.post("/api/skills/{skill_name}/run")
def api_run_skill(skill_name: str, req: SkillRunRequest):
    session_id = req.session_id or create_session(f"Run skill: {skill_name}")
    result = run_skill(session_id, skill_name, req.args or {})
    log_event(session_id, "assistant_message", "Assistant Answer", result)
    return {"session_id": session_id, "result": result}


@app.get("/api/sessions/{session_id}/summary")
def session_summary(session_id: str, force: bool = False):
    return {"session_id": session_id, "summary": summarize_session(session_id, force=force)}

@app.get("/api/sessions/{session_id}/report")
def session_report(session_id: str):
    return {"session_id": session_id, "markdown": build_session_report(session_id)}

@app.get("/api/approvals")
def approvals():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM approvals ORDER BY created_at DESC").fetchall()
    return [row_to_dict(r) for r in rows]

@app.post("/api/approvals/{approval_id}/decision")
def decide_approval(approval_id: str, decision: ApprovalDecision):
    with connect() as conn:
        row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if not row:
            raise HTTPException(404, "approval not found")
        if row["status"] != "pending":
            raise HTTPException(400, "approval already decided")
        args = json.loads(row["tool_args"])
        if decision.approved:
            result = run_shell(args.get("command", "")) if row["tool_name"] == "run_shell" else "approved but no executor"
            status = "approved"
        else:
            result = "User rejected this high-risk action."
            status = "rejected"
        conn.execute("UPDATE approvals SET status=?, result=?, updated_at=? WHERE id=?", (status, result, now(), approval_id))
    log_event(row["session_id"], "approval_decision", f"Approval {status}", result, row["tool_name"], args, result, row["risk_level"], status)
    return {"id": approval_id, "status": status, "result": result}
