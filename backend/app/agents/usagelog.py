"""What each model call of a conversation cost: tokens in and out, how long the first token took, how long the whole answer took and how it split into loading,
reading the prompt and writing. One row per call in `turns`; the Token usage window reads them (api/routes/usage.py). Counts come from the engine's own metadata."""
from __future__ import annotations

import logging
from statistics import median

from ..core import config
from ..core.database import Database, now
from ..workspace import usagefiles

log = logging.getLogger("zeus.usage")
EXPORT_FORMAT, EXPORT_VERSION = "zeus-usage", 1
EXPORT_TURNS = 20000                                 # model calls kept per conversation in an export (the newest)
KEEP = 500                                           # turns sent to the window for one conversation (the summary covers all of them)


def _ms(ns) -> int | None:
    """Ollama reports durations in nanoseconds."""
    return round(ns / 1e6) if isinstance(ns, (int, float)) and ns > 0 else None


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


class UsageLog:
    def __init__(self, db: Database):
        self.db = db

    def record(self, session_id: int, *, model: str | None, usage: dict, started: float, first: float | None, ended: float,
               ctx: int | None = None, tool_calls: int = 0) -> None:
        """Store one model call. `started`/`first`/`ended` are time.monotonic() readings: before the request, at the first chunk, after the last.
        Never raises: a problem here must not stop the conversation."""
        try:
            prompt, comp = int(usage.get("prompt_eval_count") or 0), int(usage.get("eval_count") or 0)
            total_ms = max(0, round((ended - started) * 1000))
            first_ms = max(0, round((first - started) * 1000)) if first is not None else None
            load_ms, pe_ms, ev_ms = _ms(usage.get("load_duration")), _ms(usage.get("prompt_eval_duration")), _ms(usage.get("eval_duration"))
            if comp and ev_ms:
                tps = comp / (ev_ms / 1000)
            elif comp and first_ms is not None and total_ms - first_ms > 50:
                tps = comp / ((total_ms - first_ms) / 1000)               # the engine gave no generation time: measured from the first chunk
            else:
                tps = None
            row = (now(), model, ctx, prompt, comp, first_ms, total_ms, load_ms, pe_ms, ev_ms, round(tps, 2) if tps else None, tool_calls)
            self.db.x("INSERT INTO turns(session_id,created,model,ctx,prompt_tokens,completion_tokens,first_token_ms,total_ms,load_ms,prompt_eval_ms,eval_ms,tokens_per_sec,tool_calls)"
                      " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (session_id, *row))
            loc = usagefiles.where(self.db, session_id)
            if loc:                                                              # and into the conversation's own folder (.zeus), so a lost database does not lose it
                usagefiles.append(loc, dict(zip(usagefiles.COLUMNS, row)))
        except Exception:                                                  # noqa: BLE001
            log.exception("could not record the usage of a model call")

    # ------------------------------------------------------------------ export
    def export(self, sid: int | None = None) -> dict | None:
        """Everything the Token usage window shows, as one document that `Import` in the window can load again: one conversation (`sid`) or all of them.
        Plain JSON with every model call (no ids, no folder paths: the folder's name only). None when `sid` is unknown."""
        if sid is not None:
            rows = self.db.q("SELECT s.id, s.title, s.model, s.num_ctx, s.created, s.updated, s.input_tokens, s.output_tokens, p.name AS project, p.path AS project_path FROM sessions s"
                             " JOIN projects p ON p.id=s.project_id WHERE s.id=?", (sid,))
            if not rows:
                return None
        else:
            rows = self.db.q("SELECT s.id, s.title, s.model, s.num_ctx, s.created, s.updated, s.input_tokens, s.output_tokens, p.name AS project, p.path AS project_path FROM sessions s"
                             " JOIN projects p ON p.id=s.project_id ORDER BY s.updated DESC LIMIT 1000")
        scratch = str(config.SCRATCH_DIR.resolve())
        out = []
        for r in rows:
            has_folder = r.pop("project_path") != scratch
            turns = self.db.q("SELECT * FROM (SELECT created, model, ctx, prompt_tokens, completion_tokens, first_token_ms, total_ms, load_ms, prompt_eval_ms, eval_ms, tokens_per_sec,"
                              " tool_calls, id FROM turns WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id", (r["id"], EXPORT_TURNS))
            for t in turns:
                t.pop("id")
            out.append({**r, "project": r["project"] if has_folder else None, "has_folder": has_folder, "turns": turns})
        return {"format": EXPORT_FORMAT, "version": EXPORT_VERSION, "exported": now(), "app_version": config.VERSION, "scope": "session" if sid is not None else "all", "sessions": out}

    # ------------------------------------------------------------------ reading
    def sessions(self, limit: int = 200) -> dict:
        """Every conversation with its totals, newest first, for the window's picker; plus the totals of all of them."""
        scratch = str(config.SCRATCH_DIR.resolve())
        rows = self.db.q(
            "SELECT s.id, s.title, s.model, s.created, s.updated, s.input_tokens, s.output_tokens, p.name AS project, p.path AS project_path,"
            " (SELECT COUNT(*) FROM turns t WHERE t.session_id=s.id) AS turns FROM sessions s JOIN projects p ON p.id=s.project_id ORDER BY s.updated DESC LIMIT ?", (limit,))
        by = {}
        for m in self.db.q("SELECT session_id, model, COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS input, COALESCE(SUM(completion_tokens),0) AS output FROM turns GROUP BY session_id, model"):
            by.setdefault(m["session_id"], []).append({"model": m["model"], "calls": m["calls"], "input": m["input"], "output": m["output"]})
        for r in rows:
            r["has_folder"] = r.pop("project_path") != scratch
            if not r["has_folder"]:
                r["project"] = None
            r["models"] = sorted(by.get(r["id"], []), key=lambda m: -m["calls"])                  # the models that really generated this conversation (it may have changed models)
        tot = self.db.one("SELECT COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o, COUNT(*) n FROM sessions")
        return {"sessions": rows, "totals": {"input_tokens": tot["i"], "output_tokens": tot["o"], "sessions": tot["n"]},
                "version": f"{tot['n']}:{tot['i']}:{tot['o']}:{rows[0]['updated'] if rows else 0}"}

    def session(self, sid: int) -> dict | None:
        """One conversation: its totals, a summary of its model calls, and the calls themselves (the last KEEP, oldest first). `version` changes when anything does."""
        s = self.db.one("SELECT id, title, model, num_ctx, created, updated, input_tokens, output_tokens FROM sessions WHERE id=?", (sid,))
        if not s:
            return None
        rows = self.db.q("SELECT * FROM (SELECT id, created, model, ctx, prompt_tokens, completion_tokens, first_token_ms, total_ms, load_ms, prompt_eval_ms, eval_ms,"
                         " tokens_per_sec, tool_calls FROM turns WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id", (sid, KEEP))
        agg = self.db.one("SELECT COUNT(*) n, COALESCE(SUM(prompt_tokens),0) i, COALESCE(SUM(completion_tokens),0) o, COALESCE(SUM(total_ms),0) busy, MAX(id) last FROM turns WHERE session_id=?", (sid,))
        firsts = [r["first_token_ms"] for r in self.db.q("SELECT first_token_ms FROM turns WHERE session_id=? AND first_token_ms IS NOT NULL ORDER BY id DESC LIMIT 5000", (sid,))]
        totals = [r["total_ms"] for r in self.db.q("SELECT total_ms FROM turns WHERE session_id=? ORDER BY id DESC LIMIT 5000", (sid,))]
        speeds = [r["tokens_per_sec"] for r in self.db.q("SELECT tokens_per_sec FROM turns WHERE session_id=? AND tokens_per_sec IS NOT NULL ORDER BY id DESC LIMIT 5000", (sid,))]
        avg = lambda v: round(sum(v) / len(v), 1) if v else None          # noqa: E731
        summary = {"turns": agg["n"], "recorded_input": agg["i"], "recorded_output": agg["o"], "busy_ms": agg["busy"],
                   "first_token_ms": {"avg": avg(firsts), "median": median(firsts) if firsts else None, "p95": _pct(firsts, 0.95), "max": max(firsts) if firsts else None},
                   "total_ms": {"avg": avg(totals), "median": median(totals) if totals else None, "p95": _pct(totals, 0.95), "max": max(totals) if totals else None},
                   "tokens_per_sec": {"avg": avg(speeds), "max": max(speeds) if speeds else None},
                   "partial": (s["input_tokens"] + s["output_tokens"]) > (agg["i"] + agg["o"])}              # tokens counted before per-call details were kept
        models = sorted(({"model": m["model"], "calls": m["calls"], "input": m["input"], "output": m["output"]} for m in self.db.q(
            "SELECT model, COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS input, COALESCE(SUM(completion_tokens),0) AS output FROM turns WHERE session_id=? GROUP BY model", (sid,))), key=lambda m: -m["calls"])
        return {"session": s, "summary": summary, "models": models, "turns": rows, "truncated": agg["n"] > len(rows),
                "version": f"{agg['n']}:{agg['last'] or 0}:{s['updated']}:{s['input_tokens']}:{s['output_tokens']}"}
