"""Child pipelines under path locks: the lock manager, the caps, the write-set check, worktrees, the merge and what survives a crash. The model is scripted; git is real."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator import children as kids
from app.orchestrator import gitwork, locks
from app.orchestrator.runlog import RunLog
from app.orchestrator.spawner import Spawner
from app.orchestrator.state import Store, add_pipeline

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401

DOC = ("# Title\n\n" + "A real document with enough words in it to count as written. " * 3
       + "\n\n- FR-1: When the user asks, the system shall answer.\n  Acceptance: Given a running program, when asked, then it answers.\n- TC-1 | FR-1 | ask it | it answers\n")
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")


# ------------------------------------------------------------------ the lock manager (no model, no git)
def test_paths_are_normalised_and_unsafe_ones_refused():
    assert locks.normalize("./src//api/") == "src/api" and locks.normalize("src\\api\\x.py") == "src/api/x.py" and locks.normalize(".") == ""
    for bad in ("/etc/passwd", "../x", "src/../../x", "~/x"):
        with pytest.raises(ValueError):
            locks.normalize(bad)
    with pytest.raises(ValueError):
        locks.normalize_set([])
    with pytest.raises(ValueError):
        locks.normalize_set("src/")


def test_a_folder_lock_conflicts_with_every_path_below_it_and_only_those():
    o = locks.overlaps
    assert o("src/api", "src/api/routes.py") and o("src/api/routes.py", "src/api") and o("src/api", "src/api")
    assert not o("src/api", "src/api2.py") and not o("src/api", "src/ui") and not o("tests/a.py", "tests/b.py")
    assert o("", "anything/at/all")                                                 # the whole project conflicts with everything
    assert o("src/**/*.py", "src/api/x.py") and o("src/*.py", "src") and not o("src/*.py", "tests/x.py")      # a glob locks its literal prefix
    assert locks.conflicts(["docs/x.md", "src/api/"[:-1]], ["src/api/routes.py"]) == ("src/api", "src/api/routes.py")
    assert locks.conflicts(["src/ui"], ["src/api"]) is None


def test_a_write_set_allows_what_it_names_and_what_is_below_it():
    ws = ["src/api", "tests/test_api.py", "docs/*.md"]
    a = lambda p: locks.allowed(p, ws)  # noqa: E731
    assert a("src/api/routes.py") and a("src/api") and a("tests/test_api.py") and a("docs/a.md")
    assert not a("src/ui/page.py") and not a("src/api2.py") and not a("tests/test_other.py") and not a("../x") and not a("/etc/passwd")
    assert locks.allowed("anything", [""])


def test_acquire_queue_and_release(tmp_path):
    lm = locks.LockManager(tmp_path)
    assert lm.acquire("a", ["src/api/"]) == (True, None, "")
    ok, other, why = lm.acquire("b", ["src/api/routes.py"])
    assert not ok and other == "a" and why == "waiting for pipeline a on src/api"
    assert lm.waiting()["b"]["waiting_for"] == "a"
    assert lm.acquire("c", ["src/ui/"])[0]                                          # disjoint: runs at once
    assert not lm.acquire("b", ["src/api/routes.py"])[0] and set(lm.active()) == {"a", "c"}
    assert lm.release("a") and lm.acquire("b", ["src/api/routes.py"])[0]
    assert set(lm.active()) == {"b", "c"} and "b" not in lm.waiting()


def test_the_lock_file_is_untrusted_and_a_stale_lock_is_swept(tmp_path):
    f = tmp_path / ".zeus" / "orchestrator" / "locks.json"
    f.parent.mkdir(parents=True)
    f.write_text("not json")
    assert locks.LockManager(tmp_path).active() == {}
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    f.write_text(json.dumps({"active": {"old": {"write_set": ["src/"], "owner": {"pid": dead.pid, "boot": "another-boot"}, "since": 1},
                                        "evil": {"write_set": ["../../etc"], "owner": {"pid": 1, "boot": "x"}}, "bad": "x"}, "waiting": []}))
    lm = locks.LockManager(tmp_path)
    assert set(lm.active()) == {"old"}                                              # the entry that leaves the project is ignored, so is the one that is not an object
    assert lm.sweep() == ["old"] and lm.active() == {}                              # its holder is gone
    assert lm.acquire("new", ["src/"])[0]
    lm.release("new")
    f.write_text(json.dumps({"active": {"mine": {"write_set": ["src/"], "owner": {"pid": os.getpid(), "boot": locks.BOOT}}}}))
    assert lm.sweep() == [] and set(lm.active()) == {"mine"}                        # a lock of this process is never stale


# ------------------------------------------------------------------ the caps (depth, count, running)
def make_parent(tmp_path, name="main"):
    s = Store(str(tmp_path), name)
    st = s.load()
    st.update(request="a request long enough", request_id="r1")
    s.save(st)
    return s


def test_caps(tmp_path):
    parent = make_parent(tmp_path)
    kids.check_spawn(str(tmp_path), parent, parent.load())                          # fine at first
    st = parent.load()
    st["children"] = [kids.new_record(f"c{i}", f"c{i}", "r1", ["src/"]) for i in range(4)]
    parent.save(st)
    with pytest.raises(kids.SpawnError, match="at most|most it may have"):
        kids.check_spawn(str(tmp_path), parent, parent.load())                      # the default is 4 children per request
    st["spawn"]["max_children"] = 5                                                 # configurable in state.json
    parent.save(st)
    kids.check_spawn(str(tmp_path), parent, parent.load())
    st = parent.load()
    st["children"][0]["request_id"] = "an older request"
    st["children"] = st["children"][:1]
    parent.save(st)
    kids.check_spawn(str(tmp_path), parent, parent.load())                          # children of an older request do not count
    for i in range(2):                                                              # two running at once is the default limit
        st = parent.load()
        st["children"].append({**kids.new_record(f"r{i}", f"r{i}", "r1", ["x/"]), "status": "running"})
        parent.save(st)
    with pytest.raises(kids.SpawnError, match="running in this project"):
        kids.check_spawn(str(tmp_path), parent, parent.load())


def test_a_child_cannot_spawn(tmp_path):
    parent = make_parent(tmp_path)
    entry = add_pipeline(str(tmp_path), "kid", parent="main")
    child = Store(str(tmp_path), entry["id"])
    st = child.load()
    st.update(request="do the part", parent={"pipeline": "main", "request": "r1"}, write_set=["src/"])
    child.save(st)
    res = asyncio.run(Spawner(None, lambda *_: False).spawn({"path": str(tmp_path), "name": "p"}, child, {"name": "grandchild", "request": "do more of it please", "write_set": ["src/x/"]}))
    assert res["ok"] is False and "depth limit is 1" in res["message"]
    assert child.load()["children"] == []
    assert any("depth" in m["text"] or "cannot create pipelines" in m["text"] for m in child.load()["thread"])        # the owner is told in the conversation


def test_bad_write_sets_and_requests_are_refused_and_the_owner_is_told(tmp_path):
    parent = make_parent(tmp_path)
    sp = Spawner(None, lambda *_: False)
    for args in ({"name": "x", "request": "short", "write_set": ["src/"]}, {"name": "x", "request": "a complete request here", "write_set": ["../out"]},
                 {"name": "x", "request": "a complete request here", "write_set": []}):
        assert asyncio.run(sp.spawn({"path": str(tmp_path)}, parent, args))["ok"] is False
    assert len([m for m in parent.load()["thread"] if m["role"] == "system"]) == 3
    assert [e["kind"] for e in RunLog(parent.dir).read(parent.load()["current_run"])].count("spawn_refused") == 3


# ------------------------------------------------------------------ a project of git: the scripted model spawns children
@pytest.fixture
def family(api, monkeypatch):
    """A git project. The scripted model writes the documents of every stage; the PARENT's stage 5 spawns the children listed in `plan`; a child writes the files named in its request."""
    plan = {"spawn": [], "outside": False, "pause": 0.0}
    seen = {"calls": []}

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        m = re.search(r"STAGE (\d) of 7", last)
        if m and messages[-1]["role"] != "tool":
            n = int(m.group(1))
            doc = re.search(r"Write the document at (docs/[\w./-]+?\.md)", last).group(1)
            calls = []
            who = re.search(r"CHILD (\w+)", last)
            files = [f for f in (re.search(r"FILES: ([^\n]+)", last).group(1).split(";") if who and "FILES:" in last else [])]
            if n == 5 and who is None:
                for sp in plan["spawn"]:
                    calls.append({"function": {"name": "spawn_pipeline", "arguments": sp}})
                calls.append({"function": {"name": "create_file", "arguments": {"path": "src/core.py", "content": "CORE = 1\n", "reason": "code"}}})
            if n == 5 and who:
                if plan["pause"]:
                    await asyncio.sleep(plan["pause"])
                for f in [f for f in files if not f.startswith("tests/")]:
                    calls.append({"function": {"name": "create_file", "arguments": {"path": f, "content": "VALUE = 1\n", "reason": "code"}}})
                if plan["outside"]:
                    calls.append({"function": {"name": "create_file", "arguments": {"path": "src/elsewhere.py", "content": "x = 1\n", "reason": "sneaky"}}})
            if n == 6:
                for f in ([f for f in files if f.startswith("tests/")] if who else ["tests/test_parent.py"]):
                    calls.append({"function": {"name": "create_file", "arguments": {"path": f, "content": "def test_ok():\n    assert True\n", "reason": "tests"}}})
            calls.append({"function": {"name": "create_file", "arguments": {"path": doc, "content": DOC + f" stage {n}", "reason": "stage"}}})
            seen["calls"].append((n, bool(who)))
            yield {"message": {"role": "assistant", "content": "", "tool_calls": calls}}
        else:
            yield {"message": {"role": "assistant", "content": "Done."}}
        yield {"done": True, "prompt_eval_count": 10, "eval_count": 5, "eval_duration": 50_000_000}
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)

    p = project(api, "famproj")
    root = Path(p["path"])
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=root, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    git("init", "-q")
    (root / "README.md").write_text("hello\n")
    git("add", "-A")
    git("commit", "-q", "-m", "first")
    assert api.post(f"/api/orchestrator/projects/{p['id']}/adopt").status_code == 200       # an Orchestrator project (the studio lists those)
    api.put(f"/api/projects/{p['id']}/permissions", json={"mode": "trusted", "custom": {}})
    api.put(f"/api/orchestrator/{p['id']}/setup", json={"request": "PARENT: a service in parts", "models": {"coding": MODEL, "planning": MODEL, "review": MODEL}, "test_command": f"{sys.executable} -m pytest -q tests"})
    api.root, api.pid, api.plan, api.git, api.seen = root, p["id"], plan, git, seen
    return api


def run_stage(api, n):
    r = api.post(f"/api/orchestrator/{api.pid}/stages/{n}/run", json={"feedback": ""})
    assert r.status_code == 200, r.text
    for _ in range(300):
        v = api.get(f"/api/orchestrator/{api.pid}").json()
        if not v["running"] and v["stages"][n - 1]["status"] != "running":
            return v
        time.sleep(0.1)
    raise AssertionError("stage did not finish")


def settle(api):
    for _ in range(300):
        v = api.get(f"/api/orchestrator/{api.pid}").json()
        if not v["running"] and not any(x["status"] == "running" for x in v["stages"]):
            return v
        time.sleep(0.1)
    raise AssertionError("still running")


def parent_to_stage_5(api):
    run_stage(api, 1)
    for n in range(1, 5):
        assert api.post(f"/api/orchestrator/{api.pid}/stages/{n}/approve").status_code == 200      # (approving a stage starts the next one)
        settle(api)
    return api.get(f"/api/orchestrator/{api.pid}").json()


def children_of(api, pl="main"):
    return api.get(f"/api/orchestrator/{api.pid}/children", params={"pipeline": pl}).json()


def wait_children(api, pl="main", timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        c = children_of(api, pl)
        if c["children"] and all(k["status"] in kids.FINISHED for k in c["children"]):
            return c
        time.sleep(0.2)
    raise AssertionError(f"children did not finish: {children_of(api, pl)['children']}")


def events(api, pl="main"):
    store = Store(str(api.root), pl)
    return RunLog(store.dir).read(store.load()["current_run"])


def spawn_args(name, write_set, tag=None, files=None):
    """A spawn call of the scripted parent: the child writes `files` (default: the write set's files)."""
    files = files or [w for w in write_set if not w.endswith("/")] or [w + "mod.py" for w in write_set if w.endswith("/") and not w.startswith("tests")]
    return {"name": name, "request": f"CHILD {tag or name}: build this part of the service. FILES: {';'.join(files)}", "write_set": write_set}


@needs_git
def test_there_is_no_way_to_start_a_pipeline_by_hand_and_a_new_request_is_a_change_request(family):
    assert family.post(f"/api/orchestrator/{family.pid}/pipelines", json={"name": "second"}).status_code in (404, 405)          # no such route any more
    run_stage(family, 1)                                                           # stage 1 waits for approval: the project has work in it
    r = family.post(f"/api/orchestrator/{family.pid}/prompt", json={"text": "a whole new service", "intent": "request"})
    assert r.status_code == 200 and r.json()["intent"] == "change" and "taken as a change request" in r.json()["note"]
    assert [p["id"] for p in family.get(f"/api/orchestrator/{family.pid}/pipelines").json()["pipelines"]] == ["main"]       # no second pipeline came of it
    assert family.get(f"/api/orchestrator/{family.pid}").status_code == 200       # viewing and approving stay open


@needs_git
def test_disjoint_children_run_in_parallel_in_their_own_worktrees_and_the_write_set_is_enforced(family):
    family.plan["spawn"] = [spawn_args("api part", ["src/api/", "tests/test_api.py"], files=["src/api/mod.py", "tests/test_api.py"]), spawn_args("ui part", ["src/ui/", "tests/test_ui.py"], files=["src/ui/mod.py", "tests/test_ui.py"])]
    family.plan["pause"] = 1.0                                                     # keep them busy long enough to overlap
    family.plan["outside"] = True                                                  # and let each one try to write outside its write set
    parent_to_stage_5(family)
    c = wait_children(family)
    by = {k["id"]: k for k in c["children"]}
    assert set(by) == {"api-part", "ui-part"} and all(k["status"] == "done" for k in by.values()), by
    api_, ui = by["api-part"], by["ui-part"]
    assert api_["in_main"] is True and ui["in_main"] is False                      # the first one may use the project folder, the second has its own worktree
    assert ui["worktree"].startswith(str(family.root / ".zeus" / "worktrees")) and Path(ui["worktree"]).is_dir()
    assert api_["branch"] != ui["branch"] and ui["branch"] == "zeus/main/ui-part" and api_["branch"] == "zeus/main/api-part"
    ev = events(family)
    times = {(e["kind"], e.get("child")): e["t"] for e in ev if e["kind"] in ("lock_acquired", "child_returned")}
    assert times[("lock_acquired", "ui-part")] < times[("child_returned", "api-part")] and times[("lock_acquired", "api-part")] < times[("child_returned", "ui-part")]     # they overlapped
    kinds = {e["kind"] for e in ev}
    assert {"child_spawned", "lock_acquired", "worktree_created", "lock_released", "child_returned", "merge_ready"} <= kinds
    # AC4: the write outside the set was refused by the tool engine and is in the child's own run log
    log = Store(str(family.root), "api-part")
    refused = [e for e in RunLog(log.dir).read(log.load()["current_run"]) if e["kind"] == "write_refused"]
    assert refused and "write set" in refused[0]["reason"] and refused[0]["path"] == "src/elsewhere.py"
    assert not (family.root / "src" / "elsewhere.py").exists() and not (Path(ui["worktree"]) / "src" / "elsewhere.py").exists()
    assert (family.root / "src" / "api" / "mod.py").is_file() and (Path(ui["worktree"]) / "src" / "ui" / "mod.py").is_file() and not (family.root / "src" / "ui").exists()
    # the child returns an object to the parent: status, branch, changed files, tests, summary
    res = api_["result"]
    assert set(res) >= {"status", "branch", "changed_files", "tests", "summary"} and res["status"] == "done" and res["tests"]["passed"] is True and any(f.endswith("src/api/mod.py") for f in res["changed_files"])
    assert gitwork.git(family.root, "rev-parse", "--verify", ui["branch"]) and ui["result"]["changed_files"]
    # the child has its own documents, state and run log
    assert (Path(ui["worktree"]) / "docs" / "ui-part" / "01-srs.md").is_file() and (family.root / "docs" / "api-part" / "01-srs.md").is_file()
    assert Store(str(family.root), "ui-part").load()["parent"]["pipeline"] == "main" and Store(str(family.root), "ui-part").load()["write_set"] == ["src/ui", "tests/test_ui.py"]
    assert locks.LockManager(family.root).active() == {}                          # every lock was given back


@needs_git
def test_overlapping_children_never_run_at_the_same_time(family):
    family.plan["spawn"] = [spawn_args("folder", ["src/api/", "tests/test_folder.py"], files=["src/api/mod.py", "tests/test_folder.py"]), spawn_args("file", ["src/api/extra.py", "tests/test_file.py"], files=["src/api/extra.py", "tests/test_file.py"])]
    family.plan["pause"] = 1.2
    parent_to_stage_5(family)
    seen_waiting = False
    end = time.time() + 90
    while time.time() < end:
        c = children_of(family)
        for k in c["children"]:
            if k["status"] == "queued" and k["waiting_for"]:
                seen_waiting = True
                assert k["reason"].startswith("waiting for pipeline folder on src/api")           # the reason, visible in the studio
                studio = family.get("/api/orchestrator/studio").json()
                card = next(x for x in studio["pipelines"] if x["pipeline"]["id"] == "file")
                assert card["parent"]["pipeline"] == "main" and card["write_set"][0] == "src/api/extra.py"
                assert card["waiting_lock"] is None or card["waiting_lock"]["waiting_for"] == "folder"          # (the lock may have been given back between the two reads)
        if c["children"] and all(k["status"] in kids.FINISHED for k in c["children"]):
            break
        time.sleep(0.02)
    assert seen_waiting
    ev = events(family)
    t = {(e["kind"], e.get("child")): e["t"] for e in ev if e["kind"] in ("lock_acquired", "lock_released", "lock_waiting")}
    assert ("lock_waiting", "file") in t and t[("lock_acquired", "file")] >= t[("lock_released", "folder")]      # the second began only after the first gave its lock back
    assert all(k["status"] == "done" for k in children_of(family)["children"])


@needs_git
def test_the_merge_waits_for_the_owner_never_touches_the_owners_branch_and_merges_in_plan_order(family):
    family.plan["spawn"] = [spawn_args("zeta", ["src/zeta/", "tests/test_zeta.py"], files=["src/zeta/mod.py", "tests/test_zeta.py"]), spawn_args("alpha", ["src/alpha/", "tests/test_alpha.py"], files=["src/alpha/mod.py", "tests/test_alpha.py"])]
    family.plan["pause"] = 0.5
    parent_to_stage_5(family)
    c = wait_children(family)
    assert c["merge"]["status"] == "ready" and c["merge"]["order"] == ["zeta", "alpha"]          # the order the parent's plan lists
    head, branch = family.git("rev-parse", "HEAD"), family.git("rev-parse", "--abbrev-ref", "HEAD")
    assert family.post(f"/api/orchestrator/{family.pid}/merge/approve", headers={"origin": "https://evil.example"}).status_code == 403
    assert family.git("branch", "--list", "zeus/main/merged") == ""                                # nothing merged before the owner approves
    r = family.post(f"/api/orchestrator/{family.pid}/merge/approve")
    assert r.status_code == 200 and r.json()["merge"]["status"] == "done" and r.json()["merge"]["merged"] == ["zeus/main/zeta", "zeus/main/alpha"]
    assert family.git("rev-parse", "HEAD") == head and family.git("rev-parse", "--abbrev-ref", "HEAD") == branch          # AC9: the owner's branch was not committed to
    merged = r.json()["merge"]["branch"]
    files = family.git("ls-tree", "-r", "--name-only", merged).splitlines()
    assert "src/zeta/mod.py" in files and "src/alpha/mod.py" in files and "README.md" in files
    order = [l for l in family.git("log", "--merges", "--format=%s", merged).splitlines()]
    assert order == ["Zeus-Agent: merge zeus/main/alpha", "Zeus-Agent: merge zeus/main/zeta"]      # newest first: zeta was merged first
    assert {"merge_started", "merge_done"} <= {e["kind"] for e in events(family)}
    assert family.post(f"/api/orchestrator/{family.pid}/merge/approve").status_code == 409         # it is done


# ------------------------------------------------------------------ the merge, conflicts and children whose tests failed (real git, hand-made branches)
def repo(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=root, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    g("init", "-q", "-b", "main")
    (root / "shared.py").write_text("a = 1\nb = 2\nc = 3\n")
    g("add", "-A")
    g("commit", "-q", "-m", "base")
    return root, g


def branch_with(g, root, name, edits: dict):
    g("checkout", "-q", "-b", name, "main")
    for f, text in edits.items():
        (root / f).write_text(text)
    g("add", "-A")
    g("commit", "-q", "-m", name)
    g("checkout", "-q", "main")


def parent_with(root, kids_):
    parent = Store(str(root), "main")
    st = parent.load()
    st["children"] = kids_
    parent.save(st)
    return parent


def child_rec(cid, branch, passed=True, status="done"):
    return {**kids.new_record(cid, cid, "r", ["x/"]), "status": status, "branch": branch, "result": {"status": status, "tests": {"passed": passed}, "changed_files": [], "summary": "s"}}


@needs_git
def test_a_conflict_stops_the_merge_lists_the_files_and_merges_nothing_past_it(tmp_path):
    root, g = repo(tmp_path)
    branch_with(g, root, "zeus/main/one", {"one.py": "1\n"})
    branch_with(g, root, "zeus/main/two", {"shared.py": "a = 1\nb = 'two'\nc = 3\n"})
    branch_with(g, root, "zeus/main/three", {"shared.py": "a = 1\nb = 'three'\nc = 3\n"})
    branch_with(g, root, "zeus/main/four", {"four.py": "4\n"})
    parent = parent_with(root, [child_rec("one", "zeus/main/one"), child_rec("two", "zeus/main/two"), child_rec("three", "zeus/main/three"), child_rec("four", "zeus/main/four")])
    assert kids.refresh_merge(parent)["status"] == "ready"
    head = g("rev-parse", "HEAD")
    m = kids.run_merge(str(root), parent)
    assert m["status"] == "conflict" and m["conflicts"] == ["shared.py"] and m["merged"] == ["zeus/main/one", "zeus/main/two"]
    files = g("ls-tree", "-r", "--name-only", "zeus/main/merged").splitlines()
    assert "one.py" in files and "four.py" not in files                            # nothing after the conflicting child was merged
    assert g("rev-parse", "HEAD") == head and g("rev-parse", "--abbrev-ref", "HEAD") == "main"
    msg = [t for t in parent.load()["thread"] if "conflict" in t["text"]][0]["text"]
    assert "shared.py" in msg and "three" in msg and "nothing was committed to your branch" in msg   # the owner is told which files
    ev = [e for e in RunLog(parent.dir).read(parent.load()["current_run"]) if e["kind"] == "merge_conflict"]
    assert ev and ev[0]["files"] == ["shared.py"]


@needs_git
def test_a_child_whose_tests_failed_is_never_merged(tmp_path):
    root, g = repo(tmp_path)
    branch_with(g, root, "zeus/main/good", {"good.py": "1\n"})
    branch_with(g, root, "zeus/main/bad", {"bad.py": "1\n"})
    branch_with(g, root, "zeus/main/failed", {"failed.py": "1\n"})
    parent = parent_with(root, [child_rec("good", "zeus/main/good"), child_rec("bad", "zeus/main/bad", passed=False), child_rec("failed", "zeus/main/failed", status="failed", passed=None)])
    m = kids.refresh_merge(parent)
    assert m["order"] == ["good"] and {s["id"] for s in m["skipped"]} == {"bad", "failed"}
    res = kids.run_merge(str(root), parent)
    assert res["status"] == "done" and res["merged"] == ["zeus/main/good"]
    files = g("ls-tree", "-r", "--name-only", "zeus/main/merged").splitlines()
    assert "good.py" in files and "bad.py" not in files and "failed.py" not in files


@needs_git
def test_the_merge_waits_while_a_child_is_still_working(tmp_path):
    root, g = repo(tmp_path)
    parent = parent_with(root, [child_rec("a", "zeus/main/a"), {**child_rec("b", None), "status": "running", "result": None}])
    assert kids.refresh_merge(parent)["status"] == "waiting"
    assert kids.refresh_merge(parent_with(root, []))["status"] == "none"


# ------------------------------------------------------------------ a crash
def test_a_killed_backend_leaves_no_lock_and_its_child_is_marked_failed_with_a_reason(tmp_path):
    """AC6: a child holds a lock, the backend dies (a lock held by another boot of a process that is gone), the next start releases it and fails the child."""
    parent = make_parent(tmp_path)
    entry = add_pipeline(str(tmp_path), "worker", parent="main")
    child = Store(str(tmp_path), entry["id"])
    cs = child.load()
    cs["stages"]["5"].update(status="running")
    cs.update(parent={"pipeline": "main", "request": "r1"}, write_set=["src/"])
    child.save(cs)
    st = parent.load()
    st["children"] = [{**kids.new_record(entry["id"], "worker", "r1", ["src/"]), "status": "running"}]
    parent.save(st)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lf = tmp_path / ".zeus" / "orchestrator" / "locks.json"
    lf.write_text(json.dumps({"active": {entry["id"]: {"write_set": ["src/"], "owner": {"pid": dead.pid, "boot": "the-killed-backend"}, "since": 1}}}))
    sp = Spawner(None, lambda *_: False)
    assert sp.recover(str(tmp_path)) == [entry["id"]]
    assert locks.LockManager(tmp_path).active() == {}
    rec = parent.load()["children"][0]
    assert rec["status"] == "failed" and "backend stopped" in rec["reason"] and "lock was released" in rec["reason"]
    assert child.load()["stages"]["5"]["status"] == "failed" and "backend stopped" in child.load()["stages"]["5"]["reason"]
    assert "lock_released" in {e["kind"] for e in RunLog(parent.dir).read(parent.load()["current_run"])}
    assert sp.recover(str(tmp_path)) == []                                            # nothing left to do the second time


def test_the_api_start_runs_the_recovery(tmp_path):
    """The real start-up path: a new app over a data folder that has a stale lock cleans it."""
    from ..workspace.test_layout import make
    client, app = make(tmp_path)
    proj = tmp_path / "p"
    proj.mkdir()
    p = client.post("/api/orchestrator/projects", json={"path": str(proj)}).json()["project"]
    parent = Store(str(proj), "main")
    st = parent.load()
    st["children"] = [{**kids.new_record("kid", "kid", "r", ["src/"]), "status": "running"}]
    parent.save(st)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lf = proj / ".zeus" / "orchestrator" / "locks.json"
    lf.parent.mkdir(parents=True, exist_ok=True)
    lf.write_text(json.dumps({"active": {"kid": {"write_set": ["src/"], "owner": {"pid": dead.pid, "boot": "old"}}}}))
    client2, app2 = make(tmp_path)                                                   # the restart
    assert p["id"] and locks.LockManager(proj).active() == {} and parent.load()["children"][0]["status"] == "failed"


@needs_git
def test_without_git_children_run_one_at_a_time_with_the_reason_logged_and_nothing_to_merge(family):
    shutil.rmtree(family.root / ".git")                                            # not a repository any more: no worktrees are possible
    family.plan["spawn"] = [spawn_args("one", ["src/one/", "tests/test_one.py"], files=["src/one/mod.py", "tests/test_one.py"]), spawn_args("two", ["src/two/", "tests/test_two.py"], files=["src/two/mod.py", "tests/test_two.py"])]
    family.plan["pause"] = 0.4
    parent_to_stage_5(family)
    c = wait_children(family)
    assert all(k["status"] == "done" and k["worktree"] is None and k["in_main"] for k in c["children"])
    ev = events(family)
    t = {(e["kind"], e.get("child")): e["t"] for e in ev if e["kind"] in ("lock_acquired", "lock_released")}
    assert t[("lock_acquired", "two")] >= t[("lock_released", "one")]              # one at a time, although their write sets are disjoint
    waits = [e for e in ev if e["kind"] == "lock_waiting"]
    assert waits and "not a git repository" in waits[0]["reason"]
    assert any(e["kind"] == "children_sequential" and "not a git repository" in e["reason"] for e in ev)
    r = family.post(f"/api/orchestrator/{family.pid}/merge/approve").json()
    assert r["merge"]["status"] == "done" and "Nothing to merge" in r["merge"]["message"]
    assert not (family.root / ".zeus" / "worktrees").exists() or not list((family.root / ".zeus" / "worktrees").iterdir())
