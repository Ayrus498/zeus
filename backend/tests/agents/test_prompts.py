"""The system prompt tells the model where new files go. Small local models copy any layout they are shown, so the rule must be explicit."""
from app.agents.prompts import SYSTEM_PROMPT


def test_a_single_file_goes_in_the_project_root_not_in_an_invented_folder():
    p = SYSTEM_PROMPT
    assert "DIRECTLY in the project root" in p and "swap.c" in p
    assert "Never put it in a folder you made up (app/, src/, code/)" in p


def test_the_app_package_layout_is_only_for_real_python_applications():
    line = next(l for l in SYSTEM_PROMPT.splitlines() if "package `app/`" in l)
    assert "Only for a real Python application with several modules" in line
    assert SYSTEM_PROMPT.index("DIRECTLY in the project root") < SYSTEM_PROMPT.index("package `app/`")      # the general rule comes first
