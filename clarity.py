#!/usr/bin/env python3
"""ClarityAgent CLI.

A terminal interface for the ClarityAgent web/backend service.
It provides chat, monitoring, memory, approval, skill, report, and server commands.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("CLARITY_BASE_URL", "http://127.0.0.1:8010")
PROJECT_ROOT = Path(__file__).resolve().parent


def request(method: str, path: str, data: dict[str, Any] | None = None) -> Any:
    body = None
    headers = {"Content-Type": "application/json"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = Request(BASE_URL + path, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {exc.code}: {text}")
    except URLError as exc:
        raise SystemExit(
            "Cannot connect to ClarityAgent backend.\n"
            "Start it with: ./start.sh\n"
            f"Base URL: {BASE_URL}\n"
            f"Error: {exc}"
        )


def print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_health(_: argparse.Namespace) -> None:
    print_json(request("GET", "/api/health"))


def cmd_serve(args: argparse.Namespace) -> None:
    host = args.host
    port = args.port
    cmd = [
        "/root/miniconda3/envs/trippilot/bin/python",
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    print(f"Starting ClarityAgent backend at http://{host}:{port}")
    os.chdir(PROJECT_ROOT)
    os.execv(cmd[0], cmd)


def cmd_chat(args: argparse.Namespace) -> None:
    session_id = args.session
    if args.message:
        res = request("POST", "/api/chat", {"message": " ".join(args.message), "session_id": session_id})
        print(f"session: {res['session_id']}")
        print(res["answer"])
        return

    print("ClarityAgent CLI Chat")
    print("Commands: /exit, /trace, /sessions, /memories, /approvals")
    print("Demo prompts: list files | read README.md | write a file | run ls -la | run skill summarize workspace")
    while True:
        try:
            msg = input("clarity> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not msg:
            continue
        if msg in {"/exit", "/quit"}:
            break
        if msg == "/trace":
            if not session_id:
                print("No active session yet.")
            else:
                print_trace(session_id)
            continue
        if msg == "/sessions":
            cmd_sessions(args)
            continue
        if msg == "/memories":
            cmd_memories(argparse.Namespace(action="list", content=None, memory_id=None))
            continue
        if msg == "/approvals":
            cmd_approvals(argparse.Namespace(action="list", approval_id=None))
            continue
        res = request("POST", "/api/chat", {"message": msg, "session_id": session_id})
        session_id = res["session_id"]
        print(f"\n[{session_id}] {res['answer']}\n")


def cmd_sessions(_: argparse.Namespace) -> None:
    rows = request("GET", "/api/sessions")
    for s in rows:
        print(f"{s['id']}  {s['created_at']}  {s['title']}")


def print_trace(session_id: str) -> None:
    rows = request("GET", f"/api/sessions/{session_id}/trace")
    for e in rows:
        risk = e.get("risk_level") or "low"
        status = e.get("status") or "success"
        print(f"\n[{e['created_at']}] {e['event_type']} status={status} risk={risk}")
        print(f"  {e['title']}")
        if e.get("content"):
            print("  " + str(e["content"]).replace("\n", "\n  ")[:1200])
        if e.get("tool_name"):
            print(f"  tool: {e['tool_name']}")
            print(f"  args: {json.dumps(e.get('tool_args'), ensure_ascii=False)}")


def cmd_trace(args: argparse.Namespace) -> None:
    print_trace(args.session_id)


def cmd_monitor(args: argparse.Namespace) -> None:
    print("Monitoring latest sessions. Ctrl+C to stop.")
    seen: set[str] = set()
    try:
        while True:
            sessions = request("GET", "/api/sessions")
            if sessions:
                sid = sessions[0]["id"]
                events = request("GET", f"/api/sessions/{sid}/trace")
                for e in events:
                    if e["id"] in seen:
                        continue
                    seen.add(e["id"])
                    print(f"[{e['created_at']}] {sid} {e['event_type']} {e['title']} risk={e.get('risk_level')}")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nmonitor stopped")


def cmd_memories(args: argparse.Namespace) -> None:
    if args.action == "list":
        rows = request("GET", "/api/memories")
        for m in rows:
            state = "enabled" if m["enabled"] else "disabled"
            print(f"{m['id']}  {state}  source={m.get('source_session_id') or 'manual'}  {m['content']}")
    elif args.action == "add":
        if not args.content:
            raise SystemExit("memory add requires content")
        res = request("POST", "/api/memories", {"content": " ".join(args.content)})
        print_json(res)
    elif args.action == "toggle":
        if not args.memory_id:
            raise SystemExit("memory toggle requires memory_id")
        print_json(request("PATCH", f"/api/memories/{args.memory_id}/toggle"))


def cmd_approvals(args: argparse.Namespace) -> None:
    if args.action == "list":
        rows = request("GET", "/api/approvals")
        for a in rows:
            print(f"{a['id']}  {a['status']}  risk={a['risk_level']}  tool={a['tool_name']}  args={json.dumps(a['tool_args'], ensure_ascii=False)}")
    elif args.action in {"approve", "reject"}:
        if not args.approval_id:
            raise SystemExit(f"approval {args.action} requires approval_id")
        res = request(
            "POST",
            f"/api/approvals/{args.approval_id}/decision",
            {"approved": args.action == "approve"},
        )
        print_json(res)



def cmd_external_tool(args: argparse.Namespace) -> None:
    if args.action == "list":
        rows = request("GET", "/api/external-tools")
        for t in rows:
            perms = ",".join(t.get("permissions") or [])
            print(f"{t['name']}  risk={t.get('risk')}  permissions=[{perms}]  {t.get('description')}")
    elif args.action == "run":
        if not args.tool_name:
            raise SystemExit("external-tool run requires tool_name")
        res = request("POST", f"/api/external-tools/{args.tool_name}/run", {"session_id": args.session, "args": {}})
        print(f"session: {res['session_id']}")
        print(res["result"])

def cmd_skills(args: argparse.Namespace) -> None:
    if args.action == "list":
        rows = request("GET", "/api/skills")
        for s in rows:
            perms = ",".join(s.get("permissions") or [])
            print(f"{s['name']}  risk={s.get('risk')}  permissions=[{perms}]  {s.get('description')}")
    elif args.action == "run":
        if not args.skill_name:
            raise SystemExit("skill run requires skill_name")
        res = request("POST", f"/api/skills/{args.skill_name}/run", {"session_id": args.session, "args": {}})
        print(f"session: {res['session_id']}")
        print(res["result"])



def cmd_summary(args: argparse.Namespace) -> None:
    path = f"/api/sessions/{args.session_id}/summary"
    if args.force:
        path += "?force=true"
    res = request("GET", path)
    print(res["summary"])

def cmd_report(args: argparse.Namespace) -> None:
    res = request("GET", f"/api/sessions/{args.session_id}/report")
    markdown = res["markdown"]
    if args.output:
        Path(args.output).write_text(markdown, encoding="utf-8")
        print(f"report written to {args.output}")
    else:
        print(markdown)



def tasks_file() -> Path:
    path = PROJECT_ROOT / "workspace" / "data" / "tasks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("[]", encoding="utf-8")
    return path


def load_tasks() -> list[dict[str, Any]]:
    return json.loads(tasks_file().read_text(encoding="utf-8") or "[]")


def save_tasks(tasks: list[dict[str, Any]]) -> None:
    tasks_file().write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_config(args: argparse.Namespace) -> None:
    if args.action == "show":
        print(f"CLARITY_BASE_URL={BASE_URL}")
        print(f"PROJECT_ROOT={PROJECT_ROOT}")
    elif args.action == "set-base-url":
        if not args.value:
            raise SystemExit("config set-base-url requires value")
        env_path = PROJECT_ROOT / ".env.cli"
        env_path.write_text(f"CLARITY_BASE_URL={args.value}\n", encoding="utf-8")
        print(f"written {env_path}; use: export CLARITY_BASE_URL={args.value}")


def cmd_tasks(args: argparse.Namespace) -> None:
    tasks = load_tasks()
    if args.action == "list":
        if not tasks:
            print("no tasks")
            return
        for t in tasks:
            print(f"{t['id']}  {t['status']}  {t['target_time']}  {t['description']}")
    elif args.action == "add":
        if not args.target_time or not args.description:
            raise SystemExit("task add requires target_time and description")
        import uuid
        task = {
            "id": str(uuid.uuid4())[:8],
            "target_time": args.target_time,
            "description": " ".join(args.description),
            "status": "pending",
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        tasks.append(task)
        save_tasks(tasks)
        print_json(task)
    elif args.action == "delete":
        if not args.task_id:
            raise SystemExit("task delete requires task_id")
        before = len(tasks)
        tasks = [t for t in tasks if t["id"] != args.task_id]
        save_tasks(tasks)
        print(f"deleted {before - len(tasks)} task(s)")
    elif args.action == "check":
        from datetime import datetime
        now_dt = datetime.now()
        changed = False
        for t in tasks:
            if t.get("status") != "pending":
                continue
            try:
                target = datetime.strptime(t["target_time"], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                print(f"invalid time: {t['id']} {t['target_time']}")
                continue
            if now_dt >= target:
                print(f"DUE {t['id']}: {t['description']}")
                t["status"] = "triggered"
                changed = True
        if changed:
            save_tasks(tasks)
        else:
            print("no due tasks")


def cmd_heartbeat(args: argparse.Namespace) -> None:
    print(f"ClarityAgent heartbeat started. interval={args.interval}s. Ctrl+C to stop.")
    try:
        while True:
            from datetime import datetime
            tasks = load_tasks()
            now_dt = datetime.now()
            changed = False
            for t in tasks:
                if t.get("status") != "pending":
                    continue
                try:
                    target = datetime.strptime(t["target_time"], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                if now_dt >= target:
                    msg = f"[heartbeat] {t['description']}"
                    print(f"DUE {t['id']}: {t['description']}")
                    try:
                        res = request("POST", "/api/chat", {"message": msg, "session_id": None})
                        print(f"session={res['session_id']} answer={res['answer'][:200]}")
                    except SystemExit as exc:
                        print(exc)
                    t["status"] = "triggered"
                    t["triggered_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    changed = True
            if changed:
                save_tasks(tasks)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nheartbeat stopped")


def cmd_config_wizard(_: argparse.Namespace) -> None:
    print("ClarityAgent config wizard")
    base = input(f"Backend Base URL [{BASE_URL}]: ").strip() or BASE_URL
    env_path = PROJECT_ROOT / ".env.cli"
    env_path.write_text(f"CLARITY_BASE_URL={base}\n", encoding="utf-8")
    print(f"Saved CLI config to {env_path}")
    print(f"For current shell, run: export CLARITY_BASE_URL={base}")


def cmd_audit(args: argparse.Namespace) -> None:
    rows = request("GET", f"/api/audit/recent?limit={args.limit}")
    for e in rows:
        print(f"[{e.get('ts')}] {e.get('session_id')} {e.get('event')} {e.get('status')} risk={e.get('risk_level')} tool={e.get('tool')} {e.get('title')}")

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clarity", description="ClarityAgent terminal interface")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="start backend server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8010)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("health", help="check backend health")
    p.set_defaults(func=cmd_health)

    p = sub.add_parser("chat", help="interactive chat or one-shot message")
    p.add_argument("message", nargs=argparse.REMAINDER)
    p.add_argument("--session")
    p.set_defaults(func=cmd_chat)

    p = sub.add_parser("sessions", help="list sessions")
    p.set_defaults(func=cmd_sessions)

    p = sub.add_parser("trace", help="show session trace")
    p.add_argument("session_id")
    p.set_defaults(func=cmd_trace)

    p = sub.add_parser("monitor", help="stream trace events")
    p.add_argument("--interval", type=float, default=1.0)
    p.set_defaults(func=cmd_monitor)

    p = sub.add_parser("memory", help="manage memories")
    p.add_argument("action", choices=["list", "add", "toggle"])
    p.add_argument("memory_id", nargs="?")
    p.add_argument("content", nargs="*")
    p.set_defaults(func=cmd_memories)

    p = sub.add_parser("approval", help="manage approvals")
    p.add_argument("action", choices=["list", "approve", "reject"])
    p.add_argument("approval_id", nargs="?")
    p.set_defaults(func=cmd_approvals)

    p = sub.add_parser("skill", help="manage skills")
    p.add_argument("action", choices=["list", "run"])
    p.add_argument("skill_name", nargs="?")
    p.add_argument("--session")
    p.set_defaults(func=cmd_skills)


    p = sub.add_parser("external-tool", help="manage MCP-style external tools")
    p.add_argument("action", choices=["list", "run"])
    p.add_argument("tool_name", nargs="?")
    p.add_argument("--session")
    p.set_defaults(func=cmd_external_tool)

    p = sub.add_parser("summary", help="generate or show session summary")
    p.add_argument("session_id")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("report", help="export session report")
    p.add_argument("session_id")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_report)


    p = sub.add_parser("config", help="show or set CLI config")
    p.add_argument("action", choices=["show", "set-base-url"])
    p.add_argument("value", nargs="?")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("task", help="manage local scheduled tasks")
    p.add_argument("action", choices=["list", "add", "delete", "check"])
    p.add_argument("target_time", nargs="?")
    p.add_argument("task_id", nargs="?")
    p.add_argument("description", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_tasks)


    p = sub.add_parser("heartbeat", help="run background task heartbeat loop")
    p.add_argument("--interval", type=float, default=5.0)
    p.set_defaults(func=cmd_heartbeat)


    p = sub.add_parser("audit", help="show recent JSONL audit events")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("config-wizard", help="interactive CLI config wizard")
    p.set_defaults(func=cmd_config_wizard)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
