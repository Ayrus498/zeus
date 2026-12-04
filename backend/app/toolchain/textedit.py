"""Text matching for `edit_file` and the diffs shown to the owner: exact, then ignoring indentation and line endings, then nearly; and a unified diff. No I/O."""
from __future__ import annotations

import difflib

def _loose_match(text: str, snippet: str):
    """Where `snippet` is in `text` when it differs only in indentation, trailing spaces or line endings: (start, end) of that part of the text, "many" when it fits several places, None when not at all."""
    want = [l.strip() for l in snippet.strip().splitlines()]
    if not want or not any(want):
        return None
    lines = text.splitlines(True)
    got = [l.strip() for l in lines]
    hits = [i for i in range(len(got) - len(want) + 1) if got[i:i + len(want)] == want]
    if not hits:
        return None
    if len(hits) > 1:
        return "many"
    i = hits[0]
    start = sum(len(l) for l in lines[:i])
    end = start + sum(len(l) for l in lines[i:i + len(want)])
    if lines[i + len(want) - 1].endswith("\n") and not snippet.endswith("\n"):
        end -= len(lines[i + len(want) - 1]) - len(lines[i + len(want) - 1].rstrip("\r\n"))
    return start, end


def _fuzzy_match(text: str, snippet: str):
    """Where `snippet` is in `text` when it is nearly (not exactly) there: the window of lines most like it, accepted only when it is very like it (0.88 or more) and clearly better than any other window.
    Returns (start, end), "many" when two places are about as good, None when nothing is close."""
    want = [l.strip() for l in snippet.strip().splitlines() if l.strip()]
    if not want or len(want) > 60:
        return None
    lines = text.splitlines(True)
    got = [l.strip() for l in lines]
    k = len(want)
    target = "\n".join(want)
    scored = []
    for i in range(0, max(0, len(got) - k + 1)):
        window = [g for g in got[i:i + k]]
        if sum(1 for g in window if g) < max(1, k // 2):
            continue
        scored.append((difflib.SequenceMatcher(None, "\n".join(window), target, autojunk=False).ratio(), i))
    if not scored:
        return None
    scored.sort(reverse=True)
    best, i = scored[0]
    if best < 0.88:
        return None
    if len(scored) > 1 and scored[1][0] >= best - 0.04 and abs(scored[1][1] - i) >= k:
        return "many"
    start = sum(len(l) for l in lines[:i])
    end = start + sum(len(l) for l in lines[i:i + k])
    if lines[i + k - 1].endswith("\n") and not snippet.endswith("\n"):
        end -= len(lines[i + k - 1]) - len(lines[i + k - 1].rstrip("\r\n"))
    return start, end


def unified_diff(path: str, before: str, after: str) -> str:
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"))
