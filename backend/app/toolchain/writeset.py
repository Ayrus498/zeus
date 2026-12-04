"""Write sets: lists of paths or globs relative to a project, with the checks the permission engine and the lock manager share. Pure code. A write set is what a child pipeline may change; a lock on one
conflicts with another by directory prefix: `src/api/` conflicts with `src/api/routes.py`, `src/api` with both, but not with `src/api2.py`. A glob counts as its literal prefix up to the first segment with a wildcard
(`src/**/*.py` locks `src/`)."""
from __future__ import annotations

from pathlib import PurePosixPath

MAX_PATHS = 50
WILDCARDS = set("*?[")


def normalize(entry: str) -> str:
    """One write-set entry as a clean relative POSIX path ('' = the whole project). Raises ValueError for an absolute path, `..`, or a path with a NUL."""
    if not isinstance(entry, str) or "\x00" in entry:
        raise ValueError("a write-set entry must be a path")
    e = entry.strip().replace("\\", "/")
    if e.startswith("/") or e.startswith("~"):
        raise ValueError(f"{entry!r} is not relative to the project")
    parts = []
    for seg in PurePosixPath(e).parts:
        if seg in ("", "."):
            continue
        if seg == "..":
            raise ValueError(f"{entry!r} leaves the project")
        parts.append(seg)
    return "/".join(parts)


def normalize_set(entries) -> list[str]:
    if not isinstance(entries, (list, tuple)) or not entries:
        raise ValueError("a write set is a list of paths or globs (for example [\"src/api/\", \"tests/test_api.py\"])")
    if len(entries) > MAX_PATHS:
        raise ValueError(f"a write set has at most {MAX_PATHS} entries")
    out = []
    for e in entries:
        n = normalize(e)
        if n not in out:
            out.append(n)
    return out


def prefix(entry: str) -> tuple[str, ...]:
    """The literal directory prefix of an entry, as segments: what the entry can touch for sure, up to its first wildcard segment."""
    segs: list[str] = []
    for seg in entry.split("/") if entry else []:
        if WILDCARDS & set(seg):
            break
        segs.append(seg)
    return tuple(segs)


def overlaps(a: str, b: str) -> bool:
    """Do two normalised entries conflict? One prefix contains the other (an empty prefix, the whole project, conflicts with everything)."""
    pa, pb = prefix(a), prefix(b)
    n = min(len(pa), len(pb))
    return pa[:n] == pb[:n]


def conflicts(a: list[str], b: list[str]) -> tuple[str, str] | None:
    """The first pair of entries of two write sets that overlap, or None."""
    for x in a:
        for y in b:
            if overlaps(x, y):
                return x, y
    return None


def allowed(path: str, write_set: list[str]) -> bool:
    """May a file at `path` (relative to the project) be written under this write set? An entry without a wildcard covers itself and everything below it; a glob matches the whole path."""
    import fnmatch
    try:
        p = normalize(path)
    except ValueError:
        return False
    for e in write_set:
        e = e.strip("/")
        if not e:
            return True
        if WILDCARDS & set(e):
            if fnmatch.fnmatchcase(p, e) or fnmatch.fnmatchcase(p, e.rstrip("/") + "/*"):
                return True
        elif p == e or p.startswith(e + "/"):
            return True
    return False
