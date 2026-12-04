"""The process of the latest attempt of each phase as the event log recorded it: per phase, which models answered, how large the prompts got against the model's window, what the trimmer cut, and when a stronger model took over.
Read-only and derived: the log is the record, this is only a summary for the window."""
from __future__ import annotations


def summarize(events: list[dict]) -> dict:
    """{stages: [{n, models, requests, peak_tokens, window, trims, tokens_cut, escalations, fix_rounds, fix_max, fix_reason, review}]} from the log's events in order. A phase that started again (a change request, a retry) is counted from its
    latest start: `run` in the log is one agent run, and every phase is its own, so it cannot say which phase belongs to the pipeline's latest run."""
    stages: dict[int, dict] = {}
    cur: int | None = None
    for e in events:
        name, d = e.get("name", ""), e.get("data") or {}
        if name == "stage.start" and e.get("stage") is not None:
            cur = int(e["stage"])
            stages.pop(cur, None)
        n = e.get("stage") if e.get("stage") is not None else cur
        if n is None or not name.startswith(("model.request", "context.trimmed", "model.escalated", "fix.round", "review.verdict")):
            continue
        st = stages.setdefault(int(n), {"n": int(n), "models": [], "requests": 0, "peak_tokens": 0, "window": 0, "trims": 0, "tokens_cut": 0, "escalations": [], "fix_rounds": 0, "fix_max": 0, "fix_reason": "", "review": None})
        if name == "model.request":
            st["requests"] += 1
            if d.get("model") and d["model"] not in st["models"]:
                st["models"].append(d["model"])
            st["peak_tokens"] = max(st["peak_tokens"], int(d.get("tokens_estimate") or 0))
            st["window"] = max(st["window"], int(d.get("num_ctx") or 0))
        elif name == "context.trimmed":
            st["trims"] += 1
            st["tokens_cut"] += max(0, int(d.get("before") or 0) - int(d.get("after") or 0))
            st["window"] = max(st["window"], int(d.get("window") or 0))
        elif name == "fix.round":
            st["fix_rounds"] = max(st["fix_rounds"], int(d.get("round") or 0))
            st["fix_max"] = int(d.get("max") or st["fix_max"])
            st["fix_reason"] = str(d.get("reason", ""))[:200]
        elif name == "review.verdict":
            st["review"] = {"applied": d.get("applied"), "reason": str(d.get("reason", ""))[:300], "model": d.get("model", "")}
        else:
            st["escalations"].append({"from": d.get("from", ""), "to": d.get("to", ""), "reason": str(d.get("reason", ""))[:200]})
    return {"stages": [stages[k] for k in sorted(stages)]}
