"""Child pipelines: the Orchestrator agent may split a request into children that run under path locks. Only this module creates them (the API refuses a hand-made second pipeline while one is
in progress). A child has its own documents, state, run log and conversation, a write set it may not step outside of, and, when it runs next to another child, its own git worktree and branch.

The rules live in code, not in a model's judgment: the depth and count caps, the lock table (locks.py), the worktrees (gitwork.py) and the merge, which the owner approves."""
from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

from . import gitwork, locks
from .runlog import RunLog
from .state import MAIN, Store, list_pipelines

MAX_DEPTH = 1
FINISHED = ("done", "failed", "stopped")


class SpawnError(Exception):
    """A refused spawn: the message goes back to the agent, which must escalate to the owner (ORCHESTRATION.md §7)."""


def log_event(store: Store, kind: str, **fields) -> None:
    """One event in the pipeline's current run log (a run is started when there is none)."""
    state = store.load()
    log = RunLog(store.dir)
    run = state.get("current_run")
    if not run or not log.read(run):
        run = log.new_run("children")
        store.mutate(state, lambda s: s.update(current_run=run))
    log.append(run, kind, **fields)


def project_children(project_path: str) -> list[tuple[str, dict]]:
    """Every child of every pipeline of the project: [(parent pipeline id, child record)]."""
    out = []
    for pl in list_pipelines(project_path):
        for c in Store(project_path, pl["id"]).load()["children"]:
            out.append((pl["id"], c))
    return out


def check_spawn(project_path: str, parent: Store, state: dict) -> None:
    """Raise SpawnError when the pipeline may not spawn another child: it is a child itself (depth), or a cap is reached."""
    if state.get("parent"):
        raise SpawnError("A child pipeline cannot create pipelines: the depth limit is 1 from the owner's request. Do your part yourself; the owner has been told.")
    if not state.get("request"):
        raise SpawnError("There is no request in this pipeline to split into children.")
    caps = state["spawn"]
    mine = [c for c in state["children"] if c.get("request_id") == state["request_id"]]
    if len(mine) >= caps["max_children"]:
        raise SpawnError(f"This request already has {len(mine)} children, the most it may have ({caps['max_children']}; `spawn.max_children` in the pipeline's state). Do the rest yourself; the owner has been told and can raise the limit.")
    running = [c for _, c in project_children(project_path) if c.get("status") == "running"]
    if len(running) >= caps["max_running"]:
        raise SpawnError(f"{len(running)} children are running in this project, the most at once ({caps['max_running']}). Wait for one to finish (children_status); the owner has been told.")


def new_record(child_id: str, name: str, request_id: str, write_set: list[str]) -> dict:
    return {"id": child_id, "name": name, "request_id": request_id, "write_set": write_set, "status": "queued", "reason": "", "branch": None, "worktree": None, "waiting_for": None,
            "waiting_on": None, "spawned": int(time.time()), "started": None, "finished": None, "result": None, "base": None, "in_main": False}


def update_child(parent: Store, child_id: str, **fields) -> None:
    def f(s: dict) -> None:
        for c in s["children"]:
            if c["id"] == child_id:
                c.update(fields)
    parent.mutate({}, f)


def test_summary(child: Store) -> dict:
    """What the child's own verification said, read from its test-results document (what the agent claims is not used)."""
    text = child.read_doc("07-test-results.md") or ""
    m = re.search(r"Verdict:\s*(PASSED|FAILED)", text)
    failing = re.findall(r"^- `([^`]+)`", text, re.M)[:20] if m and m.group(1) == "FAILED" else []
    return {"passed": None if not m else m.group(1) == "PASSED", "failing": failing, "document": f"{child.docs_rel}/07-test-results.md" if text else None}


def result_object(child: Store, rec: dict, status: str, changed: list[str]) -> dict:
    """What the parent reads of a child: its status, branch, changed files, test results and a short summary. Never its conversation."""
    state = child.load()
    notes = (child.read_doc("05-coding-notes.md") or "").strip()
    body = notes.split("\n---\n", 1)[1] if notes.startswith("---\n") and "\n---\n" in notes else notes                 # (past the Obsidian properties)
    first = next((l.strip(" #*-") for l in body.splitlines() if l.strip(" #*-") and not l.lstrip().startswith(("title:", "tags:", "aliases:"))), "")
    reason = next((e["reason"] for e in state["stages"].values() if e["status"] == "failed" and e["reason"]), "")
    return {"status": status, "branch": rec.get("branch"), "worktree": rec.get("worktree"), "changed_files": changed[:100], "tests": test_summary(child),
            "summary": (reason if status != "done" else first)[:400] or ("Finished." if status == "done" else "Did not finish.")}


def merge_eligibility(children: list[dict]) -> tuple[list[dict], list[dict]]:
    """(to merge, skipped) in the order of the plan (the order the children were spawned): a child that did not finish, or whose own verification did not pass, is never merged."""
    ok, skipped = [], []
    for c in children:
        tests = (c.get("result") or {}).get("tests") or {}
        (ok if c.get("status") == "done" and tests.get("passed") is True else skipped).append(c)
    return ok, skipped


def refresh_merge(parent: Store) -> dict:
    """Where the parent's merge step stands, from its children: none, waiting (a child is not finished), ready (owner approval needed), or what a merge already made of it."""
    state = parent.load()
    kids = state["children"]
    m = state["merge"]
    if m.get("status") in ("done", "conflict", "running"):
        return m
    if not kids:
        new = {"status": "none"}
    elif any(c["status"] not in FINISHED for c in kids):
        new = {"status": "waiting"}
    else:
        ok, skipped = merge_eligibility(kids)
        new = {"status": "ready", "order": [c["id"] for c in ok], "skipped": [{"id": c["id"], "why": c.get("reason") or (c.get("result") or {}).get("summary") or c["status"]} for c in skipped], "updated": int(time.time())}
    if new != {k: m.get(k) for k in new} or m.get("status") != new["status"]:
        parent.mutate(state, lambda s: s.__setitem__("merge", new))
        if new["status"] == "ready":
            log_event(parent, "merge_ready", order=new["order"], skipped=[x["id"] for x in new["skipped"]])
            parent.say("system", "note", "All children have finished. The merge waits for your approval: " + (", ".join(new["order"]) or "nothing to merge") + (f" (not merged: {', '.join(x['id'] for x in new['skipped'])})" if new["skipped"] else "") + ".", status="review")
    return parent.load()["merge"]


def run_merge(project_path: str, parent: Store) -> dict:
    """The merge step, after the owner approved it: the children's branches are merged, in order, into a new branch `zeus/<parent>/merged` (in its own worktree under .zeus/worktrees). It stops at the first
    conflict and tells the owner which files. Nothing is committed to the owner's branch and nothing is pushed. Returns the new merge state."""
    state = parent.load()
    kids = {c["id"]: c for c in state["children"]}
    order = [kids[i] for i in state["merge"].get("order", []) if i in kids]
    skipped = state["merge"].get("skipped", [])
    branches = [c["branch"] for c in order if c.get("branch")]
    now = int(time.time())
    log_event(parent, "merge_started", order=[c["id"] for c in order], branches=branches)
    if not branches:
        new = {"status": "done", "order": [c["id"] for c in order], "merged": [], "skipped": skipped, "message": "Nothing to merge: every child worked in the project folder itself, or none finished with passing tests.", "updated": now}
        parent.mutate(state, lambda s: s.__setitem__("merge", new))
        log_event(parent, "merge_done", merged=[])
        parent.say("system", "note", new["message"], status="approved")
        return new
    home = Path(project_path)
    target = f"zeus/{parent.pipeline}/merged"
    worktree = home / ".zeus" / "worktrees" / f"_merge-{parent.pipeline}"
    parent.mutate(state, lambda s: s["merge"].update(status="running", updated=now))
    try:
        base = gitwork.snapshot(home, "Zeus-Agent: the project as it is, the base of the merge")
        res = gitwork.merge_branches(home, worktree, target, base, branches)
    except gitwork.GitError as e:
        new = {"status": "conflict", "order": [c["id"] for c in order], "merged": [], "skipped": skipped, "conflicts": [], "message": f"The merge could not run: {e}", "updated": now}
        parent.mutate(state, lambda s: s.__setitem__("merge", new))
        log_event(parent, "merge_conflict", files=[], error=str(e)[:300])
        parent.say("system", "note", new["message"], status="failed")
        return new
    if res["conflict"]:
        c = res["conflict"]
        owner = next((k["id"] for k in order if k.get("branch") == c["branch"]), c["branch"])
        msg = (f"The merge stopped at {owner} ({c['branch']}): these files conflict with what was merged before it: {', '.join(c['files'])}. Nothing after it was merged, and nothing was committed to your branch. "
               f"Resolve it in the branch, or ask the Orchestrator to run {owner} after the other child.")
        new = {"status": "conflict", "order": [k["id"] for k in order], "merged": res["merged"], "skipped": skipped, "conflicts": c["files"], "branch": target, "message": msg, "updated": now}
        parent.mutate(state, lambda s: s.__setitem__("merge", new))
        log_event(parent, "merge_conflict", child=owner, files=c["files"], merged=res["merged"])
        parent.say("system", "note", msg, status="failed")
        return new
    new = {"status": "done", "order": [k["id"] for k in order], "merged": res["merged"], "skipped": skipped, "branch": target, "worktree": str(worktree), "updated": now,
           "message": f"Merged {len(res['merged'])} branch(es) into {target}. Your branch is untouched: merge or review {target} yourself (committing it to main stays with you)."}
    parent.mutate(state, lambda s: s.__setitem__("merge", new))
    log_event(parent, "merge_done", merged=res["merged"], branch=target)
    parent.say("system", "note", new["message"], status="approved")
    return new


__all__ = ["SpawnError", "check_spawn", "new_record", "update_child", "result_object", "merge_eligibility", "refresh_merge", "run_merge", "log_event", "project_children", "MAX_DEPTH", "FINISHED", "uuid", "MAIN"]
