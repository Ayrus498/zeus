"""Agent execution loop: stream model -> validate tool calls -> authorize -> execute -> repeat.

`agent` is an explicit identifier on every message/event so Phase 2 can run several agents
(different roles/models) through the same loop and event bus.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time

from ..core.config import MAX_AGENT_STEPS
from ..core.database import Database, now
from ..memory import project_memory as memory
from ..memory import user_memory
from ..workspace import skillselect
from ..modelconnectors.base import Connector, ConnectorError
from ..toolchain.engine import ToolContext, ToolEngine, ollama_tools
from . import learning
from ..toolchain import orchestration as orch
from .prompts import BASE_PROMPT, CHAT_PROMPT, NO_FOLDER_NOTE, SUBAGENT_NOTE, SYSTEM_PROMPT
from .usagelog import UsageLog
from ..memory import summary as summary_mod
from .modelprefs import Prefs, build_prefs, est_tokens, plan_context, prepare_messages
from .trimming import trim_to_budget
from .rescue import find_printed_file, find_printed_files
from .intent import is_chitchat
from .router import AUTO
from ..toolchain.toolparse import extract_tool_calls, looks_fabricated_tool_output, looks_like_tool_attempt


class AgentSpec:
    def __init__(self, name="coder", system_prompt=SYSTEM_PROMPT, tools=None, persona="", skills_note="", allowed=None):
        self.name, self.system_prompt = name, system_prompt
        self.chosen_skills = ""                # the instructions of the skills picked for this request (see workspace/skillselect.py)
        self.preset_skills: list[dict] | None = None   # skills a caller chose itself (the Orchestrator picks them per phase): used instead of choosing from the request
        self.tools = tools if tools is not None else ollama_tools()
        self.persona = persona                 # an agent's own instructions: added to every reply
        self.skills_note = skills_note         # which skills exist: only added when the reply may call tools
        self.allowed = allowed                 # None: every tool; otherwise the names this agent may call


_ZMARK = re.compile(r"^<!--zeus:[^>]*-->\n?")      # bookkeeping line on mission/feedback messages; the model never needs to see it


class AgentEngine:
    def __init__(self, db: Database, provider: Connector, tools: ToolEngine):
        self.db, self.provider, self.tools = db, provider, tools
        self.usagelog = UsageLog(db)
        self.background: set = set()           # learning reviews running after an answer

    router = None      # optional AutoRouter; enables model == 'auto'

    def _history(self, session_id: int, spec: AgentSpec, project: dict, no_tools: bool = False) -> list[dict]:
        rows = self.db.q("SELECT * FROM messages WHERE session_id=? ORDER BY id", (session_id,))
        scratch = bool(project.get("scratch"))
        sys_prompt = (CHAT_PROMPT if no_tools else spec.system_prompt).format(path="(no folder chosen yet)" if scratch else project["path"], name="(none)" if scratch else project["name"])
        sys_prompt += spec.persona + ("" if no_tools else spec.skills_note) + spec.chosen_skills
        sys_prompt += user_memory.prompt_block("user") + user_memory.prompt_block("notes")        # what is remembered about you and across projects
        if scratch:
            sys_prompt += NO_FOLDER_NOTE.format(workspace=project.get("workspace") or "(created on first use)")
        else:
            sys_prompt += memory.prompt_block(project["path"])                              # durable project notes (persistence/memory.py)
        srow = self.db.one("SELECT summary, summary_msgs FROM sessions WHERE id=?", (session_id,)) or {}
        covered = int(srow.get("summary_msgs") or 0)
        if srow.get("summary") and covered:                                                 # the older part is replaced by its rolling summary
            sys_prompt += summary_mod.system_block(srow["summary"])
            rows = rows[covered:]
        msgs = [{"role": "system", "content": sys_prompt}]
        last_tools = {r["id"] for r in [r for r in rows if r["role"] == "tool"][-8:]}
        for r in rows:
            m = {"role": r["role"], "content": _ZMARK.sub("", r["content"]) if r["role"] == "user" else r["content"]}
            if r["role"] == "tool":
                if r["id"] not in last_tools and len(m["content"]) > 1200:  # keep context small
                    m["content"] = m["content"][:1200] + "\n...[older output truncated]"
                m["tool_name"] = r["tool_name"]
            if r["tool_calls"]:
                m["tool_calls"] = json.loads(r["tool_calls"])
            msgs.append(m)
        return msgs

    # ------------------------------------------------------------------ rolling summary
    def context_info(self, session: dict, project: dict, spec: AgentSpec | None = None) -> dict:
        """What the next request would contain, for the context meter and /context."""
        spec = spec or AgentSpec()
        msgs = self._history(session["id"], spec, project)
        window = session.get("num_ctx") or 16384
        tokens = est_tokens(msgs)
        srow = self.db.one("SELECT summary, summary_msgs, summary_updated FROM sessions WHERE id=?", (session["id"],)) or {}
        total = self.db.one("SELECT COUNT(*) AS n FROM messages WHERE session_id=?", (session["id"],))["n"]
        return {"tokens": tokens, "window": window, "percent": round(100 * tokens / window), "trigger_percent": int(summary_mod.TRIGGER * 100),
                "messages_total": total, "messages_in_context": max(0, total - int(srow.get("summary_msgs") or 0)),
                "summary": {"text": srow["summary"], "covers": int(srow["summary_msgs"] or 0), "updated": srow["summary_updated"]} if srow.get("summary") else None,
                "memory": memory.info(project["path"])}

    async def compact(self, session: dict, project: dict, model: str, force: bool = False, spec: AgentSpec | None = None) -> dict:
        """Fold the older part of the conversation into the stored summary. `force` (the /compact command) keeps only the last user turn verbatim.
        Never raises: returns {"ok": False, "reason": ...} when there is nothing to do or the model could not summarise."""
        spec = spec or AgentSpec()
        sid = session["id"]
        rows = self.db.q("SELECT * FROM messages WHERE session_id=? ORDER BY id", (sid,))
        covered = int((self.db.one("SELECT summary_msgs FROM sessions WHERE id=?", (sid,)) or {}).get("summary_msgs") or 0)
        b = summary_mod.boundary(rows, covered, 1 if force else summary_mod.KEEP_TURNS)
        if b is None:
            return {"ok": False, "reason": "Nothing to compact yet: the conversation is short, or the older part is already summarised."}
        window = session.get("num_ctx") or 16384
        before = est_tokens(self._history(sid, spec, project))
        previous = (self.db.one("SELECT summary FROM sessions WHERE id=?", (sid,)) or {}).get("summary") or ""
        text = summary_mod.render(rows[covered:b])
        limit = max(4000, int(window * 3.3 * 0.45))                     # characters of transcript per request: half the window, the rest is for the answer
        pieces = summary_mod.chunks(text, limit)[:6]
        try:
            for piece in pieces:
                out = (await self.provider.chat_once(model, summary_mod.prompt(previous, piece), window, {"temperature": 0.1})).strip()
                if not out:
                    return {"ok": False, "reason": "The model returned an empty summary; nothing was changed."}
                previous = out[:summary_mod.MAX_SUMMARY]
        except Exception as e:  # noqa: BLE001 - offline engine, model unloaded, template errors: keep the full conversation
            return {"ok": False, "reason": f"Could not summarise ({type(e).__name__}: {e}); the full conversation is kept."}
        self.db.x("UPDATE sessions SET summary=?, summary_msgs=?, summary_updated=? WHERE id=?", (previous, b, now(), sid))
        if self.on_change:
            self.on_change(sid)
        after = est_tokens(self._history(sid, spec, project))
        return {"ok": True, "covers": b, "previous_covers": covered, "summary": previous, "tokens_before": before, "tokens_after": after}

    on_change = None   # optional callback(session_id): lets the app mirror the session to .zeus/

    def _save(self, session_id, agent, role, content, tool_calls=None, tool_name=None):
        mid = self.db.x("INSERT INTO messages(session_id,agent,role,content,tool_calls,tool_name,created) VALUES(?,?,?,?,?,?,?)",
                        (session_id, agent, role, content, json.dumps(tool_calls) if tool_calls else None, tool_name, now()))
        if self.on_change:
            self.on_change(session_id)
        return mid

    # ------------------------------------------------------------------ model / prompt preparation
    _meta: dict | None = None

    async def meta(self, model: str) -> dict:
        """Ollama's metadata for a model (capabilities, recommended parameters, context length); cached, never raises."""
        self._meta = self._meta if self._meta is not None else {}
        key = (getattr(self.provider, "base_url", ""), model)
        if key not in self._meta:
            try:
                self._meta[key] = await self.provider.show(model)
            except Exception:  # noqa: BLE001 - fakes in tests, offline models, odd versions: fall back to defaults
                self._meta[key] = {}
        return self._meta[key]

    async def prefs(self, model: str, role: str = "agent") -> Prefs:
        return build_prefs(model, await self.meta(model), role)

    async def choose_model(self, session: dict, text: str, emit, force_role: str | None = None):
        """Resolve the session's model (Auto routes per prompt). Returns (model, tools_on, session) or None after reporting why."""
        model = session["model"]
        if model != AUTO:
            return model, True, session
        choice = await self.router.route(text, session.get("last_model")) if self.router else None
        if not choice:
            await emit({"type": "error", "message": "Auto mode found no chat-capable model. Download one in Settings → Models, or pick a model manually."})
            return None
        self.db.x("UPDATE sessions SET last_model=? WHERE id=?", (choice.model, session["id"]))
        await emit({"type": "model_selected", "model": choice.model, "role": choice.role, "tools": choice.tools,
                    "reason": choice.reason, "previous": session.get("last_model")})
        return choice.model, choice.tools, {**session, "last_model": choice.model}

    # ------------------------------------------------------------------ entry point for a normal prompt
    async def run(self, ctx: ToolContext, session: dict, user_text: str, spec: AgentSpec | None = None):
        spec = spec or AgentSpec()
        emit, sid = ctx.emit, session["id"]
        ctx.agent = spec.name
        self._save(sid, "user", "user", user_text)
        self.db.x("UPDATE sessions SET updated=? WHERE id=?", (now(), sid))
        await emit({"type": "run_start", "agent": spec.name})
        try:
            chosen = await self.choose_model(session, user_text, emit)
            if not chosen:
                await emit({"type": "run_end", "status": "error"})
                return
            model, tools_on, session = chosen
            if tools_on and is_chitchat(user_text):          # "HI" needs an answer, not a project inspection (small models answer it with list_files)
                tools_on = False
            await self.choose_skills(ctx, spec, user_text)
            res = await self.loop(ctx, session, spec, model, tools_on, user_text, require_action=bool(getattr(ctx, "require_action", False)), action_hint=str(getattr(ctx, "action_hint", "")))
            await emit({"type": "run_end", "status": res["status"]})
            if res["status"] == "completed" and tools_on and ctx.depth == 0:
                task = asyncio.create_task(learning.review(self, ctx, session, model, user_text))      # the closed learning loop, in the background: the answer is not held up by it,
                self.background.add(task)                                                          # and what was learned is kept for next time
                task.add_done_callback(self.background.discard)
        except ConnectorError as e:
            await emit({"type": "error", "message": str(e)})
            await emit({"type": "run_end", "status": "error"})
        except Exception as e:
            await emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
            await emit({"type": "run_end", "status": "error"})
            raise

    async def choose_skills(self, ctx: ToolContext, spec: AgentSpec, user_text: str) -> list[dict]:
        """Pick the skills that fit this request and the project (workspace/skillselect.py) and put their instructions in the prompt for this run; the pages are told which and why.
        Off with the setting `auto_skills` = off; not done for small talk or when the user applied a skill by name."""
        spec.chosen_skills = ""
        if spec.preset_skills is not None:
            if spec.preset_skills:
                spec.chosen_skills = skillselect.render_block(spec.preset_skills)
                await ctx.emit({"type": "skills_used", "skills": skillselect.summary(spec.preset_skills)})
            return spec.preset_skills
        if self.db.get_setting("auto_skills") == "off" or is_chitchat(user_text) or user_text.startswith("[Skill:") or not ctx.skills:
            return []
        try:
            skills = ctx.skills()
            path = None if ctx.project.get("scratch") else ctx.project.get("path")
            picked = skillselect.select(skills, user_text[:3000], path)                       # (the start of a long request says what it is about)
        except Exception:  # noqa: BLE001 - choosing skills is a help; it must never stop a request
            return []
        if picked:
            spec.chosen_skills = skillselect.render_block(picked)
            await ctx.emit({"type": "skills_used", "skills": skillselect.summary(picked)})
        return picked

    # ------------------------------------------------------------------ the agent loop (one "round")
    async def loop(self, ctx: ToolContext, session: dict, spec: AgentSpec, model: str, tools_on: bool, user_text: str,
                   step_limit: int = MAX_AGENT_STEPS, role: str = "agent", require_action: bool = False, action_hint: str = "") -> dict:
        """stream model -> parse tool calls -> authorize -> execute -> repeat, until the model stops calling tools.
        Returns {"status": completed|loop_detected|step_limit, "text": final assistant text, "wrote": bool, "steps": n}.
        Emits everything except run_start/run_end (the caller owns those, so a mission can chain several rounds)."""
        emit, sid = ctx.emit, session["id"]
        prefs = await self.prefs(model, role)
        mmax = prefs.context_length
        recent: list[str] = []
        ctx.allowed = spec.allowed
        if ctx.depth == 0:
            ctx.delegate = lambda tasks: self._delegate(ctx, session, model, tasks)          # delegate_task: isolated subagents of this run
        malformed, nudge, wrote, last_text, steps, noted = 0, None, False, "", 0, set()
        denied = False                        # the user refused something: never push the model to retry it
        compact_failed = False
        last_result: tuple[str, str] | None = None
        forced_text = False                   # after a repetition loop: one last turn that must answer in words
        wfail: dict[str, int] = {}            # file -> how many writes to it failed in a row (create_file / edit_file)
        acted, act_nudges = False, 0          # `acted`: a file was written or a command ran (reading and listing do not count)
        for step in range(step_limit):
            steps += 1
            msgs = self._history(sid, spec, ctx.project, no_tools=not tools_on)
            if not compact_failed and summary_mod.needs_compaction(est_tokens(msgs), session.get("num_ctx") or 16384):
                await emit({"type": "notice", "level": "info", "text": "The conversation is filling the context window: summarising the older part…"})
                r = await self.compact(session, ctx.project, model, spec=spec)
                if r["ok"]:
                    await emit({"type": "compaction", "covers": r["covers"], "tokens_before": r["tokens_before"], "tokens_after": r["tokens_after"], "summary": r["summary"]})
                    msgs = self._history(sid, spec, ctx.project, no_tools=not tools_on)
                else:
                    compact_failed = True                       # try once per run; the existing fallbacks (larger window, shortened tool output) still apply
                    await emit({"type": "notice", "level": "info", "text": r["reason"]})
            if nudge:                                   # one-off correction; not stored in the conversation
                msgs.append({"role": "user", "content": nudge})
                nudge = None
            native = tools_on and prefs.native_tools
            raw = msgs
            msgs = prepare_messages(raw, prefs, tools_on)
            num_ctx, ctx_note = plan_context(msgs, session.get("num_ctx"), mmax)
            if int((est_tokens(msgs) + 2048) * 1.15) > num_ctx:                      # still too long for the biggest window this model has: trim by token budget, keeping the task, the latest steps and a digest of the rest
                overhead = est_tokens(msgs) - est_tokens(raw)                          # (what prepare_messages adds: the tool protocol, the folded system prompt) - trimming happens BEFORE it, on the real messages
                trimmed, tr = trim_to_budget(raw, int(num_ctx / 1.15) - 2048 - max(0, overhead))
                if tr["shortened"] or tr["dropped"]:
                    msgs = prepare_messages(trimmed, prefs, tools_on)
                    await emit({"type": "context_trimmed", "agent": spec.name, "window": num_ctx, **tr})
                    ctx_note = f"The run is longer than this model's {num_ctx // 1024}K window: trimmed it from ~{tr['before']:,} to ~{tr['after']:,} tokens ({tr['dropped']} oldest step(s) summarised in one line each, {tr['shortened']} shortened)."
            if ctx_note and num_ctx not in noted:               # once per window size, not on every step as the estimate creeps up
                noted.add(num_ctx)
                await emit({"type": "notice", "level": "info", "text": ctx_note})
            content, native_calls, usage = "", [], None
            await emit({"type": "model_request", "agent": spec.name, "model": model, "messages": len(msgs), "tokens_estimate": est_tokens(msgs), "num_ctx": num_ctx, "tools": bool(native),
                        "prompt_sha256": hashlib.sha256(json.dumps(msgs, sort_keys=True, default=str).encode("utf-8", "replace")).hexdigest(),
                        **({"prompt": msgs} if self.db.get_setting("event_trace") == "on" else {})})            # (trace mode: the whole prompt is kept, for golden traces and debugging)
            await emit({"type": "model_loading", "model": model})
            first = True
            t_start, t_first = time.monotonic(), None                      # (for the Token usage window: how long the first token and the whole answer took)
            async for chunk in self.provider.chat_stream(model, msgs, spec.tools if native else None, num_ctx, prefs.options, prefs.think):
                if first:
                    first = False
                    t_first = time.monotonic()
                    await emit({"type": "model_ready"})
                m = chunk.get("message", {})
                if m.get("content"):
                    content += m["content"]
                    await emit({"type": "token", "agent": spec.name, "text": m["content"]})
                if m.get("tool_calls"):
                    native_calls += m["tool_calls"]
                if chunk.get("done"):
                    usage = chunk
            calls = native_calls
            raw_content = content
            if not calls and content:
                calls, content = extract_tool_calls(content)   # content: JSON call text removed
            ignored_calls = False
            if not tools_on and calls:                          # no tools this turn: a call is not executed; whatever text there is stays the answer
                ignored_calls, calls, content = True, [], raw_content if not native_calls else content
            if forced_text and not calls and ignored_calls and not content.strip():
                await emit({"type": "assistant_end", "agent": spec.name, "has_tool_calls": True, "text": ""})
                await emit({"type": "error", "message": "Stopped: the model kept repeating the same action. Try rephrasing, a larger model, or fewer constraints."})
                return {"status": "loop_detected", "text": last_text, "wrote": wrote, "steps": steps}
            if usage:
                await self._usage(session, usage, emit, timing={"model": model, "started": t_start, "first": t_first, "ended": time.monotonic(), "ctx": num_ctx, "tool_calls": len(calls)})
            if not calls and tools_on and content and malformed < 2 and looks_like_tool_attempt(content):
                # The model tried to call a tool but the call could not be parsed (e.g. invalid JSON in a big file).
                # Don't end the run silently: tell it what went wrong and let it try again.
                malformed += 1
                await emit({"type": "assistant_end", "agent": spec.name, "has_tool_calls": True, "text": ""})   # drop the streamed garbage
                await emit({"type": "notice", "level": "info", "text": f"The model's tool call was malformed; asking it to retry ({malformed}/2)."})
                nudge = ("Your previous reply tried to call a tool, but the call could not be parsed (invalid JSON or format), so NOTHING was executed. "
                         "Call the tool again using the native tool-calling mechanism with valid arguments. "
                         "If the file is large, make sure every quote inside the content is properly escaped, or split the work into several smaller files/edits.")
                continue
            if not calls and tools_on and content and malformed < 2 and looks_fabricated_tool_output(content):
                malformed += 1
                await emit({"type": "assistant_end", "agent": spec.name, "has_tool_calls": True, "text": ""})
                await emit({"type": "notice", "level": "info", "text": f"The model wrote a made-up tool result instead of calling the tool; making it try again ({malformed}/2)."})
                nudge = ("Your previous reply contained text that looks like a tool result (for example <tool_response> or \"Created x (N chars)\"). "
                         "Nothing was executed: only the system produces tool results. Do NOT write results yourself. Call the tool now with the native tool-calling mechanism.")
                continue
            self._save(sid, spec.name, "assistant", content, calls or None)
            await emit({"type": "assistant_end", "agent": spec.name, "has_tool_calls": bool(calls), "text": content})
            last_text = content or last_text
            if not calls:
                printed = None if (wrote or not tools_on) else find_printed_file(user_text, content)
                if printed:
                    # The model printed the whole file instead of saving it: do it through the normal create_file path
                    # (approval card, diff, never overwrites) rather than ending the run with nothing on disk.
                    await emit({"type": "notice", "level": "info", "text": f"The model printed the file in chat instead of saving it. Saving it as {printed['path']} (needs your approval in Approval mode)."})
                    await emit({"type": "tool_call", "name": "create_file", "args": printed})
                    res = await self.tools.execute(ctx, "create_file", printed)
                    await emit({"type": "tool_result", "name": "create_file", "ok": res["ok"], "output": res["output"][:4000]})
                    self._save(sid, spec.name, "tool", res["output"], tool_name="create_file")
                    wrote = wrote or res["ok"]
                    acted = acted or res["ok"]
                if require_action and tools_on and not acted and not denied:
                    saved = []
                    for pf in find_printed_files(content):
                        await emit({"type": "notice", "level": "info", "text": f"The model printed {pf['path']} in chat instead of creating it. Saving it for you (needs your approval in Approval mode)."})
                        await emit({"type": "tool_call", "name": "create_file", "args": pf})
                        res = await self.tools.execute(ctx, "create_file", pf)
                        await emit({"type": "tool_result", "name": "create_file", "ok": res["ok"], "output": res["output"][:4000]})
                        self._save(sid, spec.name, "tool", res["output"], tool_name="create_file")
                        if res["ok"]:
                            saved.append(pf["path"])
                        elif res["output"].startswith("Permission denied"):
                            denied = True
                    if saved:
                        acted = wrote = True
                        nudge = (f"Zeus-Agent saved the file(s) you printed ({', '.join(saved)}) because you did not call a tool. From now on call create_file yourself "
                                 "(with the complete content). Continue the mission: create any files that are still missing, then run the tests with run_command.")
                        continue
                if require_action and tools_on and not acted and not denied and act_nudges < 2:
                    # Missions need real work. Small models often answer with a plan and stop: send them back to act.
                    act_nudges += 1
                    await emit({"type": "notice", "level": "info", "text": f"The model described what to do but did not do it; asking it to start now ({act_nudges}/2)."})
                    nudge = ("You described a plan, but NOTHING has been created or run yet. Do the work now: call create_file with the complete file content "
                             "(or run_command) for the first missing item. Do not describe or list steps again - act." + (f"\n{action_hint}" if action_hint else ""))
                    continue
                return {"status": "completed", "text": last_text, "wrote": wrote, "steps": steps}
            stuck = self._repeat_guard(recent, calls)
            for call in calls:
                fn = call.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                await emit({"type": "tool_call", "name": name, "args": args})
                wrote = wrote or name in ("create_file", "edit_file")
                if spec.allowed is not None and name not in spec.allowed:
                    res = {"ok": False, "output": f"Blocked: the tool '{name}' is not available to this agent. Tools you can call: {', '.join(sorted(spec.allowed))}."}
                elif stuck:
                    res = {"ok": False, "output": "You have repeated the same tool call several times without progress. Stop and summarize for the user what is blocking you."}
                else:
                    res = await self.tools.execute(ctx, name, args)
                    refused = res["output"].startswith(("Permission denied", "Blocked", "Invalid tool call", "unknown tool"))
                    # a command that ran and failed (e.g. a failing test run) is still work done; a refused or invalid call is not
                    acted = acted or (name in ("create_file", "edit_file", "delete_file", "run_command", "execute_code") and not refused)
                    st = ctx.stats
                    st["calls"] += 1
                    st["failed"] += 0 if res["ok"] else 1
                    st["recovered"] = st["recovered"] or (res["ok"] and st["failed"] > 0 and name in ("run_command", "execute_code", "edit_file", "create_file"))
                    denied = denied or res["output"].startswith(("Permission denied", "Blocked"))
                await emit({"type": "tool_result", "name": name, "ok": res["ok"], "output": res["output"][:4000]})
                if name in ("create_file", "edit_file") and isinstance(args, dict) and args.get("path") and not stuck:
                    wf = str(args["path"])
                    wfail[wf] = 0 if res["ok"] else wfail.get(wf, 0) + 1
                self._save(sid, spec.name, "tool", res["output"], tool_name=name)
                if not stuck:                                   # remember what the tool really answered, not the guard's own message
                    last_result = (name, res["output"])
            bad = max(wfail.items(), key=lambda kv: kv[1], default=("", 0))
            if bad[1] >= 4:                                                             # the same file could not be written four times in a row: say so and stop, instead of going round for ever
                await emit({"type": "error", "message": f"Stopped: {bad[0]} could not be changed after {bad[1]} tries (the edits did not match, or it already exists). Zeus-Agent will try again with a different approach."})
                return {"status": "loop_detected", "text": last_text, "wrote": wrote, "steps": steps}
            if bad[1] >= 2 and not nudge:                                               # two failed writes to one file: tell the model exactly how to get it done
                nudge = (f"Your last {bad[1]} attempts to change {bad[0]} failed. Do not edit it in pieces again. Call create_file with path \"{bad[0]}\", the COMPLETE new content of the file (keep everything that must stay), "
                         "and overwrite true: that replaces the file in one step. If you need the current content, call read_file on it first.")
            if stuck >= 2:
                if not forced_text:
                    # Before giving up, ask once for an answer in plain words: usually the model already has what it needs (an empty folder, a failing command)
                    # and only cannot stop calling the tool.
                    forced_text, tools_on = True, False
                    await emit({"type": "notice", "level": "info", "text": "The model kept calling the same tool, so Zeus-Agent is asking it to answer in words instead."})
                    seen = f" The last result was: {last_result[1].strip()[:300]!r}." if last_result else ""
                    nudge = ("You keep repeating the same tool call and it does not help. Do NOT call any tool again." + seen + " Reply to the user now in plain words, using what the "
                             "conversation already shows (for example: the folder is empty, or the command failed and why). If the user only said hello, greet them back. "
                             "If you need something from the user, ask.")
                    continue
                await emit({"type": "error", "message": "Stopped: the model kept repeating the same action. Try rephrasing, a larger model, or fewer constraints."})
                return {"status": "loop_detected", "text": last_text, "wrote": wrote, "steps": steps}
            if len(recent) >= 2 and recent[-1] == recent[-2] and not nudge:
                seen = f" The result was: {last_result[1].strip()[:300]!r}." if last_result else ""
                nudge = ("You just made the same tool call twice and got the same result, so calling it again will not change anything." + seen + " Use what you already know: "
                         "either take a different step, or answer the user in plain words now.")
        return {"status": "step_limit", "text": last_text, "wrote": wrote, "steps": steps}

    # ------------------------------------------------------------------ delegate_task: isolated subagents
    async def _delegate(self, ctx: ToolContext, session: dict, model: str, tasks: list[dict]) -> list[dict]:
        """Run each task as a subagent: its own conversation (a temporary session), only the tools of its role, no way to ask the user, plan, learn or delegate, a step limit; it returns its
        final text. They run at the same time. The user's permission rules apply to everything they do (a permission request names the subagent)."""
        from ..workspace.sessions import SessionManager
        from ..toolchain.engine import SCHEMA_BY_NAME
        sm = SessionManager(self.db)

        async def one(i: int, t: dict) -> dict:
            names = set(orch.DELEGATE_ROLES[t["role"]]) & (ctx.allowed if ctx.allowed is not None else set(orch.DELEGATE_ROLES[t["role"]]))      # never more than the parent may do
            child = sm.create(ctx.project["id"], f"Subagent {i + 1}: {t['goal'][:40]}", model, session.get("num_ctx"))
            tag = f"subagent-{i + 1}"

            async def emit(ev: dict):
                if ev.get("type") in ("tool_call", "permission_decision", "command_start", "command_output", "command_end", "file_change", "memory_saved", "skill_saved"):
                    await ctx.emit({**ev, "agent": tag, "subagent": i + 1})
            cctx = ToolContext(project=ctx.project, session_id=child["id"], agent=tag, perms=ctx.perms, db=self.db, runner=ctx.runner, emit=emit, request=ctx.request,
                               skills=ctx.skills, workspace=ctx.workspace, depth=1, allowed=names, write_set=ctx.write_set)
            spec = AgentSpec(name=tag, system_prompt=BASE_PROMPT, tools=[{"type": "function", "function": SCHEMA_BY_NAME[n]} for n in sorted(names) if n in SCHEMA_BY_NAME and (n != "use_skill" or ctx.skills)],
                             persona=SUBAGENT_NOTE.format(role=t["role"]), allowed=names)
            prompt = t["goal"] + (f"\n\nWhat you need to know:\n{t['context']}" if t["context"] else "")
            await ctx.emit({"type": "subagent", "index": i + 1, "status": "started", "goal": t["goal"][:200], "role": t["role"]})
            self._save(child["id"], "user", "user", prompt)
            try:
                res = await self.loop(cctx, sm.get(child["id"]), spec, model, True, prompt, step_limit=orch.DELEGATE_MAX_STEPS)
                status = "completed" if res["status"] == "completed" else res["status"]
                summary = (res["text"] or "").strip()[:3000] or "(the subagent finished without a report)"
                if status == "step_limit":
                    summary = f"(ran out of steps) {summary}"
            except Exception as e:  # noqa: BLE001 - one subagent failing must not take the others down
                status, summary = "error", f"{type(e).__name__}: {e}"
            finally:
                sm.delete(child["id"])
            await ctx.emit({"type": "subagent", "index": i + 1, "status": status, "summary": summary[:600]})
            return {"goal": t["goal"], "role": t["role"], "status": status, "summary": summary}
        return list(await asyncio.gather(*(one(i, t) for i, t in enumerate(tasks))))

    @staticmethod
    def _repeat_guard(recent: list[str], calls: list[dict]) -> int:
        """Detects non-progress: 3+ identical consecutive batches, or the same batch 5+ times
        within the last 14 (catches A-B-A-B oscillation). Returns >0 once triggered."""
        sig = json.dumps(calls, sort_keys=True, default=str)
        recent.append(sig)
        n = 0
        for s in reversed(recent):
            if s != sig:
                break
            n += 1
        if n >= 3:
            return n - 2
        return 2 if recent[-14:].count(sig) >= 5 else 0

    async def _usage(self, session, u, emit, timing=None):
        pin, pout = u.get("prompt_eval_count", 0) or 0, u.get("eval_count", 0) or 0
        dur = (u.get("eval_duration") or 0) / 1e9
        self.db.x("UPDATE sessions SET input_tokens=input_tokens+?, output_tokens=output_tokens+? WHERE id=?", (pin, pout, session["id"]))
        row = self.db.one("SELECT input_tokens,output_tokens FROM sessions WHERE id=?", (session["id"],))
        if timing:
            self.usagelog.record(session["id"], model=timing["model"], usage=u, started=timing["started"], first=timing["first"],
                                 ended=timing["ended"], ctx=timing["ctx"], tool_calls=timing["tool_calls"])
        if self.on_change:
            self.on_change(session["id"])
        await emit({"type": "usage", "prompt_tokens": pin, "output_tokens": pout,
                    "tokens_per_sec": round(pout / dur, 1) if dur else None,
                    "session_input": row["input_tokens"], "session_output": row["output_tokens"],
                    "context_used": pin + pout, "source": "ollama"})
