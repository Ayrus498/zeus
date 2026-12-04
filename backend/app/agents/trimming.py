"""Keeping a long agent run inside the model's context window. Compaction (agents/summary.py) folds old conversation TURNS into a summary, but a single long run is one turn with
dozens of tool steps, and a small model's window (often 32K) fills inside it. When the prompt still does not fit, this trims it by a token budget, keeping what the model needs:
the instructions and the task, the latest steps whole, and a one-line digest of every step it drops, so the model still knows what it already did."""
from __future__ import annotations

import json

from .modelprefs import est_tokens

KEEP_RECENT = 6                       # the newest messages are never touched (the model's current thread of work)
TARGET = 0.75                         # once over budget, trim down to this share of it: the next steps then fit without trimming again, so the start of the prompt stays the same and Ollama can reuse its cache
BIG_TAIL = 2000                       # last resort: a huge result among the newest messages is cut to this
OLD_TOOL_CHARS = 300                  # an older tool result keeps its start (and its last lines: that is where errors are)
OLD_TEXT_CHARS = 500                  # an older assistant remark too


def _units(msgs: list[dict]) -> list[list[dict]]:
    """Messages grouped so an assistant's tool calls and their results stay together (a result without its call confuses the model)."""
    units: list[list[dict]] = []
    for m in msgs:
        if m["role"] == "tool" and units and (units[-1][0]["role"] == "assistant" and units[-1][0].get("tool_calls")):
            units[-1].append(m)
        else:
            units.append([m])
    return units


def _digest(unit: list[dict]) -> str:
    """One line for a dropped step: what was called, with which main argument, and whether it worked."""
    first = unit[0]
    if first["role"] == "assistant" and first.get("tool_calls"):
        out = []
        for i, c in enumerate(first["tool_calls"]):
            fn = c.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            main = next((str(args[k]) for k in ("path", "command", "pattern", "query", "url") if isinstance(args, dict) and args.get(k)), "")
            res = unit[1 + i]["content"] if 1 + i < len(unit) else ""
            bad = res.lower().startswith(("error", "blocked", "permission denied", "failed")) or "exit code: 1" in res[:80]
            out.append(f"{fn.get('name', '?')} {main[:80]}".strip() + (" (failed)" if bad else ""))
        return "; ".join(out)
    text = (first.get("content") or "").strip().replace("\n", " ")
    return f"{first['role']}: {text[:100]}"


def _cut(text: str, limit: int, mark: str) -> str:
    """The start and the end of a text (an error is usually at the end), the middle replaced by a mark."""
    if len(text) <= limit:
        return text
    tail = max(80, limit // 3)
    return text[:limit - tail] + f"\n...[{mark}]...\n" + text[-tail:]


def trim_to_budget(msgs: list[dict], budget: int) -> tuple[list[dict], dict]:
    """(messages that fit in `budget` tokens when possible, what was done). The system message(s), the first user message (the task) and the last KEEP_RECENT messages are kept whole.
    Steps in between are shortened first (old tool output, old remarks), then dropped oldest-first and replaced by one digest message."""
    info = {"before": est_tokens(msgs), "shortened": 0, "dropped": 0}
    if info["before"] <= budget or len(msgs) <= KEEP_RECENT + 2:
        return msgs, {**info, "after": info["before"]}
    budget = int(budget * TARGET)                                    # (trigger at the budget, trim to a little under it)
    out = [dict(m) for m in msgs]
    n_sys = 0
    while n_sys < len(out) and out[n_sys]["role"] == "system":
        n_sys += 1
    first_user = next((i for i in range(n_sys, len(out)) if out[i]["role"] == "user"), n_sys)
    head = first_user + 1                                           # [system..., the task]
    tail_from = max(head, len(out) - KEEP_RECENT)
    while tail_from > head and out[tail_from]["role"] == "tool":    # never start the kept tail in the middle of a call/result pair
        tail_from -= 1
    middle = out[head:tail_from]
    for m in middle:                                                # 1) shorten what is old
        if m["role"] == "tool" and len(m.get("content") or "") > OLD_TOOL_CHARS:
            m["content"] = _cut(m["content"], OLD_TOOL_CHARS, "older output shortened")
            info["shortened"] += 1
        elif m["role"] == "assistant" and len(m.get("content") or "") > OLD_TEXT_CHARS:
            m["content"] = m["content"][:OLD_TEXT_CHARS] + "..."
            info["shortened"] += 1
    kept = out[:head] + middle + out[tail_from:]
    if est_tokens(kept) <= budget:
        return kept, {**info, "after": est_tokens(kept)}
    units = _units(middle)                                          # 2) drop the oldest steps, keep a digest of them
    dropped: list[str] = []
    while units and est_tokens(out[:head] + [{"role": "user", "content": "x" * (60 * (len(dropped) + 1))}] + [m for u in units for m in u] + out[tail_from:]) > budget:
        dropped.append(_digest(units.pop(0)))
    info["dropped"] = len(dropped)
    note = []
    if dropped:
        shown = dropped[-25:]
        note = [{"role": "user", "content": "[Zeus-Agent removed the oldest %d step(s) of this run to fit the context window. What they were, oldest first%s:\n- %s\nFiles you wrote are on disk: read them again when you need their content.]" % (
            len(dropped), "" if len(shown) == len(dropped) else f" (the last {len(shown)})", "\n- ".join(shown))}]
    res = out[:head] + note + [m for u in units for m in u] + out[tail_from:]
    if est_tokens(res) > budget:                                    # the newest messages alone are too big: cut huge results among them (never the last one)
        for i in range(len(res) - 1):
            m = res[i]
            if i >= head and m["role"] == "tool" and len(m.get("content") or "") > BIG_TAIL:
                res[i] = {**m, "content": _cut(m["content"], BIG_TAIL, "output shortened")}
                info["shortened"] += 1
    if est_tokens(res) > budget and head > 0 and len(out[head - 1].get("content") or "") > 6000:     # 3) the task itself is huge: keep its start and its end
        t = out[head - 1]
        keep = max(2000, int(budget * 3.3 * 0.3))
        res[head - 1] = {**t, "content": t["content"][:keep // 2] + "\n...[middle of the instructions shortened]...\n" + t["content"][-keep // 2:]}
    return res, {**info, "after": est_tokens(res)}
