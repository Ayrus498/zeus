"""AC3: a run must not write to the owner's real ~/.zeus, data folder or any project outside its temporary folder. Take a listing of those places before and after and compare them."""
from __future__ import annotations

import os
from pathlib import Path


def snapshot(paths: list[Path]) -> dict[str, tuple[int, int]]:
    """{file: (size, mtime_ns)} for every file under the given places (a missing place is an empty listing)."""
    out: dict[str, tuple[int, int]] = {}
    for base in paths:
        if not base.exists():
            continue
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in ("node_modules", ".venv", "__pycache__", ".git")]
            for f in files:
                p = Path(dirpath) / f
                try:
                    st = p.stat()
                except OSError:
                    continue
                out[str(p)] = (st.st_size, st.st_mtime_ns)
    return out


def changes(before: dict, after: dict) -> list[str]:
    """What differs: files added, removed or modified."""
    return sorted([f"added {p}" for p in after.keys() - before.keys()] + [f"removed {p}" for p in before.keys() - after.keys()]
                  + [f"changed {p}" for p in before.keys() & after.keys() if before[p] != after[p]])


def owner_places() -> list[Path]:
    """The places a benchmark must never touch: the owner's ~/.zeus and Zeus-Agent's data folder (database, workspace)."""
    home = Path(os.environ.get("ZEUS_BENCH_REAL_HOME", Path.home()))
    return [home / ".zeus", home / ".local" / "share" / "zeus"]
