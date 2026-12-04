"""Tool execution engine.

Every tool call is validated against a JSON schema, then (for non-read operations) passed
through the PermissionManager BEFORE touching the filesystem or spawning a process.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import fnmatch
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

from ..core.config import COMMAND_TIMEOUT, MAX_FILE_BYTES
from ..core.database import Database, now
from . import writeset as path_locks
from .sandbox import Sandbox, SandboxError
from .permissions import IGNORE, Operation, PathViolation, PermissionManager, classify_command, resolve_in_workspace
from . import orchestration as orch
from .codecheck import CODE_SUFFIXES, syntax_error
from .textedit import _fuzzy_match, _loose_match, unified_diff  # noqa: F401  (re-exported: the text matching lives in textedit.py)
from .toolspec import (ALIASES, NO_FOLDER_TOOLS, ORCH_SCHEMAS, SCHEMA_BY_NAME, SKILL_TOOL, TOOL_SCHEMAS, TYPES, normalize_args, ollama_tools, validate_args)  # noqa: F401  (re-exported: the schemas live in toolspec.py)
from .runner import Runner, truncate

Emit = Callable[[dict], Awaitable[None]]
Requester = Callable[[dict], Awaitable[str]]



@dataclass
class ToolContext:
    project: dict
    session_id: int | None
    agent: str
    perms: PermissionManager
    db: Database
    runner: Runner
    emit: Emit
    request: Requester | None
    skills: Callable[[], list[dict]] | None = None                       # the skills available to this chat right now (see workspace/agentkit.py)
    skill_saver: Callable[..., dict] | None = None                        # saves a skill the agent wrote (set by the API layer, which owns where skills live)
    skill_patcher: Callable[..., dict] | None = None                      # improves a saved skill (set by the API layer)
    ask: Callable[[list[dict]], Awaitable[tuple[str, list[dict]]]] | None = None   # puts questions to the user and waits: (outcome, responses) (set by the API layer; None = nobody to ask)
    delegate: Callable[[list[dict]], Awaitable[list[dict]]] | None = None  # runs subagents (set by the agent engine)
    allowed: set | None = None                                             # the tools this agent may call (what execute_code scripts may call too)
    stats: dict = field(default_factory=lambda: {"calls": 0, "failed": 0, "recovered": False, "saved": False, "skills": []})   # what this run did: the learning loop looks at it
    depth: int = 0                                                         # 0 = the agent the user talks to, 1 = a subagent
    replace_existing: bool = False                                         # the Orchestrator's agents: creating a file that exists replaces it (shown as an edit and asked like one), the way a phase rewrites its document
    sandbox: Sandbox | None = None                                         # the Orchestrator's commands run in it (None: the gated runner, as in a chat)
    write_set: list[str] | None = None                                     # a child pipeline: the paths it may write (everything else is refused here, in the one place all writes pass)
    spawn: Callable[[dict], Awaitable[dict]] | None = None                 # the Orchestrator: starts a child pipeline (set by the API layer; None = this agent cannot)
    children: Callable[[], dict] | None = None                             # the Orchestrator: the status of the children it spawned
    require_action: bool = False                                           # the Orchestrator's automatic fixes: a reply that only describes the work is sent back to do it
    action_hint: str = ""
    workspace: Callable[[str, dict], Awaitable[bool]] | None = None    # chats without a folder: creates the chat's own folder (True = ready, ctx.project now points at it)


def _damage(rel: str, before: str, after: str) -> str | None:
    """A write that would wreck a working file is refused with the way to do it right: a Python/JSON file that was valid becoming invalid (a plan or a diagram written into app.py), or a code file
    losing most of its content in one write. Documents are not checked."""
    if before == after:
        return None
    why = syntax_error(rel, after)
    if why and not syntax_error(rel, before):
        return (f"NOT written: the new content of {rel} is not valid ({why}), and the file is valid now, so it was left as it is. Write the real code of the file "
                "(not a plan, a list of steps or a diagram); to change part of it use edit_file with exact text copied from the file.")
    if rel.endswith(tuple(CODE_SUFFIXES)) and len(before) >= 800 and len(after) < 0.3 * len(before):
        return (f"NOT written: this would cut {rel} from {len(before)} to {len(after)} characters, which deletes most of it. A change keeps what already works: read the file, "
                "then change only what the request needs with edit_file, or write the COMPLETE file (everything it had, with the change).")
    return None


def _warn_invalid(rel: str, content: str) -> str:
    why = syntax_error(rel, content)
    return f"\nWARNING: {rel} is not valid ({why}). Fix it now before going on." if why else ""


def _resolve_write(root, path, write_set=None):
    """Like resolve_in_workspace, but the agent may not modify Zeus-Agent's own data folder (.zeus/), and a child pipeline may only write inside its write set."""
    p = resolve_in_workspace(root, path)
    rel = p.relative_to(Path(root).resolve())
    if rel.parts and rel.parts[0] == ".zeus":
        raise PathViolation("the .zeus folder is Zeus-Agent's own data (session history) and cannot be modified by the agent")
    if write_set is not None and not path_locks.allowed(rel.as_posix(), write_set):
        raise PathViolation(f"{rel.as_posix()} is outside this child pipeline's write set ({', '.join(write_set)}). Another pipeline may own it: report it to the parent instead of writing it")
    return p


class ToolEngine:
    """Stateless executor; all state lives in ToolContext."""

    async def execute(self, ctx: ToolContext, name: str, args) -> dict:
        """Returns {"ok": bool, "output": str}. Never raises for model mistakes."""
        try:
            clean = validate_args(name, args)
        except ValueError as e:
            return {"ok": False, "output": f"Invalid tool call: {e}"}
        needs_folder = name not in NO_FOLDER_TOOLS and not (name == "memory" and clean.get("target") in ("user", "notes")) and not (name == "save_skill" and clean.get("scope") != "project")
        if ctx.project.get("scratch") and needs_folder:                   # no folder yet: every tool needs one, so the chat gets its own before anything is done
            if not ctx.workspace or not await ctx.workspace(name, clean):
                return {"ok": False, "output": "Nothing was done: the chat's own folder could not be created. Tell the user to choose a folder with the folder button under the prompt box."}
        try:
            return await getattr(self, f"t_{name}")(ctx, **clean)
        except PathViolation as e:
            if ctx.write_set is not None and "write set" in str(e):
                await ctx.emit({"type": "write_refused", "tool": name, "path": str(clean.get("path", ""))[:200], "reason": str(e)[:300]})
            return {"ok": False, "output": f"Blocked: {e}"}
        except Exception as e:  # tool bugs / OS errors are reported to the model, not raised
            return {"ok": False, "output": f"{type(e).__name__}: {e}"}

    # ---- helpers
    def _root(self, ctx):
        return Path(ctx.project["path"])

    async def _authorize(self, ctx, op: Operation):
        d = await ctx.perms.authorize(op, ctx.project["name"], ctx.agent, ctx.request)
        await ctx.emit({"type": "permission_decision", "action": op.action, "target": op.target,
                        "allowed": d.allowed, "scope": d.scope})
        return d

    def _record_change(self, ctx, rel, op, before, after):
        ctx.db.x("INSERT INTO file_changes(session_id,project_id,path,op,before,after,created) VALUES(?,?,?,?,?,?,?)",
                 (ctx.session_id, ctx.project["id"], rel, op, before, after, now()))

    async def t_use_skill(self, ctx, name):
        found = ctx.skills() if ctx.skills else []
        want = (name or "").strip().lower().lstrip("/")
        sk = next((x for x in found if want in (x["slug"], x["name"].lower())), None)
        if not sk:
            have = ", ".join(x["slug"] for x in found) or "none"
            return {"ok": False, "output": f"No skill named '{name}'. Available skills: {have}."}
        ctx.stats["skills"].append(sk["name"])
        return {"ok": True, "output": f"Skill {sk['name']}:\n\n{sk['instructions']}"}

    async def t_memory(self, ctx, target, action, content="", old_text="", reason=""):
        from ..memory import project_memory, user_memory
        label = {"user": "~/.zeus/memories/USER.md", "notes": "~/.zeus/memories/MEMORY.md", "project": ".zeus/memory.md"}[target]
        if action == "add" and not content.strip():
            return {"ok": False, "output": "content is empty"}
        if action in ("patch", "remove") and not old_text.strip():
            return {"ok": False, "output": "old_text is needed to say which entry"}
        if action == "patch" and not content.strip():
            return {"ok": False, "output": "content is empty"}
        op = Operation("edit_file", label, reason or f"{action} in memory ({target})", {"content": content or old_text, "diff": ("+ " if action != "remove" else "- ") + (content or old_text)[:300]})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. Memory was not changed."}
        try:
            if target == "project":
                root = str(self._root(ctx))
                if action == "add":
                    stored, added = project_memory.append(root, content)
                    stored = stored[2:]
                elif action == "patch":
                    stored, added = project_memory.patch(root, old_text, content), True
                else:
                    stored, added = project_memory.remove(root, old_text), True
                used = ""
            else:
                if action == "add":
                    stored, added = user_memory.add(target, content)
                elif action == "patch":
                    stored, added = user_memory.patch(target, old_text, content), True
                else:
                    stored, added = user_memory.remove(target, old_text), True
                u = user_memory.usage(target)
                used = f" ({u['percent']}% of {u['limit']:,} characters used)"
        except ValueError as e:
            return {"ok": False, "output": str(e)}
        ctx.stats["saved"] = True
        await ctx.emit({"type": "memory_saved", "note": stored, "added": added, "target": target, "action": action})
        verb = {"add": "Saved to" if added else "Already in", "patch": "Updated in", "remove": "Removed from"}[action]
        return {"ok": True, "output": f"{verb} {target} memory{used}: {stored[:200]}"}

    async def t_search_history(self, ctx, query, limit=5, all_projects=False):
        terms = [t for t in re.findall(r"[\w.#+-]{2,}", query.lower())][:5]
        if not terms:
            return {"ok": False, "output": "Give some words to search for."}
        limit = max(1, min(int(limit or 5), 10))
        where = " AND ".join("lower(m.content) LIKE ?" for _ in terms)
        params: list = [f"%{t}%" for t in terms]
        scope = "" if all_projects else " AND s.project_id=?"
        if not all_projects:
            params.append(ctx.project["id"])
        rows = ctx.db.q(f"SELECT m.content, m.role, m.created, s.title, s.id AS sid FROM messages m JOIN sessions s ON s.id=m.session_id WHERE m.role IN ('user','assistant') AND {where}{scope}"
                        " AND s.id IS NOT ? ORDER BY m.id DESC LIMIT 50", (*params, ctx.session_id))
        if not rows:
            return {"ok": True, "output": f"No earlier message contains all of: {', '.join(terms)}."}
        out = []
        for r in rows[:limit]:
            low = r["content"].lower()
            i = max(0, min(low.find(terms[0]), len(r["content"]) - 1) - 120)
            snippet = " ".join(r["content"][i:i + 420].split())
            when = time.strftime("%Y-%m-%d", time.localtime(r["created"]))
            out.append(f"[{when}, conversation \"{r['title']}\", {r['role']}] {snippet}")
        return {"ok": True, "output": f"{len(rows[:limit])} of {len(rows)} matching message(s):\n\n" + "\n\n".join(out)}

    async def t_save_skill(self, ctx, name, description, instructions, triggers="", tags="", applies_to="", scope="", reason=""):
        if not ctx.skill_saver:
            return {"ok": False, "output": "Saving skills is not available here."}
        scope = scope or ("user" if ctx.project.get("scratch") else "project")
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48]
        label = f"{'~' if scope == 'user' else ''}/.zeus/skills/{slug}/SKILL.md" if scope == "user" else f".zeus/skills/{slug}/SKILL.md"
        op = Operation("create_file", label, reason or f"save the skill '{name}'", {"content": instructions[:1500], "diff": "+ " + description})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. The skill was not saved."}
        try:
            saved = ctx.skill_saver(scope=scope, name=name, description=description, instructions=instructions, triggers=triggers, tags=tags, applies_to=applies_to)
        except ValueError as e:
            return {"ok": False, "output": str(e)}
        ctx.stats["saved"] = True
        await ctx.emit({"type": "skill_saved", "slug": saved["slug"], "name": saved["name"], "scope": saved["scope"]})
        return {"ok": True, "output": f"Saved the skill '{saved['name']}' ({saved['scope']}): future requests that match it will use it automatically."}

    async def t_skill_patch(self, ctx, name, old_string, new_string, reason=""):
        if not ctx.skill_patcher:
            return {"ok": False, "output": "Improving skills is not available here."}
        op = Operation("edit_file", f".zeus/skills/{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:48]}/SKILL.md", reason or f"improve the skill '{name}'", {"diff": f"- {old_string[:300]}\n+ {new_string[:300]}", "content": new_string[:1500]})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. The skill was not changed."}
        try:
            saved = ctx.skill_patcher(name=name, old=old_string, new=new_string)
        except ValueError as e:
            return {"ok": False, "output": str(e)}
        ctx.stats["saved"] = True
        await ctx.emit({"type": "skill_saved", "slug": saved["slug"], "name": saved["name"], "scope": saved["scope"], "patched": True})
        return {"ok": True, "output": f"Improved the skill '{saved['name']}' ({saved['scope']})."}

    # ---- orchestration tools (see toolchain/orchestration.py)
    async def t_todo(self, ctx, todos=None, merge=False):
        key = f"todo:{ctx.session_id}"
        import json as _json
        try:
            current = _json.loads(ctx.db.get_setting(key) or "[]")
        except ValueError:
            current = []
        if todos is None:
            return {"ok": True, "output": orch.todo_text(current)}
        try:
            current = orch.clean_todos(todos, current, bool(merge))
        except ValueError as e:
            return {"ok": False, "output": f"The task list was not changed: {e}"}
        ctx.db.set_setting(key, _json.dumps(current))
        await ctx.emit({"type": "todo_updated", "todos": current})
        return {"ok": True, "output": orch.todo_text(current)}

    async def t_clarify(self, ctx, questions):
        if ctx.depth:
            return {"ok": False, "output": "A subagent cannot ask the user. Use your best judgment and say what you assumed."}
        try:
            qs = orch.clean_questions(questions)
        except ValueError as e:
            return {"ok": False, "output": f"Invalid questions: {e}"}
        if not ctx.ask:
            return {"ok": True, "output": orch.answers_text(qs, "undelivered", [])}
        outcome, responses = await ctx.ask(qs)
        await ctx.emit({"type": "clarified", "outcome": outcome, "answers": [r["user_response"] for r in responses]})
        return {"ok": True, "output": orch.answers_text(qs, outcome, responses)}

    async def t_spawn_pipeline(self, ctx, name, request, write_set):
        if ctx.depth or not ctx.spawn:
            return {"ok": False, "output": "Only the Orchestrator's own pipeline can spawn child pipelines, and a child cannot spawn another (depth limit 1). Do the work yourself."}
        out = await ctx.spawn({"name": name, "request": request, "write_set": write_set})
        return {"ok": bool(out.get("ok")), "output": out.get("message") or json.dumps(out)[:1500]}

    async def t_children_status(self, ctx):
        if not ctx.children:
            return {"ok": False, "output": "This pipeline has no children to report on."}
        return {"ok": True, "output": json.dumps(ctx.children(), indent=1)[:6000]}

    async def t_delegate_task(self, ctx, tasks):
        if ctx.depth or not ctx.delegate:
            return {"ok": False, "output": "Subagents cannot delegate again: do the work yourself."}
        if not isinstance(tasks, list) or not tasks:
            return {"ok": False, "output": "tasks must be a list like [{\"goal\": \"...\", \"context\": \"...\", \"role\": \"explore\"}]"}
        clean = []
        for i, t in enumerate(tasks[:orch.DELEGATE_MAX_TASKS]):
            t = {"goal": t} if isinstance(t, str) else t
            if not isinstance(t, dict) or not str(t.get("goal", "")).strip():
                return {"ok": False, "output": f"task {i + 1} has no goal"}
            role = str(t.get("role") or "explore").strip().lower()
            clean.append({"goal": str(t["goal"]).strip()[:1500], "context": str(t.get("context") or "").strip()[:4000], "role": role if role in orch.DELEGATE_ROLES else "explore"})
        results = await ctx.delegate(clean)
        extra = f"\n(Only the first {orch.DELEGATE_MAX_TASKS} tasks were started.)" if len(tasks) > orch.DELEGATE_MAX_TASKS else ""
        text = "\n\n".join(f"### Subagent {i + 1} ({r['role']}) - {r['status']}\nGoal: {r['goal'][:200]}\n{r['summary']}" for i, r in enumerate(results))
        return {"ok": all(r["status"] == "completed" for r in results), "output": text + extra}

    async def t_execute_code(self, ctx, code, timeout=orch.CODE_TIMEOUT, reason=""):
        import json as _json
        import tempfile
        if ctx.depth:
            return {"ok": False, "output": "A subagent cannot run scripts: call the tools directly."}
        timeout = max(5, min(int(timeout or orch.CODE_TIMEOUT), orch.CODE_MAX_TIMEOUT))
        op = Operation("run_command", "python script (execute_code)", reason or "run a script that calls tools", {"cwd": ctx.project["path"], "content": code[:3000], "diff": ""})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. The script was NOT run."}
        root = self._root(ctx).resolve()
        c2p_r, c2p_w = os.pipe()
        p2c_r, p2c_w = os.pipe()
        with tempfile.TemporaryDirectory(prefix="zeus-code-") as tmp:
            script = Path(tmp) / "script.py"
            script.write_text(orch.PRELUDE + "\n" + code)
            env = orch.script_env()
            env["ZEUS_RPC"] = f"{c2p_w},{p2c_r}"
            py = orch.python_for(root)
            argv, penv, plan = [py, str(script)], env, None
            sb = ctx.sandbox if ctx.sandbox is not None and ctx.sandbox.active else None
            if sb is not None:                                                         # the script runs in the sandbox like any command; its tool calls come back through the pipes and are sandboxed (or refused) by the same rules
                try:
                    pyroot = Path(py).resolve().parent.parent
                    pyvenv = Path(py).parent.parent                                      # (a venv's own folder: its pyvenv.cfg decides where its packages are)
                    plan = sb.plan(argv=[py, "/tmp/zeus-code/script.py"], network="off", extra_env={k: v for k, v in env.items() if k.startswith("ZEUS_")}, ro_files={str(script): "/tmp/zeus-code/script.py"},
                                   ro_dirs=[str(pyvenv), str(pyroot)], pass_fds=(c2p_w, p2c_r))
                except SandboxError as e:
                    os.close(c2p_w); os.close(p2c_r); os.close(c2p_r); os.close(p2c_w)
                    return {"ok": False, "output": f"Blocked: {e}", "sandbox": {"backend": "bwrap", "network": "off", "unavailable": True, "findings": [str(e)[:300]]}}
                argv, penv = plan.argv, plan.env
                await ctx.emit({"type": "sandbox", "backend": "bwrap", "network": "off", "command": "python script (execute_code)", "reached": []})
            proc = await asyncio.create_subprocess_exec(*argv, cwd=str(root), env=penv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                       pass_fds=(c2p_w, p2c_r), start_new_session=True)
            os.close(c2p_w)
            os.close(p2c_r)
            calls, out_chunks, out_size = 0, [], 0
            req_r = os.fdopen(c2p_r, "r")
            resp_w = os.fdopen(p2c_w, "w")
            allowed = set(orch.CODE_TOOLS) & (ctx.allowed if ctx.allowed is not None else set(orch.CODE_TOOLS))
            await ctx.emit({"type": "notice", "level": "info", "text": "Running a script that calls tools…"})

            async def serve():
                nonlocal calls
                while True:
                    line = await asyncio.to_thread(req_r.readline)
                    if not line:
                        return
                    try:
                        msg = _json.loads(line)
                        name, args = msg["tool"], msg.get("args") or {}
                    except (ValueError, KeyError):
                        res = {"ok": False, "output": "bad tool request"}
                    else:
                        calls += 1
                        if name not in allowed:
                            res = {"ok": False, "output": f"The tool '{name}' is not available to scripts here."}
                        elif calls > orch.CODE_MAX_TOOL_CALLS:
                            res = {"ok": False, "output": f"Too many tool calls: a script may make at most {orch.CODE_MAX_TOOL_CALLS}."}
                        else:
                            await ctx.emit({"type": "tool_call", "name": name, "args": args, "from_script": True})
                            res = await self.execute(ctx, name, args)
                            await ctx.emit({"type": "tool_result", "name": name, "ok": res["ok"], "output": res["output"][:1500], "from_script": True})
                    await asyncio.to_thread(lambda r=res: (resp_w.write(_json.dumps({"ok": r["ok"], "output": r["output"][:200_000]}) + "\n"), resp_w.flush()))

            async def drain():
                nonlocal out_size
                while True:
                    chunk = await proc.stdout.read(4096)
                    if not chunk:
                        return
                    if out_size < orch.CODE_OUTPUT_CHARS:
                        out_chunks.append(chunk.decode("utf-8", "replace"))
                    out_size += len(chunk)
            tasks = [asyncio.create_task(serve()), asyncio.create_task(drain())]
            timed_out = False
            try:
                await asyncio.wait_for(proc.wait(), timeout)
            except asyncio.TimeoutError:
                timed_out = True
            except asyncio.CancelledError:
                self._kill(proc)
                raise
            finally:
                if proc.returncode is None:
                    self._kill(proc)
                    await proc.wait()
                for f in (resp_w, req_r):
                    try:
                        f.close()
                    except OSError:
                        pass
                await asyncio.gather(*tasks, return_exceptions=True)
                if plan is not None:
                    plan.cleanup()
        text = "".join(out_chunks)[:orch.CODE_OUTPUT_CHARS]
        if out_size > orch.CODE_OUTPUT_CHARS:
            text += f"\n[output cut at {orch.CODE_OUTPUT_CHARS:,} characters]"
        if timed_out:
            return {"ok": False, "output": text + f"\n[the script ran longer than {timeout}s and was stopped]"}
        ok = proc.returncode == 0
        return {"ok": ok, "output": (text or "(the script printed nothing)") + ("" if ok else f"\n[exit code {proc.returncode}]")}

    @staticmethod
    def _kill(proc):
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    # ---- read-only tools (action 'read' is permitted by every mode)
    async def t_list_files(self, ctx, path=".", recursive=False):
        root = self._root(ctx).resolve()
        base = resolve_in_workspace(root, path or ".")
        if not base.is_dir():
            return {"ok": False, "output": f"Not a directory: {path}"}
        lines = []
        if recursive:
            for dp, dns, fns in os.walk(base):
                dns[:] = sorted(d for d in dns if d not in IGNORE)
                for f in sorted(fns):
                    lines.append(str((Path(dp) / f).relative_to(root)))
                    if len(lines) >= 500:
                        break
        else:
            for e in sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name)):
                if e.name in IGNORE:
                    continue
                lines.append(str(e.relative_to(root)) + ("/" if e.is_dir() else ""))
        return {"ok": True, "output": "\n".join(lines) or "(empty directory)"}

    async def t_read_file(self, ctx, path):
        p = resolve_in_workspace(self._root(ctx), path)
        if not p.is_file():
            return {"ok": False, "output": f"File not found: {path}"}
        if p.stat().st_size > MAX_FILE_BYTES:
            return {"ok": False, "output": "File too large to read"}
        data = p.read_bytes()
        if b"\x00" in data[:4096]:
            return {"ok": False, "output": "Binary file; not readable as text"}
        return {"ok": True, "output": data.decode(errors="replace")}

    async def t_search_files(self, ctx, pattern, path=".", glob="*"):
        root = self._root(ctx).resolve()
        base = resolve_in_workspace(root, path or ".")
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return {"ok": False, "output": f"Bad regex: {e}"}
        hits = []
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if d not in IGNORE]
            for f in fns:
                if not fnmatch.fnmatch(f, glob or "*"):
                    continue
                fp = Path(dp) / f
                try:
                    if fp.stat().st_size > MAX_FILE_BYTES or fp.is_symlink():
                        continue
                    for i, line in enumerate(fp.read_text(errors="ignore").splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{fp.relative_to(root)}:{i}: {line.strip()[:200]}")
                            if len(hits) >= 100:
                                return {"ok": True, "output": "\n".join(hits) + "\n(truncated at 100)"}
                except OSError:
                    continue
        return {"ok": True, "output": "\n".join(hits) or "No matches"}

    # ---- mutating tools
    async def t_create_file(self, ctx, path, content, reason="", overwrite=False):
        root = self._root(ctx)
        p = _resolve_write(root, path, ctx.write_set)
        rel = str(p.relative_to(root.resolve()))
        exists = p.is_file()
        overwrite = overwrite or (ctx.replace_existing and exists)                       # (a phase that writes its document again means to replace it)
        if p.exists() and not (exists and overwrite):
            return {"ok": False, "output": f"{rel} already exists. Use edit_file to change part of it, or create_file with overwrite true to replace it completely (never overwritten silently)."}
        if len(content) > MAX_FILE_BYTES:
            return {"ok": False, "output": "Content too large"}
        before = p.read_text(errors="replace") if exists else ""
        refused = _damage(rel, before, content) if exists else None
        if refused:
            return {"ok": False, "output": refused}
        op = Operation("edit_file" if exists else "create_file", rel, reason, {"content": content, "diff": unified_diff(rel, before, content)})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. File was NOT {'replaced' if exists else 'created'}."}
        # Re-validate right before the write (TOCTOU: path may have changed during approval)
        p = _resolve_write(root, path, ctx.write_set)
        if p.exists() and (not exists or not p.is_file() or p.read_text(errors="replace") != before):
            return {"ok": False, "output": f"{rel} changed during approval; not written."}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        self._record_change(ctx, rel, "edit" if exists else "create", before if exists else None, content)
        await ctx.emit({"type": "file_change", "op": "edit" if exists else "create", "path": rel})
        warn = "" if exists else _warn_invalid(rel, content)
        return {"ok": True, "output": f"{'Replaced' if exists else 'Created'} {rel} ({len(content)} chars)" + warn}

    async def t_remember(self, ctx, note, reason=""):
        from ..memory import project_memory as memory
        root = str(self._root(ctx))
        try:
            line = "- " + memory.clean_note(note)
        except ValueError as e:
            return {"ok": False, "output": str(e)}
        op = Operation("edit_file", ".zeus/memory.md", reason or "save to project memory", {"content": line, "diff": f"+ {line}"})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. Nothing was saved to project memory."}
        try:
            stored, added = memory.append(root, note)
        except ValueError as e:
            return {"ok": False, "output": str(e)}
        await ctx.emit({"type": "memory_saved", "note": stored[2:], "added": added})
        return {"ok": True, "output": ("Saved to project memory: " if added else "Already in project memory: ") + stored[2:]}

    async def t_edit_file(self, ctx, path, old_str, new_str, reason=""):
        root = self._root(ctx)
        p = _resolve_write(root, path, ctx.write_set)
        rel = str(p.relative_to(root.resolve()))
        if not p.is_file():
            return {"ok": False, "output": f"File not found: {rel}. Use create_file for new files."}
        before = p.read_text()
        if not old_str:
            return {"ok": False, "output": "old_str is empty. Give an exact snippet of the file, or replace the whole file with create_file and overwrite true."}
        n = before.count(old_str)
        if n == 0:
            span = _loose_match(before, old_str)                                 # the same lines, ignoring indentation, trailing spaces and line endings
            if span is None:
                span = _fuzzy_match(before, old_str)                                  # nearly the same lines (a word or two different): when one place is clearly the best, that is the one meant
            if span == "many":
                return {"ok": False, "output": "old_str matches several places; include more surrounding context to make it unique."}
            if span:
                after = before[:span[0]] + new_str + before[span[1]:]
                n = 1
            else:
                near = difflib.get_close_matches(old_str.strip().splitlines()[0].strip() if old_str.strip() else "", [l.strip() for l in before.splitlines() if l.strip()], n=3, cutoff=0.5)
                hint = ("The nearest lines in the file are: " + " | ".join(x[:120] for x in near) + ". ") if near else ""
                body = before if len(before) <= 6000 else before[:3000] + "\n... [middle left out] ...\n" + before[-3000:]
                return {"ok": False, "output": f"old_str not found in {rel}. {hint}Do not guess the text. Either call create_file with path \"{rel}\", the COMPLETE new content and overwrite true (replaces the file in one step), "
                                               f"or copy a snippet exactly from the file as it is now:\n----- {rel} -----\n{body}\n-----"}
        if n > 1:
            return {"ok": False, "output": f"old_str matches {n} places; include more surrounding context to make it unique."}
        if n == 1 and old_str and before.count(old_str) == 1:
            after = before.replace(old_str, new_str, 1)
        refused = _damage(rel, before, after)
        if refused:
            return {"ok": False, "output": refused}
        op = Operation("edit_file", rel, reason, {"diff": unified_diff(rel, before, after)})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. File was NOT modified."}
        p = _resolve_write(root, path, ctx.write_set)
        if p.read_text() != before:
            return {"ok": False, "output": "File changed during approval; re-read and retry."}
        p.write_text(after)
        self._record_change(ctx, rel, "edit", before, after)
        await ctx.emit({"type": "file_change", "op": "edit", "path": rel})
        return {"ok": True, "output": f"Edited {rel}"}

    async def t_delete_file(self, ctx, path, reason=""):
        root = self._root(ctx)
        p = _resolve_write(root, path, ctx.write_set)
        rel = str(p.relative_to(root.resolve()))
        if not p.is_file():
            return {"ok": False, "output": f"File not found (only files can be deleted): {rel}"}
        before = p.read_text(errors="replace")
        op = Operation("delete_file", rel, reason, {"diff": unified_diff(rel, before, "")})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. File was NOT deleted."}
        p = _resolve_write(root, path, ctx.write_set)
        p.unlink()
        self._record_change(ctx, rel, "delete", before, None)
        await ctx.emit({"type": "file_change", "op": "delete", "path": rel})
        return {"ok": True, "output": f"Deleted {rel}"}

    async def revert_since(self, ctx, since: int, reason: str = "Undo the changes after a checkpoint") -> dict:
        """Undo every file change the session made after checkpoint `since` (toolchain/checkpoints.py), through the permission engine like any write. A file that was changed by someone else since is
        left alone. Returns {"restored": [...], "deleted": [...], "skipped": [...], "denied": [...]}; each revert is recorded as a change of its own, so it shows in the history."""
        from . import checkpoints
        root = self._root(ctx)
        out: dict = {"restored": [], "deleted": [], "skipped": [], "denied": []}
        for item in checkpoints.plan(ctx.db, root, ctx.session_id, since):
            rel = item["path"]
            if item["conflict"]:
                out["skipped"].append(rel)
                continue
            p = _resolve_write(root, rel, ctx.write_set)
            before = p.read_text(errors="replace") if p.is_file() else None
            after = item["content"]
            op = Operation("delete_file" if after is None else "edit_file", rel, reason, {"diff": unified_diff(rel, before or "", after or "")})
            d = await self._authorize(ctx, op)
            if not d.allowed:
                out["denied"].append(rel)
                continue
            if after is None:
                p.unlink()
                out["deleted"].append(rel)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(after)
                out["restored"].append(rel)
            self._record_change(ctx, rel, "delete" if after is None else "edit", before, after)
            await ctx.emit({"type": "file_change", "op": "delete" if after is None else "edit", "path": rel})
        return out

    async def t_run_command(self, ctx, command, reason=""):
        action = classify_command(command)
        if action == "blocked":
            return {"ok": False, "output": "Blocked: this command is never allowed (sudo/destructive/pipe-to-shell)."}
        op = Operation(action, command, reason, {"cwd": ctx.project["path"]})
        d = await self._authorize(ctx, op)
        if not d.allowed:
            return {"ok": False, "output": f"Permission denied: {d.why}. Command was NOT executed."}
        res = await self.run_approved_command(ctx, command, network="registries" if action == "install_packages" else "off")      # a dependency install may reach the package registries, nothing else the net
        if not res["ok"] and re.search(r"No module named|ModuleNotFoundError|ImportError", res["output"]):
            res["output"] += ("\n[hint] Import failed. If this is the project's own module, run tests via "
                              "`.venv/bin/python -m pytest` (adds the project root to sys.path) and check the file/package names with list_files.")
        return res

    async def run_approved_command(self, ctx, command: str, timeout: int = COMMAND_TIMEOUT, network: str = "off") -> dict:
        """Only call after authorization (agent path) or an explicit user action (terminal panel). With a sandbox on the context the command runs inside it; if the sandbox cannot start it is not run."""
        sb = ctx.sandbox if ctx.sandbox is not None and ctx.sandbox.active else None
        if sb is not None:
            ok, why = sb.ready()
            if not ok:
                return {"ok": False, "output": "Blocked: " + why, "sandbox": {"backend": "bwrap", "network": network, "unavailable": True, "findings": [why[:300]]}}
        run_id = uuid.uuid4().hex[:8]
        exec_id = ctx.db.x("INSERT INTO executions(project_id,session_id,command,started,status) VALUES(?,?,?,?,?)",
                           (ctx.project["id"], ctx.session_id, command, now(), "running"))
        await ctx.emit({"type": "command_start", "run_id": run_id, "command": command, "exec_id": exec_id})

        async def chunk(stream, text):
            await ctx.emit({"type": "command_output", "run_id": run_id, "stream": stream, "text": text})

        try:
            res = await ctx.runner.run(run_id, command, ctx.project["path"], timeout, chunk, sandbox=sb, network=network)
        except SandboxError as e:
            ctx.db.x("UPDATE executions SET finished=?,exit_code=?,status=? WHERE id=?", (now(), 126, "blocked", exec_id))
            return {"ok": False, "output": f"Blocked: {e}", "sandbox": {"backend": "bwrap", "network": network, "unavailable": True, "findings": [str(e)[:300]]}}
        if res.get("sandbox"):
            await ctx.emit({"type": "sandbox", "backend": res["sandbox"]["backend"], "network": res["sandbox"]["network"], "command": command[:300], "reached": res["sandbox"].get("reached", [])})
            for f in res["sandbox"]["findings"]:
                await ctx.emit({"type": "sandbox_denied", "command": command[:200], "finding": f})
        ctx.db.x("UPDATE executions SET finished=?,exit_code=?,status=?,output=? WHERE id=?",
                 (now(), res["exit_code"], res["status"], truncate(res["output"]), exec_id))
        await ctx.emit({"type": "command_end", "run_id": run_id, "exit_code": res["exit_code"],
                        "status": res["status"], "duration": res["duration"]})
        out = truncate(res["output"])
        if res["status"] == "timeout":
            out += f"\n[timed out after {timeout}s and was killed]"
        elif res["status"] == "cancelled":
            out += "\n[cancelled by user]"
        return {"ok": res["exit_code"] == 0, "output": f"exit code: {res['exit_code']}\n{out}", **({"sandbox": res["sandbox"]} if res.get("sandbox") else {})}

    async def _git(self, ctx, *args):
        root = self._root(ctx)
        if not (root / ".git").exists():
            return {"ok": False, "output": "Not a git repository"}
        r = await asyncio.to_thread(subprocess.run, ["git", *args], cwd=root, capture_output=True, text=True, timeout=30)
        return {"ok": r.returncode == 0, "output": truncate(r.stdout + r.stderr) or "(no changes)"}

    async def t_git_status(self, ctx):
        return await self._git(ctx, "status", "--short", "--branch")

    async def t_git_diff(self, ctx, path=""):
        if path:
            resolve_in_workspace(self._root(ctx), path)
            return await self._git(ctx, "diff", "--", path)
        return await self._git(ctx, "diff")
