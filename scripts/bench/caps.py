"""The hard caps of one benchmark run and how a run ends. Pure: no I/O, so the scorer's and the runner's decisions can be tested without a model."""
from __future__ import annotations

from dataclasses import dataclass

STAGE_COUNT = 7


@dataclass(frozen=True)
class Caps:
    wall_seconds: float = 45 * 60
    steps: int = 150
    idle_seconds: float = 10 * 60                                                      # nothing running and nothing moving for this long = stalled


def cap_hit(caps: Caps, elapsed: float, steps: int) -> str | None:
    """"time_cap" or "step_cap" when a hard cap is reached (a cap hit is a failure, never a retry), else None. Time is checked first."""
    if elapsed >= caps.wall_seconds:
        return "time_cap"
    if steps >= caps.steps:
        return "step_cap"
    return None


def terminal_state(view: dict, idle: float, caps: Caps) -> str | None:
    """Where the pipeline stands, from the orchestrator's view (GET /api/orchestrator/{id}): "released" (every stage approved), "failed" (a stage failed and nothing runs),
    "stalled" (nothing runs, nothing failed, yet it is not moving: a document waits for approval that auto-proceed did not give, or nothing happened for `idle` seconds), or None while it works."""
    stages = view.get("stages") or []
    status = [s.get("status") for s in stages]
    if len(status) >= STAGE_COUNT and all(s == "approved" for s in status):
        return "released"
    if view.get("running") or "running" in status:
        return None
    if "failed" in status:
        return "failed"
    if idle >= caps.idle_seconds or ("review" in status and idle >= 60):
        return "stalled"
    return None


def final_outcome(terminal: str, scored_pass: bool) -> str:
    """The outcome that goes in the table. "pass" needs BOTH the pipeline to have been released AND the independent scoring to pass: what the agent says about itself never counts.
    A released pipeline whose hidden tests fail is "hidden_tests_failed"."""
    if terminal == "released":
        return "pass" if scored_pass else "hidden_tests_failed"
    return terminal
