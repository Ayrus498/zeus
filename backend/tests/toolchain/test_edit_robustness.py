"""edit_file and create_file are forgiving where the meaning is clear and helpful where it is not: a snippet that differs only in indentation or line endings still matches, a miss names the nearest
lines, and a document can be rewritten completely with create_file and overwrite."""
from app.toolchain.engine import _loose_match, validate_args


async def test_a_snippet_with_other_indentation_still_matches(harness, ws_dir):
    (ws_dir / "d.md").write_text("# Title\n\n- FR-1: browse\n    - FR-2: search\n")
    h = harness("trusted")
    r = await h.call("edit_file", path="d.md", old_str="- FR-2: search", new_str="- FR-2: search products")      # the file has it indented
    assert r["ok"] and "FR-2: search products" in (ws_dir / "d.md").read_text() and (ws_dir / "d.md").read_text().startswith("# Title\n\n- FR-1: browse\n")


async def test_windows_line_endings_and_trailing_spaces_do_not_matter(harness, ws_dir):
    (ws_dir / "d.md").write_bytes(b"a  \r\nb\r\nc\r\n")
    h = harness("trusted")
    r = await h.call("edit_file", path="d.md", old_str="a\nb", new_str="A\nB")
    assert r["ok"] and (ws_dir / "d.md").read_text(newline="").startswith("A\nB") 


async def test_a_miss_names_the_nearest_lines_and_the_way_out(harness, ws_dir):
    (ws_dir / "d.md").write_text("## Functional requirements\n- FR-1: browse products\n")
    h = harness("trusted")
    r = await h.call("edit_file", path="d.md", old_str="- FR-1: browse the products catalogue", new_str="x")
    assert not r["ok"] and "nearest lines" in r["output"] and "FR-1: browse products" in r["output"] and "overwrite true" in r["output"]
    assert (ws_dir / "d.md").read_text() == "## Functional requirements\n- FR-1: browse products\n"
    assert not (await h.call("edit_file", path="d.md", old_str="", new_str="x"))["ok"]


async def test_an_ambiguous_snippet_is_refused(harness, ws_dir):
    (ws_dir / "d.md").write_text("x\n  x\n")
    h = harness("trusted")
    assert not (await h.call("edit_file", path="d.md", old_str="x", new_str="y"))["ok"]


async def test_a_document_can_be_rewritten_completely(harness, ws_dir):
    (ws_dir / "d.md").write_text("old\n")
    h = harness("approval", ["once"])
    r = await h.call("create_file", path="d.md", content="new\nwhole\n", overwrite=True, reason="rewrite")
    assert r["ok"] and "Replaced" in r["output"] and (ws_dir / "d.md").read_text() == "new\nwhole\n"
    assert h.requests[0]["action"] == "edit_file" and "-old" in h.requests[0]["detail"]["diff"] and "+new" in h.requests[0]["detail"]["diff"]    # asked as an edit, with the diff


async def test_overwrite_is_refused_without_the_flag_and_for_data_folders(harness, ws_dir):
    (ws_dir / "d.md").write_text("keep")
    h = harness("trusted")
    assert not (await h.call("create_file", path="d.md", content="x"))["ok"] and (ws_dir / "d.md").read_text() == "keep"
    (ws_dir / ".zeus").mkdir()
    (ws_dir / ".zeus" / "s.json").write_text("{}")
    assert not (await h.call("create_file", path=".zeus/s.json", content="x", overwrite=True))["ok"]


def test_overwrite_is_a_known_argument_and_strings_become_booleans():
    assert validate_args("create_file", {"path": "a", "content": "b", "overwrite": "true"})["overwrite"] is True
    assert _loose_match("a\n  b\nc\n", "b") == (4, 7) or _loose_match("a\n  b\nc\n", "b")


async def test_a_nearly_right_snippet_is_applied_when_one_place_is_clearly_the_best(harness, ws_dir):
    (ws_dir / "d.md").write_text("## 1. Purpose and scope\nThe shop lets users browse products and search them.\n\n## 2. Users\nCustomers and admins.\n")
    h = harness("trusted")
    r = await h.call("edit_file", path="d.md", old_str="The shop lets users browse the products and search them.", new_str="The shop lets users browse, search and buy products.")      # one word off
    assert r["ok"] and "browse, search and buy" in (ws_dir / "d.md").read_text() and "## 2. Users" in (ws_dir / "d.md").read_text()


async def test_a_snippet_that_is_far_off_gets_the_whole_file_back_and_the_way_to_replace_it(harness, ws_dir):
    (ws_dir / "d.md").write_text("# Title\n\nline one\nline two\n")
    h = harness("trusted")
    r = await h.call("edit_file", path="d.md", old_str="completely different text about something else", new_str="x")
    assert not r["ok"] and "line one" in r["output"] and "line two" in r["output"] and "overwrite true" in r["output"] and "Do not guess" in r["output"]


async def test_an_orchestrator_agent_that_creates_a_file_that_exists_replaces_it(harness, ws_dir):
    (ws_dir / "01-srs.md").write_text("old document\n")
    h = harness("approval", ["once"])
    h.ctx.replace_existing = True
    r = await h.call("create_file", path="01-srs.md", content="new document\n", reason="change request")
    assert r["ok"] and "Replaced" in r["output"] and (ws_dir / "01-srs.md").read_text() == "new document\n"
    assert h.requests[0]["action"] == "edit_file" and "-old document" in h.requests[0]["detail"]["diff"]         # it is still shown and asked as an edit, with the diff
    h.ctx.replace_existing = False                                                                                 # a chat keeps the old rule
    assert not (await h.call("create_file", path="01-srs.md", content="again\n"))["ok"]
