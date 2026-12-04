"""Cheap checks of a file's content that the write tools make before and after writing it (so a plan or a diagram never replaces working code)."""
from __future__ import annotations

import json

CODE_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".scss", ".java", ".go", ".rs", ".c", ".cpp", ".h", ".rb", ".php", ".sh", ".json", ".vue", ".svelte", ".kt", ".cs"}


def syntax_error(path: str, text: str) -> str | None:
    """Why a Python or JSON file is not valid ("invalid syntax (line 1): graph TD"), None when it is valid or of another kind."""
    try:
        if path.endswith(".py"):
            compile(text, path, "exec")
        elif path.endswith(".json"):
            json.loads(text)
    except SyntaxError as e:
        return f"{e.msg} (line {e.lineno}): {(e.text or '').strip()[:60]}"
    except ValueError as e:
        return str(e)[:100]
    return None
