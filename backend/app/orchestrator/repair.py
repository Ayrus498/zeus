"""Debugging generated code: what failed, which file, which part of the specification. Pure functions, no I/O except reading the project's own files."""
from __future__ import annotations

import re
from pathlib import Path

MAX_REPAIRS = 12                      # repair rounds per verification at the most: the loop goes on until the tests pass, this is only the safety stop
STALL_LIMIT = 2                       # the same tests failing the same way after this many repairs in a row: the loop is going nowhere, so it stops for a human

PYTEST = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?)(?:\s+-\s.*)?$", re.M)
PYTEST_HEAD = re.compile(r"^_{3,}\s+(\S+)\s+_{3,}$", re.M)
GO = re.compile(r"^--- FAIL:\s+(\S+)", re.M)
JEST = re.compile(r"^\s*[●✕✖]\s+(.+?)(?:\s+\(\d+\s*ms\))?$", re.M)
FILE_REF = re.compile(r"([\w./-]+\.(?:py|js|jsx|ts|tsx|go|rs|java|c|cpp|h|rb|php))(?::\d+|\", line \d+|\b)")


def failing_tests(output: str) -> list[str]:
    """Names of the tests that failed, from pytest, go test or jest output (empty when the output is in another format)."""
    names = PYTEST.findall(output) or GO.findall(output) or JEST.findall(output)
    if not names:
        names = [n for n in PYTEST_HEAD.findall(output) if not n.startswith("ERROR")]
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n.strip()[:200])
    return out[:50]


def failing_files(output: str, root: Path, limit: int = 3) -> list[str]:
    """Project files named in the failure output (tests and the code they call), most mentioned first, only those that exist under the project."""
    counts: dict[str, int] = {}
    for m in FILE_REF.finditer(output):
        rel = m.group(1).lstrip("./")
        p = root / rel
        if rel and ".." not in rel and "site-packages" not in rel and p.is_file():
            counts[rel] = counts.get(rel, 0) + 1
    return [k for k, _ in sorted(counts.items(), key=lambda kv: -kv[1])][:limit]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]{2,}", text.lower().replace("_", " ")) if w not in {"test", "tests", "the", "and", "for", "with", "assert", "error", "line", "file"}}


def relevant_section(doc: str, query: str, limit: int = 3000) -> str:
    """The section of a Markdown document (split at ## headings) that shares the most words with the failure; the start of the document when nothing matches."""
    parts = re.split(r"(?m)^(?=## )", doc)
    q = _words(query)
    best = max(parts, key=lambda p: len(q & _words(p)), default="")
    return (best if q & _words(best) else doc)[:limit]


def signature(output: str, tests: list[str]) -> tuple:
    """What a test run failed with, to tell whether a repair changed anything: the names of the failing tests, or (when the output names none) the end of the output."""
    return tuple(sorted(tests)) or (output.strip()[-300:],)


def repair_prompt(round_no: int, command: str, output: str, tests: list[str], files: dict[str, str], spec: str, history: list[dict] | None = None, stalled: int = 0) -> str:
    parts = [f"REPAIR round {round_no} (the loop repeats until the tests pass; it gives up after {MAX_REPAIRS} rounds). The project's tests failed when run with `{command}`.",
             "Fix the cause with the smallest change that makes the failing tests pass: edit the code (or the test only if the test itself contradicts the specification). "
             "Do not touch anything unrelated, and do not delete tests."]
    if tests:
        parts.append("Failing tests:\n" + "\n".join(f"- {t}" for t in tests))
    if history:
        parts.append("What was tried in the earlier rounds (do not repeat a fix that did not work):\n" + "\n".join(
            f"- round {h['round']}: {len(h['failing'])} test(s) failed" + (f" ({', '.join(h['failing'][:3])})" if h["failing"] else "") + (f"; you changed {', '.join(h['changed'][:6])}" if h.get("changed") else "; you changed no file") + ("; that made MORE tests fail, so it was UNDONE (the files are back as before it)" if h.get("undone") else "") for h in history[-4:]))
    if stalled:
        parts.append("The last repair did NOT change the result: the same tests fail the same way. Your next attempt must be different: read the failing test and the exact assertion or exception again, "
                     "read the code it calls and the specification, find the real cause (it may be in another file, in the test, or in how the project is started or configured), then fix that.")
    parts.append("Test output (end):\n" + output[-5000:])
    for rel, text in files.items():
        parts.append(f"=== {rel} (as it is now) ===\n{text[:6000]}")
    if spec:
        parts.append("Relevant part of the specification:\n" + spec)
    parts.append("Edit the files with edit_file. Finish with one sentence saying what you changed.")
    return "\n\n".join(parts)
