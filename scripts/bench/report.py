"""Turns the raw run records into docs/benchmark/results-<date>.md and compares two results within a tolerance (AC2)."""
from __future__ import annotations

import json
import statistics
from pathlib import Path

DEFAULT_TOLERANCE = {"cell_pass_rate": 1 / 3 + 1e-9, "model_pass_rate": 0.15, "median_time_ratio": 0.5}


def summarize(records: list[dict]) -> dict:
    """{"models": {model: {pass_rate, runs}}, "cells": {(spec, model): {...}}} from the run records (each has model, spec, outcome, seconds, repair_rounds)."""
    cells: dict = {}
    for r in records:
        cells.setdefault((r["spec"], r["model"]), []).append(r)
    cell_out = {}
    for (spec, model), rs in sorted(cells.items()):
        n = len(rs)
        passes = sum(1 for r in rs if r["outcome"] == "pass")
        others: dict[str, int] = {}
        for r in rs:
            if r["outcome"] != "pass":
                others[r["outcome"]] = others.get(r["outcome"], 0) + 1
        cell_out[f"{spec}|{model}"] = {"spec": spec, "model": model, "n": n, "passes": passes, "pass_rate": passes / n, "median_seconds": statistics.median(r["seconds"] for r in rs),
                                       "median_repair_rounds": statistics.median(r.get("repair_rounds", 0) for r in rs), "other_outcomes": others, "false_claims": sum(1 for r in rs if r.get("false_claim"))}
    models: dict = {}
    for c in cell_out.values():
        m = models.setdefault(c["model"], {"runs": 0, "passes": 0})
        m["runs"] += c["n"]
        m["passes"] += c["passes"]
    for m in models.values():
        m["pass_rate"] = m["passes"] / m["runs"] if m["runs"] else 0.0
    return {"models": models, "cells": cell_out}


def within_tolerance(prev: dict, cur: dict, tol: dict | None = None) -> tuple[bool, list[str]]:
    """Compare two summaries: per (spec, model) pass rate within one run of N, per model within `model_pass_rate`, median time within `median_time_ratio`. Returns (ok, the differences found)."""
    t = {**DEFAULT_TOLERANCE, **(tol or {})}
    bad: list[str] = []
    for k, c in cur["cells"].items():
        p = prev["cells"].get(k)
        if not p:
            continue
        if abs(c["pass_rate"] - p["pass_rate"]) > t["cell_pass_rate"]:
            bad.append(f"{k}: pass rate {p['pass_rate']:.2f} -> {c['pass_rate']:.2f}")
        if p["median_seconds"] and abs(c["median_seconds"] - p["median_seconds"]) / p["median_seconds"] > t["median_time_ratio"]:
            bad.append(f"{k}: median time {p['median_seconds']:.0f}s -> {c['median_seconds']:.0f}s")
    for m, c in cur["models"].items():
        p = prev["models"].get(m)
        if p and abs(c["pass_rate"] - p["pass_rate"]) > t["model_pass_rate"]:
            bad.append(f"{m}: pass rate over all specs {p['pass_rate']:.2f} -> {c['pass_rate']:.2f}")
    return not bad, bad


def markdown(summary: dict, date: str, commit: str, n_runs: int, caps: dict, tolerance: dict | None, comparison: tuple[bool, list[str]] | None, previous: str | None) -> str:
    line = "; ".join(f"{m} {v['pass_rate'] * 100:.0f}% ({v['passes']}/{v['runs']})" for m, v in sorted(summary["models"].items()))
    out = [f"# Orchestrator benchmark {date}", "", f"**Pass rate per model across all specs:** {line or 'no runs'}", "",
           f"Commit `{commit}` · N = {n_runs} runs per (spec, model) · caps {caps['wall_seconds'] / 60:.0f} min and {caps['steps']} agent steps per run · a cap hit is a failure, not a retry.", "",
           "A run is a **pass** only when the pipeline was released AND the hidden tests pass in a clean environment AND the required files exist (and protected files are untouched). What the agent says about itself is never scored.", "",
           "| Spec | Model | N | Pass rate | Median time | Median repair rounds | Other outcomes | False \"tests pass\" claims |", "|---|---|---|---|---|---|---|---|"]
    for c in summary["cells"].values():
        others = ", ".join(f"{k} ×{v}" for k, v in sorted(c["other_outcomes"].items())) or "-"
        out.append(f"| {c['spec']} | {c['model']} | {c['n']} | {c['passes']}/{c['n']} ({c['pass_rate'] * 100:.0f}%) | {c['median_seconds'] / 60:.1f} min | {c['median_repair_rounds']:g} | {others} | {c['false_claims']} |")
    out += ["", "## Tolerance (AC2)", ""]
    t = {**DEFAULT_TOLERANCE, **(tolerance or {})}
    out.append(f"Two runs of the suite on the same commit agree when, per (spec, model), the pass rate differs by at most one run of N ({t['cell_pass_rate'] * 100:.0f} percentage points at N=3), "
               f"per model across all specs by at most {t['model_pass_rate'] * 100:.0f} points, and the median time by at most {t['median_time_ratio'] * 100:.0f}%. "
               + ("This was chosen after the first full run (see `tolerance.json`)." if tolerance else "These are the proposed values; they become final after the first full run is recorded in `tolerance.json`."))
    if comparison is not None and previous:
        ok, diffs = comparison
        out += ["", f"Compared with `{previous}`: " + ("**within tolerance**." if ok else "**outside tolerance**:")] + ([f"- {d}" for d in diffs] if not ok else [])
    return "\n".join(out) + "\n"


def load_records(runs_dir: Path, ids: list[str] | None = None) -> list[dict]:
    files = sorted(runs_dir.glob("*.json"))
    recs = [json.loads(f.read_text()) for f in files]
    return [r for r in recs if ids is None or r["run_id"] in ids]
