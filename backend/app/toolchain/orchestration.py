"""The agent-orchestration tools, after Hermes Agent: `todo` (a plan the agent keeps), `clarify` (questions to the user), `execute_code` (a Python script that calls the tools in a loop,
so many steps cost one turn) and `delegate_task` (isolated subagents). This module holds their pure parts: the plan, the question format, the script's RPC prelude and the limits; the
tools themselves are in engine.py (they need the permission checks) and the subagent loop in agents/engine.py."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

# ---- limits (the numbers Hermes documents where it does; the rest are Zeus-Agent's own)
TODO_MAX = 40
TODO_STATUSES = ("pending", "in_progress", "completed", "cancelled")
CLARIFY_MAX_QUESTIONS = 5
CLARIFY_MAX_CHOICES = 4
CLARIFY_TIMEOUT = 900                                  # seconds the user has to answer
CODE_TIMEOUT, CODE_MAX_TIMEOUT = 120, 300
CODE_OUTPUT_CHARS = 50_000
CODE_MAX_TOOL_CALLS = 50
CODE_TOOLS = ("read_file", "list_files", "search_files", "create_file", "edit_file", "run_command", "git_status", "git_diff")     # what a script may call: never itself, never the user
DELEGATE_MAX_TASKS = 3                                 # subagents at once
DELEGATE_MAX_STEPS = 14                                # model turns per subagent
DELEGATE_NO = ("delegate_task", "clarify", "todo", "memory", "remember", "save_skill", "skill_patch", "execute_code")      # a subagent cannot ask the user, plan for the parent, learn, or delegate again
DELEGATE_ROLES = {"explore": ("list_files", "read_file", "search_files", "git_status", "git_diff", "search_history", "use_skill"),
                  "write": ("list_files", "read_file", "search_files", "create_file", "edit_file", "git_status", "git_diff", "use_skill"),
                  "full": ("list_files", "read_file", "search_files", "create_file", "edit_file", "delete_file", "run_command", "git_status", "git_diff", "use_skill")}


# ---------------------------------------------------------------- todo
def clean_todos(items, previous: list[dict], merge: bool) -> list[dict]:
    """The plan after a `todo` call. merge=false replaces it; merge=true updates the items with the same id and adds the new ones. Raises ValueError with a message the model can act on."""
    if not isinstance(items, list):
        raise ValueError("todos must be a list of {id, content, status}")
    out = {t["id"]: dict(t) for t in previous} if merge else {}
    order = [t["id"] for t in previous] if merge else []
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise ValueError(f"item {i + 1} must be an object with id, content and status")
        tid = str(raw.get("id") or (len(order) + 1)).strip()[:24]
        old = out.get(tid, {})
        content = str(raw.get("content") if raw.get("content") is not None else old.get("content", "")).strip()[:300]
        status = str(raw.get("status") or old.get("status") or "pending").strip().lower().replace(" ", "_")
        if not content:
            raise ValueError(f"item '{tid}' has no content")
        if status not in TODO_STATUSES:
            raise ValueError(f"item '{tid}': status must be one of {', '.join(TODO_STATUSES)}")
        parent = str(raw.get("parent") or old.get("parent") or "").strip()[:24]
        if parent == tid:
            parent = ""
        if tid not in out:
            order.append(tid)
        out[tid] = {"id": tid, "content": content, "status": status, **({"parent": parent} if parent else {})}
    todos = [out[t] for t in order if t in out]
    if len(todos) > TODO_MAX:
        raise ValueError(f"at most {TODO_MAX} items")
    ids = {t["id"] for t in todos}
    for t in todos:
        if t.get("parent") and t["parent"] not in ids:
            t.pop("parent")
    if sum(t["status"] == "in_progress" for t in todos) > 1:
        raise ValueError("only one item can be in_progress at a time: finish or change the current one first")
    return todos


def todo_text(todos: list[dict]) -> str:
    if not todos:
        return "The task list is empty."
    mark = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]", "cancelled": "[-]"}
    kids: dict[str, list] = {}
    for t in todos:
        kids.setdefault(t.get("parent", ""), []).append(t)
    lines: list[str] = []

    def walk(parent: str, depth: int) -> None:
        for t in kids.get(parent, []):
            lines.append(f"{'  ' * depth}{mark[t['status']]} {t['id']}. {t['content']}")
            walk(t["id"], depth + 1)
    walk("", 0)
    done = sum(t["status"] in ("completed", "cancelled") for t in todos)
    return "\n".join(lines) + f"\n({done}/{len(todos)} done)"


# ---------------------------------------------------------------- clarify
def clean_questions(raw) -> list[dict]:
    """1 to 5 questions, each with up to 4 choices (a free-text 'Other' is always possible) and multi_select; no choices = open question."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("questions must be a list of 1 to 5 items like {\"question\": \"...\", \"choices\": [\"a\", \"b\"], \"multi_select\": false}")
    out = []
    for i, q in enumerate(raw[:CLARIFY_MAX_QUESTIONS]):
        if isinstance(q, str):
            q = {"question": q}
        if not isinstance(q, dict) or not str(q.get("question", "")).strip():
            raise ValueError(f"question {i + 1} has no text")
        choices = q.get("choices") or []
        if isinstance(choices, str):
            choices = [c.strip() for c in re.split(r"[;\n|]", choices) if c.strip()]
        choices = [str(c).strip()[:120] for c in choices if str(c).strip()][:CLARIFY_MAX_CHOICES]
        out.append({"question": str(q["question"]).strip()[:400], "choices": choices, "multi_select": bool(q.get("multi_select")) and len(choices) > 1})
    return out


def answers_text(questions: list[dict], outcome: str, responses: list[dict]) -> str:
    if outcome != "submitted":
        return {"cancelled": "The user cancelled: they do not want to answer. Continue with your best judgment and say what you assumed.",
                "timed_out": f"[the user did not respond within {CLARIFY_TIMEOUT // 60} minutes] Continue with your best judgment and say what you assumed.",
                "undelivered": "The question could not be shown to anyone. Continue with your best judgment and say what you assumed."}.get(outcome, outcome)
    lines = []
    for q, r in zip(questions, responses):
        lines.append(f"Q: {q['question']}\nA: " + (r["user_response"] if r["status"] == "answered" else f"({r['status']})"))
    return "The user answered:\n\n" + "\n\n".join(lines)


def parse_answers(questions: list[dict], decision: str) -> tuple[str, list[dict]]:
    """The user's reply (what the UI sends back) as (outcome, responses). A reply that is not JSON is taken as the answer to the first question."""
    if decision in ("reject", "cancelled"):
        return "cancelled", []
    try:
        data = json.loads(decision)
    except ValueError:
        data = [decision]
    if isinstance(data, dict):
        data = data.get("answers", [])
    out = []
    for i, q in enumerate(questions):
        a = data[i] if i < len(data) else None
        if isinstance(a, list):
            a = ", ".join(str(x) for x in a if str(x).strip())
        a = str(a).strip() if a is not None else ""
        out.append({"question": q["question"], "status": "answered" if a else "skipped", "user_response": a[:2000]})
    return "submitted", out


# ---------------------------------------------------------------- execute_code
PRELUDE = '''
import os as _os, json as _json, sys as _sys

class Result(str):
    """What a tool returns: the text, and .ok (False when the tool refused or failed)."""
    ok = True

_w, _r = [int(x) for x in _os.environ["ZEUS_RPC"].split(",")]
_wf, _rf = _os.fdopen(_w, "w", buffering=1), _os.fdopen(_r, "r")

def _call(name, **args):
    _wf.write(_json.dumps({"tool": name, "args": args}) + "\\n")
    msg = _json.loads(_rf.readline() or "{}")
    res = Result(msg.get("output", "the tool call was not answered"))
    res.ok = bool(msg.get("ok"))
    return res

def read_file(path): return _call("read_file", path=path)
def list_files(path=".", recursive=False): return _call("list_files", path=path, recursive=recursive)
def search_files(pattern, path=".", glob=""): return _call("search_files", pattern=pattern, path=path, glob=glob)
def create_file(path, content, reason=""): return _call("create_file", path=path, content=content, reason=reason)
def edit_file(path, old_str, new_str, reason=""): return _call("edit_file", path=path, old_str=old_str, new_str=new_str, reason=reason)
def run_command(command, reason=""): return _call("run_command", command=command, reason=reason)
def git_status(): return _call("git_status")
def git_diff(path=""): return _call("git_diff", path=path)
'''

DESCRIBE = ("Run a Python script that can call this project's tools as functions: read_file(path), list_files(path='.', recursive=False), search_files(pattern, path='.', glob=''), "
            "create_file(path, content), edit_file(path, old_str, new_str), run_command(command), git_status(), git_diff(path). Each returns the tool's text (str) with an .ok flag, and each goes "
            "through the same permission checks as a direct call. Use it when a job needs 3 or more tool calls with logic in between (loops, filtering, counting, bulk edits): print() what you "
            f"want back, only the printed output returns to the conversation (at most {CODE_OUTPUT_CHARS:,} characters, {CODE_MAX_TOOL_CALLS} tool calls, {CODE_MAX_TIMEOUT} seconds).")


def python_for(root: Path) -> str:
    for cand in (root / ".venv" / "bin" / "python", root / "venv" / "bin" / "python"):
        if cand.is_file():
            return str(cand)
    return shutil.which("python3") or sys.executable


def script_env() -> dict:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TERM", "USER", "SHELL")}   # no tokens or keys from Zeus-Agent's own environment
    keep["PYTHONUNBUFFERED"] = "1"
    return keep
