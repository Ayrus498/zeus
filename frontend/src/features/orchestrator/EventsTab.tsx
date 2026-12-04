import { useEffect, useState } from "react";
import { cn } from "../../lib/utils";
import { orchApi } from "../../services/api";
import type { LogPage } from "../../services/types";
import { EVENT_FILTERS, summarize, tone } from "./eventsUi";

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** The event log of the pipeline's conversation: the newest events first, filtered by kind, each openable to its raw record. It reloads when `refresh` changes and every few seconds while a run is going. */
export function EventsTab({ pid, pipeline, refresh, running }: { pid: number; pipeline: string; refresh: string; running: boolean }) {
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState<LogPage | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { if (!running) return; const id = setInterval(() => setTick((n) => n + 1), 3000); return () => clearInterval(id); }, [running]);
  useEffect(() => {
    let live = true;
    orchApi(pipeline).events(pid, { names: EVENT_FILTERS.find((f) => f.id === filter)?.names, tail: true, limit: 300 }).then((p) => live && setPage(p)).catch(() => live && setPage(null));
    return () => { live = false; };
  }, [pid, pipeline, filter, refresh, tick]);
  const events = page ? [...page.events].reverse() : [];
  return (
    <div className="flex h-full min-h-0 flex-col text-xs" data-testid="orch-events">
      <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-border px-2 py-1.5" role="group" aria-label="Filter">
        {EVENT_FILTERS.map((f) => (
          <button key={f.id} type="button" onClick={() => setFilter(f.id)} aria-pressed={filter === f.id} data-testid={`orch-events-filter-${f.id}`}
            className={cn("cursor-pointer rounded-full border px-2 py-0.5 text-[11px]", filter === f.id ? "border-accent bg-accent/15" : "border-border text-muted hover:bg-surface-2")}>{f.label}</button>))}
        {page && <span className="ml-auto text-[10px] text-muted" data-testid="orch-events-count">{events.length} shown · {page.last_seq} recorded</span>}
      </div>
      {page && page.dropped > 0 && <p className="shrink-0 px-3 py-1 text-[11px] text-warn" data-testid="orch-events-dropped">{page.dropped} events could not be written to the log (disk full or folder gone).</p>}
      {!page ? <p className="p-4 text-muted">Loading…</p>
        : !events.length ? <p className="p-4 text-muted" data-testid="orch-events-empty">{page.last_seq ? "No event of this kind yet." : "Nothing recorded yet. Every step of a run appears here."}</p>
          : <ul className="min-h-0 flex-1 overflow-auto px-2 py-1">{events.map((e) => (
            <li key={e.seq} data-testid="orch-event" data-name={e.name} data-seq={e.seq}>
              <button type="button" onClick={() => setOpen(open === e.seq ? null : e.seq)} aria-expanded={open === e.seq}
                className={cn("flex w-full cursor-pointer items-baseline gap-2 rounded px-1 py-0.5 text-left font-mono text-[11px] hover:bg-surface-2", tone(e) === "bad" ? "text-danger" : tone(e) === "warn" ? "text-warn" : "text-muted")}>
                <span className="shrink-0">{clock(e.t)}</span><span className="w-28 shrink-0 truncate text-accent">{e.name}</span><span className="min-w-0 flex-1 truncate text-foreground">{summarize(e)}</span></button>
              {open === e.seq && <pre className="mb-1 max-h-48 overflow-auto rounded bg-surface p-2 text-[10px]" data-testid="orch-event-raw">{JSON.stringify(e, null, 2)}</pre>}
            </li>))}</ul>}
    </div>
  );
}
