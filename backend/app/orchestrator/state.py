"""Stage progress and approvals, stored in `<project>/.zeus/orchestrator/state.json` (plus a readable run log). Written by this code only: the agent's file tools
cannot write under .zeus/."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

from .stages import BY_N, CHANGELOG, DOCS_DIR, STAGES

STATUSES = ("pending", "running", "review", "approved", "stale", "failed")
MAX_ATTEMPTS = 3                       # a stage that failed this many times in a row stops until the user resets it


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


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
                out.append({"id": p["id"], "name": str(p.get("name") or p["id"])[:80], "created": p.get("created") or 0})
    except (OSError, ValueError):
        pass
    return out


def add_pipeline(project_path: str, name: str) -> dict:
    """A new pipeline in the project (its own request, stages, documents in docs/<id>/, state and run logs). The code in src/ and tests/ is shared."""
    root = Path(project_path)
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "pipeline"
    taken = {p["id"] for p in list_pipelines(project_path)}
    pid, n = base, 2
    while pid in taken or not PIPELINE_ID.match(pid):
        pid, n = f"{base}-{n}", n + 1
    entry = {"id": pid, "name": name.strip()[:80] or pid, "created": int(time.time())}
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
    def __init__(self, project_path: str, pipeline: str = MAIN):
        if not PIPELINE_ID.match(pipeline):
            raise ValueError("bad pipeline id")
        self.root = Path(project_path)
        self.pipeline = pipeline
        base = self.root / ".zeus" / "orchestrator"
        self.dir = base if pipeline == MAIN else base / "pipelines" / pipeline
        self.file = self.dir / "state.json"
        self.docs_rel = DOCS_DIR if pipeline == MAIN else f"{DOCS_DIR}/{pipeline}"      # where this pipeline's documents are, relative to the project
        self.docs = self.root / self.docs_rel

    # ---- state.json
    def fresh(self) -> dict:
        return {"version": 1, "request": "", "session_id": None, "current_run": None, "models": {}, "test_command": "", "auto_proceed": False,
                "stages": {str(s.n): {"status": "pending", "attempts": 0, "reason": "", "approved_sha": "", "updated": 0, "change": ""} for s in STAGES}, "changes": []}

    def load(self) -> dict:
        st = self.fresh()
        try:
            data = json.loads(self.file.read_text())
            if isinstance(data, dict):
                for k in ("request", "session_id", "test_command", "current_run"):
                    st[k] = data.get(k, st[k])
                if isinstance(data.get("models"), dict):
                    st["models"] = {str(k): str(v) for k, v in data["models"].items() if v}
                for k, v in (data.get("stages") or {}).items():
                    if k in st["stages"] and isinstance(v, dict):
                        st["stages"][k].update({kk: v[kk] for kk in st["stages"][k] if kk in v})
                st["auto_proceed"] = data.get("auto_proceed") is True
                st["changes"] = [c for c in data.get("changes", []) if isinstance(c, dict)][-50:]
        except (OSError, ValueError):
            pass
        return st

    def save(self, st: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        gi = self.root / ".zeus" / ".gitignore"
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
        head = "" if p.exists() else "# Changelog\n\nEvery change request and what it touched.\n"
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
                            le.update(status="stale", reason=f"Stage {s.n} ({s.name}) changed.", updated=int(time.time()))
                    changed = True
        if changed:
            self.save(st)
        return st


def can_run(st: dict, n: int) -> str | None:
    """None when stage n may start, else why not."""
    e = st["stages"][str(n)]
    if e["status"] == "running":
        return "This stage is already running."
    if n > 1 and st["stages"][str(n - 1)]["status"] != "approved":
        return f"Approve stage {n - 1} ({BY_N[n - 1].name}) first."
    if e["status"] == "failed" and e["attempts"] >= MAX_ATTEMPTS:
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
    store.log(f"stage {n} {st.name}: approved" + (" automatically (auto proceed)" if auto else ""))
    if state.get("current_run"):
        RunLog(store.dir).append(state["current_run"], "approved", stage=n, auto=auto)
