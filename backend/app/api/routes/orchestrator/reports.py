"""The run log and the analyzer: runs, one run's events, its report and the report's export."""
from __future__ import annotations


from fastapi import HTTPException

from ....orchestrator import obsidian
from ....orchestrator.runlog import RUN_ID, RunLog, build_report, report_markdown, stage_timeline
from ....orchestrator.state import Store


def mount(r, o) -> None:
    store_of = o.store_of

    def proj_name(store: Store) -> str:
        return store.home.name

    # ------------------------------------------------------------------ the run log and the analyzer
    def run_or_404(store: Store, rid: str) -> list[dict]:
        events = RunLog(store.dir).read(rid) if RUN_ID.match(rid) else []
        if not events:
            raise HTTPException(404, "unknown run")
        return events

    @r.get("/api/orchestrator/{pid}/runs")
    async def runs(pid: int, pipeline: str = "main"):
        _, store = store_of(pid, pipeline)
        return {"current": store.load().get("current_run"), "runs": RunLog(store.dir).list_runs()}

    @r.get("/api/orchestrator/{pid}/runs/{rid}")
    async def run_detail(pid: int, rid: str, pipeline: str = "main"):
        """The log of one run (every step) and the stage timeline drawn from it."""
        _, store = store_of(pid, pipeline)
        events = run_or_404(store, rid)
        return {"run": rid, "label": events[0].get("label", ""), "events": events[-500:], "timeline": stage_timeline(events), "report": build_report(rid, events)}

    @r.get("/api/orchestrator/{pid}/runs/{rid}/report")
    async def run_report(pid: int, rid: str, pipeline: str = "main"):
        """The analyzer: outcomes, time, tool calls, repair rounds and failing tests per stage, read from the run's log."""
        _, store = store_of(pid, pipeline)
        rep = build_report(rid, run_or_404(store, rid))
        return {**rep, "markdown": report_markdown(rep)}

    @r.post("/api/orchestrator/{pid}/runs/{rid}/report/export")
    async def export_report(pid: int, rid: str, pipeline: str = "main"):
        """Write docs/08-run-report.md."""
        _, store = store_of(pid, pipeline)
        rep = build_report(rid, run_or_404(store, rid))
        store.write_doc("08-run-report.md", obsidian.frontmatter_for(store, 0, proj_name(store), f"Run report - {proj_name(store)}", ["zeus/report"]) + report_markdown(rep))
        store.log(f"run report written for {rid}")
        return {"ok": True, "path": "docs/08-run-report.md"}
