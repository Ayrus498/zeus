"""Stage progress and approvals, stored in `<project>/.zeus/orchestrator/state.json` (plus a readable run log). Written by this code only: the agent's file tools
cannot write under .zeus/."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path

from . import obsidian
from .stages import BY_N, CHANGELOG, DOCS_DIR, STAGES

STATUSES = ("pending", "running", "review", "approved", "stale", "failed")
MAX_ATTEMPTS = 3                       # a stage that failed this many times in a row stops until the user resets it


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


THREAD_MAX = 200                                                        # messages kept in the conversation beside the pipeline
THREAD_KINDS = ("request", "feedback", "change", "debug", "stage", "approved", "note")

MAIN = "main"                                                           # the first pipeline of a project: the original layout (docs/, .zeus/orchestrator/state.json)
PIPELINE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def pipelines_file(root: Path) -> Path:
    return root / ".zeus" / "orchestrator" / "pipelines.json"


def list_pipelines(project_path: str) -> list[dict]:
    """The pipelines of a project: the main one, then the ones added: [{"id", "name", "created"}]."""
    out = [{"id": MAIN, "name": "Main pipeline", "created": 0}]
    try:
        data = json.loads(pipelines_file(Path(project_path)).read_text())
        for p in data if isinstance(data, list) else []:
            if isinstance(p, dict) and isinstance(p.get("id"), str) and PIPELINE_ID.match(p["id"]) and p["id"] != MAIN:
                out.append({"id": p["id"], "name": str(p.get("name") or p["id"])[:80], "created": p.get("created") or 0,
                            **({"parent": p["parent"]} if isinstance(p.get("parent"), str) and PIPELINE_ID.match(p["parent"]) else {})})
    except (OSError, ValueError):
        pass
    return out


def add_pipeline(project_path: str, name: str, parent: str | None = None) -> dict:
    """A new pipeline in the project (its own request, stages, documents in docs/<id>/, state and run logs). The code in src/ and tests/ is shared, unless it is a child with its own worktree.
    `parent`: the id of the pipeline that spawned it (only the Orchestrator's spawn does this)."""
    root = Path(project_path)
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "pipeline"
    taken = {p["id"] for p in list_pipelines(project_path)}
    pid, n = base, 2
    while pid in taken or not PIPELINE_ID.match(pid):
        pid, n = f"{base}-{n}", n + 1
    entry = {"id": pid, "name": name.strip()[:80] or pid, "created": int(time.time()), **({"parent": parent} if parent else {})}
    items = [p for p in list_pipelines(project_path) if p["id"] != MAIN] + [entry]
    f = pipelines_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(items, indent=1))
    return entry


def remove_pipeline(project_path: str, pipeline: str) -> bool:
    """Forget a pipeline and its state and logs (its documents stay in docs/<id>/). The main pipeline cannot be removed."""
    if pipeline == MAIN:
        return False
    import shutil
    root = Path(project_path)
    items = [p for p in list_pipelines(project_path) if p["id"] not in (MAIN, pipeline)]
    if len(items) == len(list_pipelines(project_path)) - 1:
        return False
    pipelines_file(root).write_text(json.dumps(items, indent=1))
    shutil.rmtree(root / ".zeus" / "orchestrator" / "pipelines" / pipeline, ignore_errors=True)
    return True


class Store:
    def __init__(self, project_path: str, pipeline: str = MAIN, work: str | Path | None = None):
        if not PIPELINE_ID.match(pipeline):
            raise ValueError("bad pipeline id")
        self.home = Path(project_path)                                           # where the state, logs and console live: always the project folder
        self.pipeline = pipeline
        base = self.home / ".zeus" / "orchestrator"
        self.dir = base if pipeline == MAIN else base / "pipelines" / pipeline
        self.file = self.dir / "state.json"
        self.root = self.home                                                    # where the code and the documents are: the project, or the worktree of a child that has its own
        w = work or self._saved_work()
        if w and self.work_ok(w):
            self.root = Path(w)
        self.docs_rel = DOCS_DIR if pipeline == MAIN else f"{DOCS_DIR}/{pipeline}"      # where this pipeline's documents are, relative to the project
        self.docs = self.root / self.docs_rel

    def work_ok(self, w) -> bool:
        """A worktree is only believed when it is a folder made by Zeus-Agent for this project (under .zeus/worktrees): .zeus is untrusted input."""
        try:
            return Path(w).resolve().is_relative_to((self.home / ".zeus" / "worktrees").resolve()) and Path(w).is_dir()
        except (OSError, ValueError):
            return False

    def _saved_work(self) -> str | None:
        try:
            data = json.loads(self.file.read_text())
            return data.get("work") if isinstance(data, dict) and isinstance(data.get("work"), str) else None
        except (OSError, ValueError):
            return None

    # ---- state.json
    def fresh(self) -> dict:
        return {"version": 1, "request": "", "session_id": None, "session_uid": None, "current_run": None, "models": {}, "test_command": "", "auto_proceed": False, "launch": {}, "deploy": {"status": "pending", "reason": "", "updated": 0, "command": "", "skills": []}, "debug": [], "thread": [],
                "request_id": "", "parent": None, "write_set": [], "children": [], "work": "", "spawn": {"max_children": 4, "max_running": 2}, "merge": {"status": "none"},
                "stages": {str(s.n): {"status": "pending", "attempts": 0, "reason": "", "approved_sha": "", "updated": 0, "change": "", "skills": []} for s in STAGES}, "changes": []}

    def load(self) -> dict:
        st = self.fresh()
        try:
            data = json.loads(self.file.read_text())
            if isinstance(data, dict):
                for k in ("request", "session_id", "session_uid", "test_command", "current_run"):
                    st[k] = data.get(k, st[k])
                if isinstance(data.get("models"), dict):
                    st["models"] = {str(k): str(v) for k, v in data["models"].items() if v}
                for k, v in (data.get("stages") or {}).items():
                    if k in st["stages"] and isinstance(v, dict):
                        st["stages"][k].update({kk: v[kk] for kk in st["stages"][k] if kk in v})
                st["auto_proceed"] = data.get("auto_proceed") is True
                st["launch"] = data["launch"] if isinstance(data.get("launch"), dict) else {}
                if isinstance(data.get("deploy"), dict):
                    st["deploy"].update({k: data["deploy"][k] for k in st["deploy"] if k in data["deploy"]})
                st["thread"] = [m for m in data.get("thread", []) if isinstance(m, dict) and m.get("id") and m.get("kind")][-THREAD_MAX:]
                st["debug"] = [d for d in data.get("debug", []) if isinstance(d, dict) and d.get("id")][-30:]
                st["changes"] = [c for c in data.get("changes", []) if isinstance(c, dict)][-50:]
                self._load_children(st, data)
        except (OSError, ValueError):
            pass
        return st

    @staticmethod
    def _load_children(st: dict, data: dict) -> None:
        """The parent/child fields, read defensively: .zeus is untrusted, so every value is checked and capped."""
        rid = data.get("request_id")
        st["request_id"] = rid[:40] if isinstance(rid, str) else ""
        par = data.get("parent")
        if isinstance(par, dict) and isinstance(par.get("pipeline"), str) and PIPELINE_ID.match(par["pipeline"]):
            st["parent"] = {"pipeline": par["pipeline"], "request": str(par.get("request", ""))[:40]}
        ws = data.get("write_set")
        st["write_set"] = [w for w in ws if isinstance(w, str) and 0 < len(w) <= 200][:50] if isinstance(ws, list) else []
        if isinstance(data.get("work"), str):
            st["work"] = data["work"][:500]
        sp = data.get("spawn")
        if isinstance(sp, dict):
            for k, lo, hi in (("max_children", 1, 12), ("max_running", 1, 6)):
                v = sp.get(k)
                if isinstance(v, int) and not isinstance(v, bool):
                    st["spawn"][k] = max(lo, min(hi, v))
        kids = []
        for c in data.get("children", []) if isinstance(data.get("children"), list) else []:
            if isinstance(c, dict) and isinstance(c.get("id"), str) and PIPELINE_ID.match(c["id"]):
                kids.append({k: c[k] for k in ("id", "name", "request_id", "write_set", "status", "reason", "branch", "worktree", "waiting_for", "waiting_on", "spawned", "started", "finished", "result", "base", "in_main")
                             if k in c and isinstance(c[k], (str, int, float, bool, list, dict, type(None)))})
        st["children"] = kids[:24]
        m = data.get("merge")
        if isinstance(m, dict) and isinstance(m.get("status"), str):
            st["merge"] = {k: m[k] for k in ("status", "order", "merged", "skipped", "conflicts", "branch", "worktree", "message", "updated", "at") if k in m}

    def save(self, st: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        gi = self.home / ".zeus" / ".gitignore"
        if not gi.exists():
            gi.write_text("*\n")
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".state-")
        with os.fdopen(fd, "w") as f:
            json.dump(st, f, indent=2)
        os.replace(tmp, self.file)

    def mutate(self, state: dict, fn) -> dict:
        """Apply `fn` to the state as it is on disk right now, save it, and bring the caller's `state` up to date. A run that takes minutes must not write back an old copy
        over what the user changed meanwhile (the auto-proceed box, the models, the test command)."""
        fresh = self.load()
        fn(fresh)
        self.save(fresh)
        state.clear()
        state.update(fresh)
        return state

    def say(self, role: str, kind: str, text: str, **extra) -> dict:
        """One message in the conversation beside the pipeline: what the user sent (request, feedback, change, debug) or what Zeus-Agent answers (a stage is ready, an approval, a debug result).
        Written to the state on disk right now, so it is there for every page that reads the pipeline."""
        msg = {"id": uuid.uuid4().hex[:8], "role": role, "kind": kind if kind in THREAD_KINDS else "note", "text": text.strip()[:4000], "at": int(time.time()), **extra}
        state = self.mutate({}, lambda s: s["thread"].append(msg) or s.__setitem__("thread", s["thread"][-THREAD_MAX:]))
        obsidian.write_index(self, state, self.home.name)                           # the index note follows what happens
        return msg

    def log(self, line: str) -> None:
        """One readable line per event: every run leaves a trace."""
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / "runs.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {line}\n")

    # ---- documents
    def doc_path(self, name: str) -> Path:
        return self.docs / name

    def read_doc(self, name: str) -> str | None:
        try:
            return self.doc_path(name).read_text()
        except OSError:
            return None

    def write_doc(self, name: str, text: str) -> None:
        self.docs.mkdir(parents=True, exist_ok=True)
        self.doc_path(name).write_text(text)

    def append_changelog(self, entry: str) -> None:
        self.docs.mkdir(parents=True, exist_ok=True)
        p = self.docs / CHANGELOG
        head = "" if p.exists() else obsidian.frontmatter_for(self, 0, self.home.name, f"Changelog - {self.home.name}", ["zeus/changelog"]) + "# Changelog\n\nEvery change request and what it touched.\n"
        with open(p, "a") as f:
            f.write(head + f"\n## {time.strftime('%Y-%m-%d %H:%M')}\n{entry.strip()}\n")

    # ---- derived status
    def reconcile(self, st: dict) -> dict:
        """An approved document that changed on disk since the approval (edited by hand or by an agent) is back in review, and the later stages that were
        built on it are stale. Returns st (changed in place, saved when it changed)."""
        changed = False
        for s in STAGES:
            e = st["stages"][str(s.n)]
            if e["status"] == "approved":
                text = self.read_doc(s.doc)
                if text is None or sha(text) != e["approved_sha"]:
                    e.update(status="review" if text is not None else "pending", reason="The document changed after it was approved: approve it again." if text is not None else "The document is gone.", updated=int(time.time()))
                    for later in STAGES[s.n:]:
                        le = st["stages"][str(later.n)]
                        if le["status"] in ("approved", "review", "failed"):
                            le.update(status="stale", reason=f"{s.name} changed.", updated=int(time.time()))
                    changed = True
        if changed:
            self.save(st)
        return st


def can_run(st: dict, n: int, manual: bool = False) -> str | None:
    """None when stage n may start, else why not. `manual`: you asked for it, so a stage that failed several times can be tried again; the automatic chain (auto proceed) stops at the limit."""
    e = st["stages"][str(n)]
    if e["status"] == "running":
        return "This stage is already running."
    if n > 1 and st["stages"][str(n - 1)]["status"] != "approved":
        return f"Approve {BY_N[n - 1].name} first."
    if not manual and e["status"] == "failed" and e["attempts"] >= MAX_ATTEMPTS:
        return f"This stage failed {e['attempts']} times in a row. Reset it, change the request or the model, and try again."
    return None


def approve_stage(store: Store, state: dict, n: int, auto: bool = False) -> None:
    """Approve stage n (its document is waiting for review). Raises ValueError when it is not. `auto`: the auto-proceed box did it, not the user."""
    from .runlog import RunLog
    st = BY_N[n]
    text = store.read_doc(st.doc)
    if state["stages"][str(n)]["status"] != "review" or text is None:
        raise ValueError("Only a document that is waiting for review can be approved.")

    def apply(s: dict) -> None:
        s["stages"][str(n)].update(status="approved", reason="", approved_sha=sha(text), updated=int(time.time()))
    store.mutate(state, apply)
    store.log(f"{st.name}: approved" + (" automatically (auto proceed)" if auto else ""))
    store.say("system", "approved", f"{st.name} approved" + (" automatically." if auto else "."), stage=n)
    if state.get("current_run"):
        RunLog(store.dir).append(state["current_run"], "approved", stage=n, auto=auto)
