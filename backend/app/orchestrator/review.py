"""The soft check of a change request: does the diff do what was asked? The hard check (a source file really changed, orchestrator/pipeline.py) cannot tell a purple header from an unrelated edit.
A model reads the request and the diff and answers {"applied": bool, "reason": str}. It is a second opinion, never the only gate: a failed or unclear review passes, and the pipeline asks it at most once per run."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..toolchain.textedit import unified_diff
from .sourcefiles import source_files

MAX_FILE = 60_000                      # a bigger file is not snapshotted
MAX_TOTAL = 400_000
MAX_DIFF = 9000                        # characters of diff shown to the reviewer


def snapshot(root: Path, docs_rel: str) -> dict[str, str]:
    """{relative path: text} of the project's source files, for a diff afterwards."""
    out, total = {}, 0
    for rel in source_files(root, docs_rel):
        try:
            text = (root / rel).read_text()
        except (OSError, UnicodeDecodeError):
            continue
        if len(text) > MAX_FILE or total + len(text) > MAX_TOTAL:
            continue
        out[rel] = text
        total += len(text)
    return out


def diff_since(root: Path, docs_rel: str, before: dict[str, str]) -> str:
    now = snapshot(root, docs_rel)
    parts = [unified_diff(p, before.get(p, ""), now[p]) for p in sorted(now) if before.get(p) != now[p]]
    parts += [unified_diff(p, before[p], "") for p in sorted(before) if p not in now]
    return "\n".join(x for x in parts if x)


def fit_diff(diff: str, limit: int = MAX_DIFF) -> str:
    """The diff within `limit` characters with every changed file present: a long file's share is cut, not the files after it."""
    if len(diff) <= limit:
        return diff
    files = re.split(r"(?m)^(?=--- a/)", diff)
    share = max(400, limit // max(1, len(files)))
    return "\n".join(f[:share] + ("\n...[diff of this file shortened]" if len(f) > share else "") for f in files)[:limit + 200]


def prompt(change: str, diff: str) -> list[dict]:
    return [{"role": "system", "content": "You check whether a code change does what was asked. Answer with JSON only: {\"applied\": true|false, \"reason\": \"one sentence\"}. "
                                          "applied is true when the diff makes the requested change (a partly done request is false: say what is missing)."},
            {"role": "user", "content": f"Requested change:\n{change[:1500]}\n\nWhat the code change was (unified diff):\n{fit_diff(diff)}\n\nJSON:"}]


def parse(text: str) -> tuple[bool, str] | None:
    """(applied, reason) from the model's answer; None when it is not a clear verdict (then the review does not block)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("applied"), bool):
        return None
    return d["applied"], str(d.get("reason") or "")[:300]
