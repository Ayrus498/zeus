"""The closed learning loop, after Hermes Agent: Zeus-Agent learns from its own work and the next conversation starts with what it learned.

Three parts, run after a request has been answered (never in the middle of one):
- Nudges. Every few turns (setting `learn_memory_every`, 8) the conversation is looked at for what is worth remembering about the user and the project; after a request that took real work
  (`learn_skill_calls` tool calls, 6; an error that was then solved; or a correction from the user) it is looked at for a skill to keep.
- Review. One call to the same model with the recent conversation, what is already remembered and the skills that exist, asking for a small JSON answer: memory changes, at most one new
  skill, and fixes to skills that were just used. Everything written passes the same checks as the tools (size limits, injection scan, no hidden characters).
- Use. Memory goes into the next prompts, skills are chosen by the engine from the request (workspace/skillselect.py), and a skill that was used and then fixed gets better.
Off with the setting `learning` = off, and never in read-only mode (nothing may be written). Every write is announced in the chat ("Learned: ...") and can be undone from the Memory and
Skills pages. `session_search` (the search_history tool) is the fourth part: earlier conversations can be searched when the user refers to them."""
from __future__ import annotations

import json
import re
import time

from ..memory import project_memory, user_memory
from ..workspace import agentkit

MEMORY_EVERY, SKILL_CALLS = 8, 6
MAX_DIGEST = 9000
CORRECTION = re.compile(r"\b(no[,.! ]|not what i|that'?s (wrong|not)|wrong|incorrect|actually|instead|don'?t|do not|stop |should (have|be)|i said|i meant|why did you)", re.I)

SYSTEM = """You review a conversation between a user and a coding agent, and decide what the agent should keep for next time. Reply with JSON only, no other text:
{"memory": [{"target": "user|notes|project", "action": "add|patch|remove", "content": "...", "old_text": "..."}],
 "skill": null or {"name": "...", "description": "one line: when to use it", "triggers": "comma, separated, words", "tags": "comma, separated", "instructions": "## When to Use\\n...\\n## Procedure\\n1. ...\\n## Pitfalls\\n- ...\\n## Verification\\n..."},
 "patches": [{"name": "an existing skill", "old_string": "exact text in it", "new_string": "better text"}]}
Rules:
- memory target "user" = who the user is and what they prefer (about 1,300 characters in all); "notes" = environment facts and conventions that hold across projects (about 2,200 in all); "project" = decisions and conventions of this project. One or two sentences per entry, durable facts only.
- Save: stated preferences, corrections the user made, environment facts, conventions, decisions. Do not save: what is easy to find again (file contents, command output), one-off details, anything already remembered, secrets.
- skill: only when a non-trivial, multi-step way of doing something worked, an error was solved, or the user corrected the approach, and no listed skill covers it. A procedure with checkable steps, under 40 lines, no names or details of this one task.
- patches: only for a listed skill that was used in this conversation and turned out wrong or incomplete; replace one exact piece of it.
- When nothing is worth keeping, reply {"memory": [], "skill": null, "patches": []}. Most conversations deserve nothing."""


def settings(db) -> dict:
    def num(key, default):
        try:
            return max(1, int(db.get_setting(key) or default))
        except ValueError:
            return default
    return {"on": db.get_setting("learning") != "off", "memory_every": num("learn_memory_every", MEMORY_EVERY), "skill_calls": num("learn_skill_calls", SKILL_CALLS)}


def counters(db, sid: int) -> dict:
    try:
        c = json.loads(db.get_setting(f"learn:{sid}") or "{}")
    except ValueError:
        c = {}
    return {"turns": int(c.get("turns", 0)), "last_msg": int(c.get("last_msg", 0))}


def due(cfg: dict, c: dict, stats: dict, user_text: str) -> tuple[bool, bool]:
    """(memory review due, skill review due) after a request that ended well. `stats`: calls, failed, recovered, saved (something was already saved this run)."""
    if not cfg["on"] or stats.get("saved"):
        return False, False
    corrected = bool(CORRECTION.search(user_text[:600]))
    skill = stats["calls"] >= cfg["skill_calls"] or (stats.get("recovered") and stats["calls"] >= 3) or (corrected and stats["calls"] >= 2)
    memory = c["turns"] >= cfg["memory_every"] or corrected
    return memory, skill


def digest(rows: list[dict]) -> str:
    out = []
    for r in rows:
        text = " ".join((r["content"] or "").split())
        if r["role"] == "tool":
            out.append(f"[tool {r.get('tool_name') or ''}] {text[:220]}")
        elif r["role"] == "assistant":
            calls = ""
            if r.get("tool_calls"):
                try:
                    calls = " (calls " + ", ".join(c.get("function", {}).get("name", "?") for c in json.loads(r["tool_calls"])) + ")"
                except ValueError:
                    pass
            out.append(f"AGENT: {text[:500]}{calls}")
        elif r["role"] == "user":
            out.append(f"USER: {text[:700]}")
    s = "\n".join(out)
    return s[-MAX_DIGEST:]


def messages(rows: list[dict], project_path: str | None, skills: list[dict], used: list[str]) -> list[dict]:
    mem = []
    for t, label in (("user", "About the user"), ("notes", "Notes")):
        es = user_memory.entries(t)
        mem.append(f"{label} ({len(es)}): " + (" § ".join(es)[:1500] if es else "nothing yet"))
    if project_path:
        p = project_memory.read(project_path).strip()
        mem.append("This project: " + (p[:1200] if p else "nothing yet"))
    names = "\n".join(f"- {s['name']}: {s['description'][:100]}" for s in skills[:40]) or "none"
    user = (f"What is already remembered:\n{chr(10).join(mem)}\n\nSkills that exist:\n{names}\n\nSkills used in this conversation: {', '.join(used) or 'none'}\n\n"
            f"The conversation:\n{digest(rows)}")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse(text: str) -> dict:
    """The model's reply as {memory, skill, patches}; anything malformed is dropped, nothing is trusted."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1)
    a, b = t.find("{"), t.rfind("}")
    try:
        data = json.loads(t[a:b + 1]) if a >= 0 < b else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    mem = []
    for m in (data.get("memory") if isinstance(data.get("memory"), list) else [])[:6]:
        if isinstance(m, dict) and m.get("target") in ("user", "notes", "project") and m.get("action") in ("add", "patch", "remove"):
            mem.append({k: str(m.get(k) or "").strip()[:400] for k in ("target", "action", "content", "old_text")})
    skill = data.get("skill")
    if isinstance(skill, dict) and str(skill.get("name", "")).strip() and str(skill.get("instructions", "")).strip():
        skill = {"name": " ".join(str(skill["name"]).split())[:60], "description": " ".join(str(skill.get("description", "")).split())[:300],
                 "triggers": agentkit.as_list(skill.get("triggers", "")), "tags": agentkit.as_list(skill.get("tags", "")), "instructions": str(skill["instructions"])[:agentkit.MAX_BODY]}
    else:
        skill = None
    patches = [{k: str(p.get(k) or "") for k in ("name", "old_string", "new_string")} for p in (data.get("patches") if isinstance(data.get("patches"), list) else [])[:3]
               if isinstance(p, dict) and p.get("name") and p.get("old_string") and p.get("new_string") is not None]
    return {"memory": mem, "skill": skill, "patches": patches}


def apply(plan: dict, ctx, skills: list[dict]) -> list[dict]:
    """Write what the review decided; returns the events to announce. A change that fails a check is skipped, not forced."""
    events: list[dict] = []
    root = None if ctx.project.get("scratch") else ctx.project["path"]
    for m in plan["memory"]:
        try:
            if m["target"] == "project":
                if not root:
                    continue
                if m["action"] == "add":
                    stored, added = project_memory.append(root, m["content"])
                    stored = stored[2:]
                elif m["action"] == "patch":
                    stored, added = project_memory.patch(root, m["old_text"], m["content"]), True
                else:
                    stored, added = project_memory.remove(root, m["old_text"]), True
            else:
                if m["action"] == "add":
                    stored, added = user_memory.add(m["target"], m["content"])
                elif m["action"] == "patch":
                    stored, added = user_memory.patch(m["target"], m["old_text"], m["content"]), True
                else:
                    stored, added = user_memory.remove(m["target"], m["old_text"]), True
        except (ValueError, OSError):
            continue
        if added:
            events.append({"type": "memory_saved", "note": stored, "added": True, "target": m["target"], "action": m["action"], "learned": True})
    for p in plan["patches"]:
        try:
            saved = agentkit.patch_skill(root, p["name"], p["old_string"], p["new_string"])
        except agentkit.KitError:
            continue
        events.append({"type": "skill_saved", "slug": saved["slug"], "name": saved["name"], "scope": saved["scope"], "patched": True, "learned": True})
    sk = plan["skill"]
    if sk and not any(s["slug"] == agentkit.slugify(sk["name"]) for s in skills):
        d = {"name": sk["name"], "description": sk["description"] or sk["name"], "instructions": sk["instructions"]}
        if len(d["instructions"]) >= 80 and not _suspect(d["instructions"]):
            try:
                scope = "user" if not root else "project"
                saved = agentkit.save("skill", scope, root, d["name"], d["description"], d["instructions"], triggers=sk["triggers"], tags=[*sk["tags"], "learned"])
                events.append({"type": "skill_saved", "slug": saved["slug"], "name": saved["name"], "scope": saved["scope"], "learned": True})
            except agentkit.KitError:
                pass
    return events


def _suspect(text: str) -> bool:
    try:
        user_memory.check_entry(text[:4000])
        return False
    except ValueError:
        return True


def announce(events: list[dict]) -> str:
    bits = []
    for e in events:
        if e["type"] == "memory_saved":
            bits.append(f"memory ({e['target']}): {e['note'][:90]}")
        else:
            bits.append(f"{'improved' if e.get('patched') else 'new'} skill {e['name']}")
    return "Learned: " + "; ".join(bits)


async def review(engine, ctx, session: dict, model: str, user_text: str) -> list[dict]:
    """After a request: count the turn, and when a review is due run it and write the result. Returns the events announced (empty most of the time). Never raises."""
    db = engine.db
    try:
        cfg = settings(db)
        if not cfg["on"] or ctx.perms.policy_for("edit_file") == "deny":
            return []
        sid = session["id"]
        c = counters(db, sid)
        c["turns"] += 1
        stats = ctx.stats
        want_mem, want_skill = due(cfg, c, stats, user_text)
        if not (want_mem or want_skill):
            db.set_setting(f"learn:{sid}", json.dumps(c))
            return []
        rows = db.q("SELECT role, content, tool_name, tool_calls FROM messages WHERE session_id=? AND id>? ORDER BY id", (sid, c["last_msg"]))
        last = db.one("SELECT MAX(id) AS m FROM messages WHERE session_id=?", (sid,))
        c = {"turns": 0, "last_msg": int((last or {}).get("m") or 0)}
        db.set_setting(f"learn:{sid}", json.dumps(c))
        skills = ctx.skills() if ctx.skills else []
        msgs = messages(rows, None if ctx.project.get("scratch") else ctx.project["path"], skills, stats.get("skills", []))
        text = await engine.provider.chat_once(model, msgs, min(int(session.get("num_ctx") or 8192), 16384), {"temperature": 0.2}, False)
        events = apply(parse(text), ctx, skills)
        for e in events:
            await ctx.emit(e)
        if events:
            await ctx.emit({"type": "notice", "level": "info", "text": announce(events)})
            if engine.on_change:
                engine.on_change(sid)
        db.set_setting("learn_last", json.dumps({"at": int(time.time()), "what": announce(events) if events else "nothing worth keeping"}))
        return events
    except Exception as e:  # noqa: BLE001 - learning is a help; it never makes a request fail
        engine.last_learning_error = f"{type(e).__name__}: {e}"
        return []
