import { useEffect, useMemo, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, CircleAlert, Cpu, FilePlus2, Layers } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { api } from "../../services/api";
import type { OrchActivity, OrchStudio, OrchStudioCard } from "../../services/types";
import { Flow } from "./Flow";
import { useApp } from "../../stores/app";
import { ChildrenBlock } from "./ChildrenBlock";
import { fmtDuration } from "./feed";
import { groupByProject, isCreation, needsYou, progressPct, statusLine } from "./studio";

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const TONE = { running: "text-accent", waiting: "text-warn", failed: "text-danger", done: "text-ok", idle: "text-muted" } as const;
const KIND_TONE: Record<string, string> = { stage_start: "text-accent", approved: "text-ok", stage_end: "text-muted", repair: "text-warn", tests: "text-muted", step: "text-muted", change: "text-warn", run_start: "text-muted", stale: "text-warn" };

function Tile({ icon: Icon, label, value, tone, testId }: { icon: typeof Layers; label: string; value: number; tone?: string; testId: string }) {
  return <div className="flex items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2" data-testid={testId}><Icon size={16} className={tone ?? "text-muted"} /><div><div className="font-mono text-lg font-semibold leading-tight">{value}</div><div className="text-[11px] text-muted">{label}</div></div></div>;
}

/** The studio: every pipeline of every project at a glance (progress, who is working, what waits for you), the flow of the selected pipeline, and the logs of what the agents did. */
export function Studio({ onOpen }: { onOpen(projectId: number, pipelineId: string, stage?: number): void }) {
  const [data, setData] = useState<OrchStudio | null>(null);
  const [events, setEvents] = useState<OrchActivity[]>([]);
  const [logTab, setLogTab] = useState<"activity" | "creations">("activity");
  const [selected, setSelected] = useState<string | null>(null);                            // "<project id>:<pipeline id>"
  const [filter, setFilter] = useState<string>("all");
  const [now, setNow] = useState(Date.now() / 1000);
  const [error, setError] = useState<string | null>(null);
  const toast = useApp((s) => s.toast);

  useEffect(() => {                                                                          // one request at a time, the next one after the answer; nothing while the window is hidden
    let stop = false, timer: ReturnType<typeof setTimeout> | undefined;
    const pull = async () => {
      if (!document.hidden) {
        try {
          const [s, a] = await Promise.all([api.orchStudio(), api.orchActivity({ creations: logTab === "creations", limit: 200 })]);
          if (!stop) { setData(s); setEvents(a.events); setError(null); }
        } catch (e) { if (!stop) setError(e instanceof Error ? e.message : String(e)); }
      }
      if (!stop) timer = setTimeout(() => void pull(), 2000);
    };
    void pull();
    return () => { stop = true; if (timer) clearTimeout(timer); };
  }, [logTab]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);

  const cards = data?.pipelines ?? [];
  const key = (c: OrchStudioCard) => `${c.project.id}:${c.pipeline.id}`;
  const chosen = cards.find((c) => key(c) === selected) ?? cards.find((c) => c.running) ?? cards.find((c) => c.review.length) ?? [...cards].sort((a, b) => b.updated - a.updated)[0] ?? null;        // the one you picked, else the busiest
  const groups = useMemo(() => groupByProject(cards), [cards]);
  const working = cards.filter((c) => c.running);
  const shown = events.filter((e) => (filter === "all" || `${e.project_id}:${e.pipeline_id}` === filter) && (logTab === "creations" ? isCreation(e) : true));
  const t = data?.totals;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-auto p-4" data-testid="orch-studio">
      {error && <div className="mb-3 rounded-md bg-danger/15 px-3 py-2 text-xs text-danger" role="alert">Cannot read the studio: {error}</div>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5" data-testid="studio-tiles">
        <Tile icon={Layers} label="Pipelines" value={t?.pipelines ?? 0} testId="studio-tile-pipelines" />
        <Tile icon={Cpu} label="Agents working" value={t?.running ?? 0} tone="text-accent" testId="studio-tile-running" />
        <Tile icon={CircleAlert} label="Approvals waiting" value={t?.waiting ?? 0} tone="text-warn" testId="studio-tile-waiting" />
        <Tile icon={AlertTriangle} label="Failed stages" value={t?.failed ?? 0} tone="text-danger" testId="studio-tile-failed" />
        <Tile icon={CheckCircle2} label="Pipelines done" value={t?.done ?? 0} tone="text-ok" testId="studio-tile-done" />
      </div>

      {chosen && (
        <section className="mt-4 rounded-xl border border-border bg-surface p-3" data-testid="studio-flow" aria-label="Flow">
          <div className="mb-2 flex flex-wrap items-center gap-2"><h2 className="text-sm font-semibold">Flow · {chosen.project.name} / {chosen.pipeline.name}</h2>
            <span className="text-xs text-muted">{chosen.approved}/{chosen.total} approved · {chosen.tool_calls} tool calls{chosen.repair_rounds ? ` · ${chosen.repair_rounds} repair round(s)` : ""}</span>
            <Button size="sm" variant="outline" className="ml-auto" onClick={() => onOpen(chosen.project.id, chosen.pipeline.id)} data-testid="studio-open-flow">Open this pipeline</Button></div>
          <Flow stages={chosen.stages} />
        </section>)}

      <div className="mt-4 grid min-h-0 gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-label="Pipelines" data-testid="studio-pipelines">
          <h2 className="mb-2 text-sm font-semibold">Pipelines</h2>
          {!cards.length && <p className="rounded-lg border border-dashed border-border p-6 text-center text-xs text-muted" data-testid="studio-empty">No pipelines yet. Open a folder or create a project, and describe what to build.</p>}
          {groups.map((g) => (
            <div key={g.project.id} className="mb-4">
              <div className="mb-1 flex items-center gap-1.5 text-[11px] text-muted"><span className="truncate font-mono" title={g.project.path} data-testid="studio-project">{g.project.name} · {g.project.path}</span>{g.cards.some((c) => needsYou(c) > 0) && <span className="flex shrink-0 items-center gap-0.5 text-warn" data-testid="studio-project-badge"><CircleAlert size={12} strokeWidth={2.4} />{g.cards.reduce((a, c) => a + needsYou(c), 0)} to approve</span>}</div>
              <ul className="grid gap-2 md:grid-cols-2">
                {g.cards.map((c) => {
                  const s = statusLine(c, now);
                  return (
                    <li key={key(c)}>
                      <article onClick={() => setSelected(key(c))} data-testid="studio-card" data-project={c.project.name} data-pipeline={c.pipeline.id} data-tone={s.tone} aria-current={chosen ? key(chosen) === key(c) : false}
                        className={cn("cursor-pointer rounded-lg border bg-surface p-3 hover:border-muted", chosen && key(chosen) === key(c) ? "border-accent" : "border-border")}>
                        <div className="flex items-baseline gap-2"><span className="truncate text-sm font-semibold">{c.project.name}</span><span className="truncate text-xs text-muted">{c.pipeline.name}</span>
                          {needsYou(c) > 0 && <CircleAlert size={14} className="ml-auto shrink-0 text-warn" aria-label="Approval needed" />}</div>
                        {c.request && <p className="mt-0.5 line-clamp-2 text-[11px] text-muted">{c.request}</p>}
                        <div className="mt-2 h-1.5 overflow-hidden rounded bg-surface-2" role="progressbar" aria-valuenow={progressPct(c)} aria-valuemin={0} aria-valuemax={100}><div className="h-full bg-ok" style={{ width: `${progressPct(c)}%` }} /></div>
                        <div className="mt-2"><Flow stages={c.stages} compact /></div>
                        <ChildrenBlock card={c} onDone={() => undefined} toast={toast} />
                        <div className={cn("mt-2 text-xs", TONE[s.tone])} data-testid="studio-status">{s.text}</div>
                        <div className="mt-2 flex gap-2"><Button size="sm" variant="outline" onClick={(e) => { e.stopPropagation(); onOpen(c.project.id, c.pipeline.id, c.review[0]); }} data-testid="studio-open">Open</Button></div>
                      </article>
                    </li>);
                })}
              </ul>
            </div>))}
        </section>

        <div className="space-y-4">
          <section aria-label="Agents at work" data-testid="studio-agents">
            <h2 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><Cpu size={14} className="text-accent" />Agents at work</h2>
            {!working.length && <p className="rounded-lg border border-dashed border-border p-3 text-xs text-muted" data-testid="studio-agents-idle">No agent is working right now.</p>}
            <ul className="space-y-2">
              {working.map((c) => (
                <li key={key(c)} className="rounded-lg border border-accent/50 bg-accent/5 p-2.5 text-xs" data-testid="studio-agent">
                  <div className="flex items-center gap-2"><span className="h-2 w-2 animate-pulse rounded-full bg-accent" /><span className="font-medium">{c.running!.agent.replace(/-/g, " ")}</span>
                    <span className="text-muted">stage {c.running!.stage}</span><span className="ml-auto font-mono text-muted">{c.running!.since ? fmtDuration(Math.max(0, now - c.running!.since)) : ""}</span></div>
                  <div className="mt-0.5 truncate text-muted">{c.project.name} / {c.pipeline.name} · {c.running!.model || "model not recorded"}</div>
                  {c.running!.tool && <div className="mt-0.5 truncate font-mono text-[11px] text-muted">▸ {c.running!.tool} {c.running!.args}</div>}
                </li>))}
            </ul>
          </section>

          <section aria-label="Logs" data-testid="studio-log">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <div className="flex rounded-md border border-border p-0.5" role="tablist" aria-label="Log">
                {([["activity", "Activity", Activity], ["creations", "Creation log", FilePlus2]] as const).map(([id, label, Icon]) => (
                  <button key={id} role="tab" aria-selected={logTab === id} data-testid={`studio-log-${id}`} onClick={() => setLogTab(id)}
                    className={cn("flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-xs", logTab === id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}><Icon size={12} />{label}</button>))}
              </div>
              <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Pipeline filter" data-testid="studio-log-filter" className="ml-auto h-7 max-w-[11rem] cursor-pointer rounded-md border border-border bg-surface px-1.5 text-xs">
                <option value="all">All pipelines</option>
                {cards.map((c) => <option key={key(c)} value={key(c)}>{c.project.name} / {c.pipeline.name}</option>)}</select>
            </div>
            <ul className="max-h-96 space-y-0.5 overflow-auto rounded-lg border border-border bg-surface p-2" data-testid="studio-log-list">
              {!shown.length && <li className="py-3 text-center text-xs text-muted" data-testid="studio-log-empty">{logTab === "creations" ? "No file has been created yet." : "Nothing has happened yet."}</li>}
              {shown.map((e, i) => (
                <li key={`${e.run}${e.t}${i}`} className="flex gap-2 font-mono text-[11px]" data-testid="studio-log-item" data-kind={e.kind}>
                  <span className="shrink-0 text-muted">{clock(e.t)}</span>
                  <span className={cn("min-w-0 flex-1 break-words", KIND_TONE[e.kind] ?? "text-muted", e.ok === false && "text-danger")}>{logTab === "creations" ? <><span className="text-accent">{e.tool === "create_file" ? "created" : e.tool === "edit_file" ? "edited" : "deleted"}</span> {e.path}</> : e.text}
                    <span className="ml-1 text-[10px] text-muted/70">{e.project} / {e.pipeline}</span></span>
                </li>))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
