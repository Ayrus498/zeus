"""Which files are the project's SOURCE (what a change request must change): not its documents, environment, caches or databases."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..toolchain.codecheck import CODE_SUFFIXES, syntax_error

SKIP_DIRS = {".git", ".zeus", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "instance", "dist", "build", ".mypy_cache"}


def source_files(root: Path, docs_rel: str = "docs") -> list[str]:
    """Relative paths of the source files (by suffix), sorted."""
    out: list[str] = []
    docs = (root / docs_rel).resolve()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and (Path(dirpath) / d).resolve() != docs)
        out += [str((Path(dirpath) / f).relative_to(root)) for f in sorted(files) if Path(f).suffix in CODE_SUFFIXES and not f.startswith(".")]
    return sorted(out)


def code_fingerprint(root: Path, docs_rel: str = "docs") -> str:
    """A fingerprint of the project's files other than the documents, the environment, caches and databases: it changes when the code does."""
    h = hashlib.sha256()
    docs = (root / docs_rel).resolve()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and (Path(dirpath) / d).resolve() != docs)
        for f in sorted(files):
            if f.startswith(".") or f.endswith((".pyc", ".db", ".sqlite", ".sqlite3", ".log")):
                continue
            p = Path(dirpath) / f
            try:
                h.update(f"{p.relative_to(root)}:{p.stat().st_size}:{p.stat().st_mtime_ns}\n".encode())
            except OSError:
                continue
    return h.hexdigest()


def broken_files(root: Path, docs_rel: str = "docs") -> list[str]:
    """["src/app.py: invalid syntax (line 1): graph TD", ...] for every Python or JSON source file that is not valid."""
    out = []
    for rel in source_files(root, docs_rel):
        if rel.endswith((".py", ".json")):
            try:
                why = syntax_error(rel, (root / rel).read_text())
            except (OSError, UnicodeDecodeError):
                continue
            if why:
                out.append(f"{rel}: {why}")
    return out


# What a design names and how the code or the build shows it is used: (label, the design's word, what the project's files contain when it is really used). A design that plans a toolkit and an
# implementation that quietly does without it (a text menu instead of the planned window) is the commonest silent deviation, so it is checked by code.
TOOLKITS: tuple[tuple[str, str, str], ...] = (
    ("GTK", r"\bgtk[+\- ]?[234]?\b", r"(?i)gtk"),
    ("Qt", r"\b(?:qt[56]?|pyqt[56]?|pyside[26]?)\b", r"(?i)\bq(?:application|widget|mainwindow)\b|pyqt|pyside|qt[56]?(?:core|widgets)|<q\w+>"),
    ("Tkinter", r"\b(?:tkinter|tk\b)", r"(?i)\btkinter\b|\bfrom tkinter\b|import tkinter|\btk\.tk\("),
    ("wxWidgets", r"\bwx(?:widgets|python)\b", r"(?i)\bwx\b|wxwidgets|wx/"),
    ("SDL", r"\bsdl2?\b", r"(?i)sdl2?"),
    ("ncurses", r"\bn?curses\b", r"(?i)curses"),
    ("Electron", r"\belectron\b", r"(?i)electron"),
    ("a web front end", r"\b(?:react|vue|angular|svelte)\b", r"(?i)\b(?:react|vue|angular|svelte)\b"),
)
NOT_PLANNED = r"(?i)\b(?:instead of|rather than|not use|not using|without|avoid|no need for|alternative|rejected|rather)\b"
BUILD_FILES = ("Makefile", "makefile", "CMakeLists.txt", "meson.build", "configure.ac", "requirements.txt", "pyproject.toml", "package.json", "setup.py", "Cargo.toml", "go.mod")


def unmet_toolkits(lld: str, root: Path, docs_rel: str = "docs") -> list[str]:
    """The toolkits the detailed design plans (a line that names one without saying it is rejected) that no source file or build file of the project mentions."""
    import re
    planned = [(label, code) for label, plan, code in TOOLKITS if any(re.search(plan, ln, re.I) and not re.search(NOT_PLANNED, ln) for ln in lld.splitlines())]
    if not planned:
        return []
    files = source_files(root, docs_rel) + [f for f in BUILD_FILES if (root / f).is_file()]
    text = ""
    for rel in files[:400]:
        try:
            text += (root / rel).read_text(errors="replace")[:200_000] + "\n"
        except OSError:
            continue
    return [label for label, code in planned if not re.search(code, text)]
