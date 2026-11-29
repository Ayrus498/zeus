"""Debugging generated code: what failed, which file, which part of the specification. Pure functions, no I/O except reading the project's own files."""
from __future__ import annotations

import re
from pathlib import Path

MAX_REPAIRS = 2                       # repair rounds per verification; then it stops for a human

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


def repair_prompt(round_no: int, command: str, output: str, tests: list[str], files: dict[str, str], spec: str) -> str:
    parts = [f"REPAIR round {round_no} of {MAX_REPAIRS}. The project's tests failed when run with `{command}`.",
             "Fix the cause with the smallest change that makes the failing tests pass: edit the code (or the test only if the test itself contradicts the specification). "
             "Do not touch anything unrelated, and do not delete tests."]
    if tests:
        parts.append("Failing tests:\n" + "\n".join(f"- {t}" for t in tests))
    parts.append("Test output (end):\n" + output[-5000:])
    for rel, text in files.items():
        parts.append(f"=== {rel} (as it is now) ===\n{text[:6000]}")
    if spec:
        parts.append("Relevant part of the specification:\n" + spec)
    parts.append("Edit the files with edit_file. Finish with one sentence saying what you changed.")
    return "\n\n".join(parts)
