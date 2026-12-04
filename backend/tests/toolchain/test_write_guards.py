"""A write that would wreck working code is refused with the way to do it right: a plan or diagram in a Python file, or most of a file deleted in one write."""
from app.orchestrator.sourcefiles import broken_files

GOOD = "def add(a, b):\n    return a + b\n" + "# padding\n" * 120


async def test_a_plan_written_over_valid_python_is_refused_and_the_file_is_left_alone(harness, ws_dir):
    h = harness("trusted")
    (ws_dir / "app.py").write_text(GOOD)
    r = await h.call("create_file", path="app.py", content="graph TD\n    A[Start] --> B[Read app.py]\n", reason="r", overwrite=True)
    assert not r["ok"] and "NOT written" in r["output"] and "not valid" in r["output"] and (ws_dir / "app.py").read_text() == GOOD


async def test_an_edit_that_breaks_the_syntax_is_refused(harness, ws_dir):
    h = harness("trusted")
    (ws_dir / "app.py").write_text(GOOD)
    r = await h.call("edit_file", path="app.py", old_str="def add(a, b):", new_str="def add(a, b:", reason="r")
    assert not r["ok"] and "NOT written" in r["output"] and (ws_dir / "app.py").read_text() == GOOD


async def test_cutting_most_of_a_code_file_in_one_write_is_refused_but_a_real_rewrite_is_not(harness, ws_dir):
    h = harness("trusted")
    (ws_dir / "app.py").write_text(GOOD)
    r = await h.call("create_file", path="app.py", content="x = 1\n", reason="r", overwrite=True)
    assert not r["ok"] and "deletes most of it" in r["output"] and (ws_dir / "app.py").read_text() == GOOD
    ok = await h.call("create_file", path="app.py", content=GOOD + "def sub(a, b):\n    return a - b\n", reason="r", overwrite=True)
    assert ok["ok"] and "def sub" in (ws_dir / "app.py").read_text()


async def test_documents_are_not_checked_and_a_new_broken_file_only_warns(harness, ws_dir):
    h = harness("trusted")
    (ws_dir / "notes.md").write_text("long " * 400)
    assert (await h.call("create_file", path="notes.md", content="short", reason="r", overwrite=True))["ok"]
    r = await h.call("create_file", path="new.py", content="graph TD\n", reason="r")
    assert r["ok"] and "WARNING" in r["output"] and "not valid" in r["output"]


def test_broken_files_lists_invalid_python_and_json_in_the_source_only(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "src" / "a.py").write_text("graph TD\n")
    (tmp_path / "src" / "b.json").write_text("{bad")
    (tmp_path / "src" / "ok.py").write_text("x = 1\n")
    (tmp_path / "docs" / "d.py").write_text("graph TD\n")
    out = broken_files(tmp_path, "docs")
    assert len(out) == 2 and out[0].startswith("src/a.py: invalid syntax (line 1)") and out[1].startswith("src/b.json")
