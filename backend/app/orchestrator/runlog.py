"""One JSON Lines log per run: `<project>/.zeus/orchestrator/runs/<run-id>.jsonl`. A run starts with the first stage of a pass through the pipeline (or a change request) and
records what happened step by step, so the page can draw a timeline and the analyzer can summarise it without asking anyone. Written by this code only."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from .stages import BY_N, STAGES

RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")


def summarize_args(args) -> str:
    """A short, safe description of a tool's arguments (a path or a command, never file contents)."""
    if not isinstance(args, dict):
        return str(args)[:120]
    for k in ("path", "command", "pattern", "name"):
        if args.get(k):
            return str(args[k])[:120]
    return ",".join(sorted(args))[:120]


class RunLog:
    def __init__(self, orch_dir: Path):
        self.dir = orch_dir / "runs"

    def new_run(self, label: str = "") -> str:
        rid = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
        self.append(rid, "run_start", label=label[:200])
        return rid

    def append(self, run_id: str, kind: str, **fields) -> None:
        if not RUN_ID.match(run_id):
            raise ValueError("bad run id")
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / f"{run_id}.jsonl", "a") as f:
            f.write(json.dumps({"t": round(time.time(), 3), "run": run_id, "kind": kind, **fields}, default=str) + "\n")

    def read(self, run_id: str) -> list[dict]:
        if not RUN_ID.match(run_id):
            return []
        out = []
        try:
            for line in (self.dir / f"{run_id}.jsonl").read_text().splitlines():
                try:
                    ev = json.loads(line)
                    if isinstance(ev, dict):
                        out.append(ev)
                except ValueError:
                    pass
        except OSError:
            pass
        return out

    def list_runs(self) -> list[dict]:
        """Newest first: [{"id", "label", "started", "ended", "events"}]."""
        runs = []
        for f in sorted(self.dir.glob("*.jsonl"), reverse=True) if self.dir.is_dir() else []:
            evs = self.read(f.stem)
            if evs:
                runs.append({"id": f.stem, "label": evs[0].get("label", ""), "started": evs[0]["t"], "ended": evs[-1]["t"], "events": len(evs)})
        return runs


def stage_timeline(events: list[dict]) -> list[dict]:
    """[{"t", "stage", "status"}]: pending -> running -> review (waiting for approval) -> approved (passed) / failed / stale, in the order they happened."""
    out = []
    for e in events:
        k = e["kind"]
        if k == "stage_start":
            out.append({"t": e["t"], "stage": e["stage"], "status": "running"})
        elif k == "stage_end":
            out.append({"t": e["t"], "stage": e["stage"], "status": e["status"]})
        elif k == "approved":
            out.append({"t": e["t"], "stage": e["stage"], "status": "approved"})
        elif k == "stale":
            out.append({"t": e["t"], "stage": e["stage"], "status": "stale"})
    return out


def build_report(run_id: str, events: list[dict]) -> dict:
    """The analyzer's numbers for one run, all read from the log: outcome, time, tool calls, repair rounds and failing tests per stage."""
    stages = []
    for s in STAGES:
        mine = [e for e in events if e.get("stage") == s.n]
        if not mine:
            continue
        status = "pending"
        for e in mine:
            if e["kind"] == "stage_start":
                status = "running"
            elif e["kind"] == "stage_end":
                status = e["status"]
            elif e["kind"] == "approved":
                status = "approved"
            elif e["kind"] == "stale":
                status = "stale"
        tests = [e for e in mine if e["kind"] == "tests"]
        stages.append({"n": s.n, "name": s.name, "outcome": status,
                       "attempts": sum(1 for e in mine if e["kind"] == "stage_start"),
                       "seconds": round(sum(e.get("ms", 0) for e in mine if e["kind"] == "stage_end") / 1000, 1),
                       "tool_calls": sum(1 for e in mine if e["kind"] == "step"),
                       "tool_failures": sum(1 for e in mine if e["kind"] == "step" and not e.get("ok", True)),
                       "repair_rounds": sum(1 for e in mine if e["kind"] == "repair"),
                       "failing_tests": (tests[-1].get("failing") or []) if tests and not tests[-1].get("ok") else [],
                       "test_runs": len(tests), "models": sorted({e["model"] for e in mine if e.get("model")})})
    start, end = (events[0]["t"], events[-1]["t"]) if events else (0, 0)
    return {"run": run_id, "label": events[0].get("label", "") if events else "", "started": start, "seconds": round(end - start, 1), "stages": stages,
            "totals": {"tool_calls": sum(s["tool_calls"] for s in stages), "repair_rounds": sum(s["repair_rounds"] for s in stages),
                       "failing_tests": sum(len(s["failing_tests"]) for s in stages), "stage_seconds": round(sum(s["seconds"] for s in stages), 1)}}


def report_markdown(rep: dict) -> str:
    """docs/08-run-report.md"""
    lines = ["# Run Report", "", f"Run `{rep['run']}`" + (f": {rep['label']}" if rep["label"] else ""), f"Started {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(rep['started']))}, "
             f"{rep['seconds']} s from first to last event.", "", "## Stages", "", "| Stage | Outcome | Attempts | Time (s) | Tool calls | Repair rounds | Failing tests |", "|---|---|---|---|---|---|---|"]
    for s in rep["stages"]:
        lines.append(f"| {s['n']}. {s['name']} | {s['outcome']} | {s['attempts']} | {s['seconds']} | {s['tool_calls']} ({s['tool_failures']} failed) | {s['repair_rounds']} | {len(s['failing_tests'])} |")
    t = rep["totals"]
    lines += ["", "## Totals", "", f"- Tool calls: {t['tool_calls']}", f"- Repair rounds: {t['repair_rounds']}", f"- Failing tests at the last run: {t['failing_tests']}",
              f"- Time spent in stages: {t['stage_seconds']} s"]
    failing = [(s["n"], s["name"], s["failing_tests"]) for s in rep["stages"] if s["failing_tests"]]
    if failing:
        lines += ["", "## Failing tests", ""]
        for n, name, tests in failing:
            lines += [f"Stage {n} ({name}):"] + [f"- `{x}`" for x in tests]
    return "\n".join(lines) + "\n"
