"""Per-step checkpoints: every recorded file write is a step; going back to a checkpoint undoes what came after it, file by file, through the permission engine."""
from app.toolchain import checkpoints

GOOD = "def add(a, b):\n    return a + b\n"


async def test_going_back_to_a_checkpoint_restores_edited_files_and_removes_created_ones(harness, ws_dir, db):
    h = harness("trusted", answers=["session"])                                      # (deleting a file is asked, in every mode)
    h.ctx.session_id = 1
    (ws_dir / "a.py").write_text(GOOD)
    cp0 = checkpoints.mark(db, 1)
    assert (await h.call("edit_file", path="a.py", old_str="a + b", new_str="a - b", reason="r"))["ok"]
    cp1 = checkpoints.mark(db, 1)
    assert (await h.call("create_file", path="b.py", content="x = 1\n", reason="r"))["ok"]
    assert (await h.call("edit_file", path="a.py", old_str="a - b", new_str="a * b", reason="r"))["ok"]
    assert cp1 > cp0 and checkpoints.mark(db, 1) > cp1
    res = await h.tools.revert_since(h.ctx, cp1)                                        # keep the first edit, undo what came after it
    assert res["restored"] == ["a.py"] and res["deleted"] == ["b.py"] and not res["skipped"]
    assert (ws_dir / "a.py").read_text() == GOOD.replace("a + b", "a - b") and not (ws_dir / "b.py").exists()
    res0 = await h.tools.revert_since(h.ctx, cp0)                                       # and all the way back (the revert itself is a step: it can be undone too)
    assert (ws_dir / "a.py").read_text() == GOOD and res0["restored"] == ["a.py"]


async def test_a_file_that_someone_else_changed_since_is_left_alone(harness, ws_dir, db):
    h = harness("trusted")
    h.ctx.session_id = 2
    (ws_dir / "a.py").write_text(GOOD)
    cp = checkpoints.mark(db, 2)
    await h.call("edit_file", path="a.py", old_str="a + b", new_str="a - b", reason="r")
    (ws_dir / "a.py").write_text("# the owner edited this by hand\n")
    res = await h.tools.revert_since(h.ctx, cp)
    assert res["skipped"] == ["a.py"] and (ws_dir / "a.py").read_text() == "# the owner edited this by hand\n"


async def test_a_revert_asks_permission_like_any_write(harness, ws_dir, db):
    h = harness("approval", answers=["reject"])
    h.ctx.session_id = 3
    (ws_dir / "a.py").write_text(GOOD)
    cp = checkpoints.mark(db, 3)
    db.x("INSERT INTO file_changes(session_id,project_id,path,op,before,after,created) VALUES(3,?,?,?,?,?,0)", (h.ctx.project["id"], "a.py", "edit", GOOD, "x = 1\n"))
    (ws_dir / "a.py").write_text("x = 1\n")
    res = await h.tools.revert_since(h.ctx, cp)
    assert res["denied"] == ["a.py"] and (ws_dir / "a.py").read_text() == "x = 1\n"


def test_steps_lists_the_recorded_writes_newest_first(db):
    for i, (p, a) in enumerate((("a.py", "x"), ("b.py", "yy"))):
        db.x("INSERT INTO file_changes(session_id,project_id,path,op,before,after,created) VALUES(9,1,?,?,NULL,?,?)", (p, "create", a, float(i)))
    s = checkpoints.steps(db, 9)
    assert [x["path"] for x in s] == ["b.py", "a.py"] and s[0]["size"] == 2 and checkpoints.mark(db, 9) == s[0]["id"] and checkpoints.mark(db, None) == 0
