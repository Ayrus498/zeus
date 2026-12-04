"""Durable, human-readable copies of Zeus-Agent's conversations, kept where they belong (the full map is in workspace/layout.py):

  <project>/.zeus/chat/sessions/        the conversations of that folder's chat       <project>/.zeus/orchestrator/sessions/   the Orchestrator's
  ~/.zeus/chat/<session id>/            a conversation that has no folder
  ~/.zeus/settings.json                 the tool's settings (Ollama endpoint, default model/context, ...): no list of projects, no conversations

SQLite is the live index; these files are the durable copy, so a conversation survives a lost database and travels with its folder (and goes when the folder goes).
On start-up, and when a project is added or opened, anything found here that the database lacks is restored; older layouts (`<project>/.zeus/sessions`) are moved to the new one.

Security: permission modes are NEVER read from these files (a cloned repo must not be able to pre-grant itself "trusted" mode); imported sessions are schema-validated and size-limited;
the agent's file tools cannot write here.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path

from ..core.database import Database, now
from . import eventlog, layout, usagefiles

log = logging.getLogger("zeus.persist")
VERSION = 1
UID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_SESSION_BYTES = 64 * 1024 * 1024
ROLES = {"user", "assistant", "tool", "system"}
SETTING_KEYS = ("ollama_url", "default_model", "default_num_ctx", "auto_code_model", "auto_think_model", "auto_skills", "learning", "orchestrator_created", "sandbox")
DEBOUNCE_S = 1.0

PROJECT_README = """# .zeus

This folder is written by the Zeus-Agent desktop app. Everything Zeus-Agent keeps about this folder is here, so it moves and goes with the folder.

- `chat/sessions/<id>.json` - one file per conversation of the chat (messages, tool calls, model, context size, token counts); `chat/usage/<id>.jsonl` - its token usage
- `chat/events/<id>.jsonl`, `orchestrator/events/<id>.jsonl` - the event log of each conversation: one JSON line per thing that happened (model calls, tool calls and results, permission decisions, notices), numbered
- `orchestrator/` - the Orchestrator's pipelines (state, console, run logs) and its conversations (`orchestrator/sessions`, `orchestrator/usage`, `orchestrator/events`)
- `memory.md` - notes the agent keeps about this project; `skills/`, `agents/` - this project's own skills and agents
- `project.json` - project preferences (never permissions)

It is git-ignored by default (`.gitignore` inside contains `*`) because conversations may contain code or secrets you pasted.
Delete this folder to forget the history for this project. Do not edit session files while Zeus-Agent is running.
"""


def zeus_home() -> Path:
    return layout.tool_home()


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class ZeusFiles:
    def __init__(self, db: Database, home: Path | None = None):
        self.db = db
        self.home = Path(home) if home else zeus_home()
        self._timers: dict[int, threading.Timer] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ paths
    @staticmethod
    def project_dir(project_path: str | Path) -> Path:
        return Path(project_path) / ".zeus"

    def _prepare_project_dir(self, project_path: str, scope: str = "chat") -> Path:
        d = self.project_dir(project_path)
        (d / (scope if scope in layout.SCOPES else "chat") / "sessions").mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        if not (d / ".gitignore").exists():
            _atomic_write(d / ".gitignore", "*\n")
        if not (d / "README.md").exists():
            _atomic_write(d / "README.md", PROJECT_README)
        return d

    # ------------------------------------------------------------ writing
    def write_session(self, sid: int) -> bool:
        """Write one session snapshot. Never raises: persistence must not break the agent."""
        try:
            s = self.db.one("SELECT * FROM sessions WHERE id=?", (sid,))
            if not s:
                return False
            p = self.db.one("SELECT * FROM projects WHERE id=?", (s["project_id"],))
            if not p or not Path(p["path"]).is_dir():
                return False                                                                      # (a deleted folder is not made again)
            scratch = layout.is_scratch(p["path"])
            scope = s.get("scope") or "chat"
            msgs = self.db.q("SELECT agent,role,content,tool_calls,tool_name,created FROM messages WHERE session_id=? ORDER BY id", (sid,))
            for m in msgs:
                m["tool_calls"] = json.loads(m["tool_calls"]) if m["tool_calls"] else None
            missions = self.db.q("SELECT name,title,objective,criteria,status,round,max_rounds,plan,log,created,updated FROM missions WHERE session_id=? ORDER BY id", (sid,))
            for ms in missions:
                for k in ("criteria", "plan", "log"):
                    try:
                        ms[k] = json.loads(ms[k])
                    except Exception:
                        ms[k] = [] if k != "plan" else {}
            doc = {"version": VERSION, "missions": missions, "uid": s["uid"], "title": s["title"], "model": s["model"], "last_model": s["last_model"], "agent": s["agent"], "num_ctx": s["num_ctx"],
                   "summary": s["summary"], "summary_msgs": s["summary_msgs"], "summary_updated": s["summary_updated"],
                   "created": s["created"], "updated": s["updated"], "input_tokens": s["input_tokens"],
                   "output_tokens": s["output_tokens"], "messages": msgs}
            text = json.dumps(doc, ensure_ascii=False, indent=1)
            if scratch:                                                                           # no folder: ~/.zeus/chat/<id>/session.json
                target = layout.folderless_session(s["uid"], self.home)
                target.parent.mkdir(parents=True, exist_ok=True)
                os.chmod(target.parent, 0o700)
                _atomic_write(target, text)
            else:
                d = self._prepare_project_dir(p["path"], scope)
                target = layout.session_file(p["path"], scope, s["uid"])
                _atomic_write(target, text)
                self._write_project_json(p, d)
            self._drop_stale_copies(s["uid"], None if scratch else p["path"], target, sid)
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("could not write session %s to .zeus: %s", sid, e)
            return False

    def _drop_stale_copies(self, uid: str, project_path: str | None, keep: Path, sid: int) -> None:
        """A conversation moved (it got a folder, or the Orchestrator took it): its copies at the old places go, and its token usage is settled at the new place first."""
        old = [f for f in layout.every_place(project_path, uid, self.home) if f != keep and f.is_file() and not f.is_symlink()]
        if not old:
            return
        usagefiles.reconcile(self.db, sid, self.home)
        for f in old:
            f.unlink(missing_ok=True)
        gone = layout.folderless_dir(uid, self.home)
        if project_path and gone.is_dir() and not gone.is_symlink():
            shutil.rmtree(gone, ignore_errors=True)                                              # (its usage file moved with it)

    def _write_project_json(self, p: dict, d: Path) -> None:
        s = self.db.one("SELECT model,num_ctx FROM sessions WHERE project_id=? ORDER BY updated DESC LIMIT 1", (p["id"],)) or {}
        _atomic_write(d / "project.json", json.dumps({"version": VERSION, "name": p["name"], "last_model": s.get("model"),
                                                      "last_num_ctx": s.get("num_ctx")}, indent=1))

    def schedule(self, sid: int) -> None:
        """Debounced write: bursts of messages during a run produce one file write per second."""
        with self._lock:
            t = self._timers.pop(sid, None)
            if t:
                t.cancel()
            t = threading.Timer(DEBOUNCE_S, self._fire, args=(sid,))
            t.daemon = True
            self._timers[sid] = t
            t.start()

    def cancel_pending(self) -> None:
        """Drop every scheduled write (a reset must not be undone by a write that was already queued)."""
        with self._lock:
            for t in self._timers.values():
                t.cancel()
            self._timers.clear()

    def _fire(self, sid: int) -> None:
        with self._lock:
            self._timers.pop(sid, None)
        self.write_session(sid)

    def flush(self) -> None:
        """Write everything that is pending now (run end, shutdown)."""
        with self._lock:
            pending = list(self._timers.items())
            self._timers.clear()
        for sid, t in pending:
            t.cancel()
            self.write_session(sid)

    def remove_session(self, sid: int) -> None:
        """Delete the file of a session (call BEFORE deleting the DB row)."""
        try:
            with self._lock:
                t = self._timers.pop(sid, None)
                if t:
                    t.cancel()
            row = self.db.one("SELECT s.uid, p.path FROM sessions s JOIN projects p ON p.id=s.project_id WHERE s.id=?", (sid,))
            if row and layout.valid_uid(row["uid"]):
                for f in layout.every_place(row["path"], row["uid"], self.home):
                    if not f.is_symlink():
                        f.unlink(missing_ok=True)
                for ev in [layout.folderless_events(row["uid"], self.home), *( [layout.events_file(row["path"], s, row["uid"]) for s in layout.SCOPES] )]:
                    eventlog.remove(ev)                                                              # the conversation's event log, every segment
                loc = usagefiles.where(self.db, sid, self.home)
                if loc:
                    usagefiles.remove(loc)
                gone = layout.folderless_dir(row["uid"], self.home)
                if gone.is_dir() and not gone.is_symlink():
                    shutil.rmtree(gone, ignore_errors=True)
        except Exception as e:  # noqa: BLE001
            log.warning("could not remove session file: %s", e)

    # ------------------------------------------------------------ user-level settings
    def write_home(self) -> None:
        """~/.zeus/settings.json: the tool's settings only. Which projects exist is not recorded here: that is the folders' own business (each has its `.zeus`)."""
        try:
            doc = {"version": VERSION, **{k: self.db.get_setting(k) for k in SETTING_KEYS}}
            self.home.mkdir(parents=True, exist_ok=True)
            os.chmod(self.home, 0o700)
            _atomic_write(self.home / "settings.json", json.dumps(doc, indent=1))
        except Exception as e:  # noqa: BLE001
            log.warning("could not write %s: %s", self.home / "settings.json", e)

    def restore_home(self) -> dict:
        """Fill in settings and projects the database lacks from ~/.zeus/settings.json, then restore their sessions."""
        out = {"settings": 0, "projects": 0, "sessions": 0}
        f = self.home / "settings.json"
        try:
            doc = json.loads(f.read_text("utf-8")) if f.is_file() and f.stat().st_size < 1_000_000 else None
        except Exception as e:  # noqa: BLE001
            log.warning("ignoring unreadable %s: %s", f, e)
            doc = None
        if isinstance(doc, dict):
            for k in SETTING_KEYS:
                v = doc.get(k)
                if v not in (None, "") and self.db.get_setting(k) is None and isinstance(v, (str, int)):
                    if k == "ollama_url" and not str(v).startswith(("http://", "https://")):
                        continue
                    self.db.set_setting(k, str(v))
                    out["settings"] += 1
            for pr in doc.get("projects", []) if isinstance(doc.get("projects"), list) else []:
                path = pr.get("path") if isinstance(pr, dict) else None
                if not isinstance(path, str) or not os.path.isabs(path) or not Path(path).is_dir():
                    continue
                if not self.db.one("SELECT id FROM projects WHERE path=?", (path,)):
                    lo = pr.get("last_opened") if isinstance(pr.get("last_opened"), (int, float)) else now()
                    self.db.x("INSERT INTO projects(name,path,last_opened,kind) VALUES(?,?,?,?)", (Path(path).name, path, lo, "orchestrator" if pr.get("kind") == "orchestrator" else "chat"))
                    out["projects"] += 1
        for p in self.db.q("SELECT * FROM projects"):
            out["sessions"] += self.restore_project(p)
        chats = self.home / "chat"
        if chats.is_dir() and not chats.is_symlink() and any(d.is_dir() and layout.valid_uid(d.name) for d in chats.iterdir()):      # conversations with no folder
            from .projects import ProjectManager
            out["sessions"] += self.restore_folderless(ProjectManager(self.db).scratch())
        out["usage"] = usagefiles.reconcile_all(self.db)                               # the token usage of every conversation: files and database made to agree
        return out

    # ------------------------------------------------------------ restoring sessions
    def restore_project(self, project: dict) -> int:
        """Import the conversations found in <project>/.zeus/chat/sessions and .zeus/orchestrator/sessions that the database does not have yet (after moving an older layout to this one),
        and bring back the token usage of every conversation of the folder."""
        if not Path(project["path"]).is_dir():
            return 0
        if layout.is_scratch(project["path"]):
            return self.restore_folderless(project)
        self.migrate_legacy(project)
        n = 0
        for scope in layout.SCOPES:
            sdir = layout.scope_dir(project["path"], scope) / "sessions"
            if not sdir.is_dir() or sdir.is_symlink():
                continue
            known = {r["uid"] for r in self.db.q("SELECT uid FROM sessions WHERE project_id=?", (project["id"],))}
            for f in sorted(sdir.glob("*.json")):
                n += self._import_file(project["id"], f, scope, known)
        for r in self.db.q("SELECT id FROM sessions WHERE project_id=?", (project["id"],)):
            usagefiles.reconcile(self.db, r["id"], self.home)
        return n

    def restore_folderless(self, scratch_project: dict) -> int:
        """Conversations that have no folder: ~/.zeus/chat/<id>/session.json (and their usage)."""
        root = self.home / "chat"
        if not root.is_dir() or root.is_symlink():
            return 0
        n = 0
        known = {r["uid"] for r in self.db.q("SELECT uid FROM sessions WHERE project_id=?", (scratch_project["id"],))}
        for d in sorted(root.iterdir()):
            f = d / "session.json"
            if d.is_dir() and not d.is_symlink() and layout.valid_uid(d.name) and f.is_file() and not f.is_symlink():
                n += self._import_file(scratch_project["id"], f, "chat", known, uid=d.name)
        for r in self.db.q("SELECT id FROM sessions WHERE project_id=?", (scratch_project["id"],)):
            usagefiles.reconcile(self.db, r["id"], self.home)
        return n

    def _import_file(self, project_id: int, f: Path, scope: str, known: set[str], uid: str | None = None) -> int:
        uid = uid or f.stem
        try:
            if f.stat().st_size > MAX_SESSION_BYTES or not layout.valid_uid(uid) or uid in known:
                return 0
            if self.db.one("SELECT id FROM sessions WHERE uid=?", (uid,)):
                return 0                          # the same conversation is already attached to another project row
            return 1 if self._import(project_id, uid, json.loads(f.read_text("utf-8")), scope) else 0
        except Exception as e:  # noqa: BLE001
            log.warning("skipping unreadable session file %s: %s", f, e)
            return 0

    def migrate_legacy(self, project: dict) -> int:
        """Move what older versions kept in <project>/.zeus/sessions and .zeus/usage to chat/ or orchestrator/ (a conversation the Orchestrator made, known from the database or from its title,
        goes to orchestrator/). Returns how many session files moved. Never overwrites a file that is already in the new place."""
        z = self.project_dir(project["path"])
        old = z / "sessions"
        if not old.is_dir() or old.is_symlink():
            return 0
        moved = 0
        for f in sorted(old.glob("*.json")):
            uid = f.stem
            if not layout.valid_uid(uid) or f.is_symlink():
                continue
            row = self.db.one("SELECT scope FROM sessions WHERE uid=?", (uid,))
            scope = row["scope"] if row else None
            if scope not in layout.SCOPES:
                try:
                    title = str(json.loads(f.read_text("utf-8")).get("title", ""))
                except Exception:  # noqa: BLE001
                    title = ""
                scope = "orchestrator" if title.startswith("Orchestrator") else "chat"
            for src, dst in ((f, layout.session_file(project["path"], scope, uid)), (layout.legacy_usage(project["path"], uid), layout.usage_file(project["path"], scope, uid)),
                             (layout.legacy_usage(project["path"], uid).with_suffix(".jsonl.bak"), layout.usage_file(project["path"], scope, uid).with_suffix(".jsonl.bak"))):
                if src.is_file() and not src.is_symlink():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.exists():
                        src.unlink(missing_ok=True)
                    else:
                        os.replace(src, dst)
                        moved += 1 if src == f else 0
            if row and row["scope"] != scope:
                self.db.x("UPDATE sessions SET scope=? WHERE uid=?", (scope, uid))
        for d in (old, z / "usage"):                                                              # the old folders go when they are empty
            try:
                d.rmdir()
            except OSError:
                pass
        return moved

    def _import(self, project_id: int, uid: str, doc, scope: str = "chat") -> bool:
        if not isinstance(doc, dict) or doc.get("version") != VERSION or not isinstance(doc.get("messages"), list):
            return False

        def num(v, default=0):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default

        def txt(v, default=None, limit=200):
            return v[:limit] if isinstance(v, str) else default
        title = txt(doc.get("title"), "Restored session", 120) or "Restored session"
        created, updated = num(doc.get("created"), now()), num(doc.get("updated"), now())
        sid = self.db.x("INSERT INTO sessions(project_id,title,model,num_ctx,created,updated,input_tokens,output_tokens,uid,last_model,agent,scope) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (project_id, title, txt(doc.get("model")), int(num(doc.get("num_ctx"), 0)) or None, created, updated,
                         int(num(doc.get("input_tokens"))), int(num(doc.get("output_tokens"))), uid, txt(doc.get("last_model")),
                         txt(doc.get("agent"), None, 48), scope if scope in layout.SCOPES else "chat"))
        summ = txt(doc.get("summary"), None, 20000)
        if summ:                                    # a rolling summary of the first N messages (see agent/summary.py)
            n = int(num(doc.get("summary_msgs"), 0))
            self.db.x("UPDATE sessions SET summary=?, summary_msgs=?, summary_updated=? WHERE id=?", (summ, max(0, min(n, len(doc["messages"]))), num(doc.get("summary_updated"), now()), sid))
        for m in doc["messages"]:
            if not isinstance(m, dict) or m.get("role") not in ROLES or not isinstance(m.get("content", ""), str):
                continue
            tc = m.get("tool_calls")
            tc = json.dumps(tc) if isinstance(tc, list) else None
            self.db.x("INSERT INTO messages(session_id,agent,role,content,tool_calls,tool_name,created) VALUES(?,?,?,?,?,?,?)",
                      (sid, txt(m.get("agent"), "coder", 40) or "coder", m["role"], m.get("content", ""), tc, txt(m.get("tool_name"), None, 80), num(m.get("created"), now())))
        for ms in doc.get("missions", []) if isinstance(doc.get("missions"), list) else []:
            if not isinstance(ms, dict):
                continue
            self.db.x("INSERT INTO missions(session_id,name,title,objective,criteria,status,round,max_rounds,plan,log,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (sid, txt(ms.get("name"), "mission.md", 120), txt(ms.get("title"), "Mission", 120), txt(ms.get("objective"), "", 1500),
                       json.dumps(ms.get("criteria") if isinstance(ms.get("criteria"), list) else []), txt(ms.get("status"), "stopped", 20),
                       int(num(ms.get("round"))), int(num(ms.get("max_rounds"), 5)) or 5,
                       json.dumps(ms.get("plan") if isinstance(ms.get("plan"), dict) else {}), json.dumps(ms.get("log") if isinstance(ms.get("log"), list) else []),
                       num(ms.get("created"), now()), num(ms.get("updated"), now())))
        usagefiles.reconcile(self.db, sid, self.home)       # its token usage comes back with it (the usage file next to the session file)
        return True
