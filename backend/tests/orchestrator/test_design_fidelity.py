"""A design that plans a toolkit is not satisfied by code that quietly does without it (a text menu instead of the planned window)."""
from __future__ import annotations

from app.orchestrator.sourcefiles import unmet_toolkits

LLD = "# LLD\n* `ui_component/gtk.h`: GTK library for building the user interface.\n* Instead of Qt we use GTK.\n"


def test_a_planned_toolkit_that_no_file_uses_is_reported(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ui.c").write_text('#include <stdio.h>\nint main(void){ printf("menu\\n"); }\n')
    (tmp_path / "Makefile").write_text("fu: src/ui.c\n\tgcc src/ui.c -o fu\n")
    assert unmet_toolkits(LLD, tmp_path) == ["GTK"]                                   # (Qt is named only to say it is not used)


def test_a_toolkit_used_in_the_code_or_the_build_is_met(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ui.c").write_text("#include <gtk/gtk.h>\nint main(void){ gtk_init(0,0); }\n")
    assert unmet_toolkits(LLD, tmp_path) == []
    (tmp_path / "src" / "ui.c").write_text("int main(void){ return 0; }\n")
    (tmp_path / "Makefile").write_text("CFLAGS = `pkg-config --cflags gtk+-3.0`\n")
    assert unmet_toolkits(LLD, tmp_path) == []


def test_a_design_without_a_toolkit_asks_for_nothing(tmp_path):
    (tmp_path / "a.py").write_text("print(1)\n")
    assert unmet_toolkits("# LLD\nA Flask-free script that prints.\n", tmp_path) == []
    assert unmet_toolkits("", tmp_path) == []


def test_the_implementation_check_fails_with_what_is_missing_and_the_fix_round_names_the_way_out(tmp_path):
    from types import SimpleNamespace

    from app.orchestrator.pipeline import Pipeline
    from app.orchestrator.stages import BY_N
    from app.orchestrator.state import Store
    store = Store(tmp_path)
    store.write_doc("04-lld.md", LLD)
    store.write_doc("05-coding-notes.md", "# Notes\n\nA text menu was built instead. " * 3)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ui.c").write_text("int main(void){ return 0; }\n")
    p = Pipeline(SimpleNamespace(db=None, provider=None, tools=None))
    ok, reason = p._check(store, BY_N[5], [{"type": "run_end", "status": "completed"}], "", "")
    assert not ok and "does not use what the detailed design plans: GTK" in reason
    fix = p._fix_prompt(store, BY_N[5], "", reason, [], [reason])
    assert "update the build file" in fix and "keep what already works" in fix.lower()
