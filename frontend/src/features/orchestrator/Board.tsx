import { useState } from "react";
import { Check, CircleAlert, GripVertical, Play, Square } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { OrchStage } from "../../services/types";
import { byColumn, COLUMNS, moveFor, type Column } from "./board";

const TOP: Record<Column, string> = { todo: "border-t-muted", progress: "border-t-accent", approval: "border-t-warn", failed: "border-t-danger", done: "border-t-ok" };

/** The phases as a Kanban board: To do, In progress, Needs approval, Failed, Done. Drag a card to In progress to run it, or to Done to approve it; the buttons do the same. */
export function Board({ stages, selected, busy, running, onSelect, onRun, onApprove, onRefuse, onStop }: {
  onStop?(): void;
  stages: OrchStage[]; selected: number; busy: boolean; running: boolean; onSelect(n: number): void; onRun(n: number): void; onApprove(n: number): void; onRefuse(why: string): void;
}) {
  const cols = byColumn(stages);
  const [over, setOver] = useState<Column | null>(null);
  const drop = (to: Column, e: React.DragEvent) => {
    e.preventDefault(); setOver(null);
    const stage = stages.find((s) => s.n === Number(e.dataTransfer.getData("text/plain")));
    if (!stage) return;
    const m = moveFor(stage, to);
    if (m.kind === "run") { if (busy || running) onRefuse("Another stage is running."); else onRun(stage.n); }
    else if (m.kind === "approve") onApprove(stage.n);
    else if (m.why) onRefuse(m.why);
  };
  return (
    <div className="flex h-full min-h-0 gap-3 overflow-x-auto p-4" data-testid="orch-board" role="group" aria-label="Pipeline board">
      {COLUMNS.map((c) => (
        <section key={c.id} data-testid={`orch-col-${c.id}`} data-count={cols[c.id].length} aria-label={c.title} title={c.hint}
          onDragOver={(e) => { e.preventDefault(); setOver(c.id); }} onDragLeave={() => setOver((o) => (o === c.id ? null : o))} onDrop={(e) => drop(c.id, e)}
          className={cn("flex min-h-0 w-44 min-w-36 flex-1 flex-col rounded-xl border border-t-2 border-border bg-surface/60", TOP[c.id], over === c.id && "bg-accent/10 ring-1 ring-accent")}>
          <h3 className="flex items-center gap-2 px-3 py-2 text-xs font-semibold">{c.title}
            <span className="rounded-full bg-surface-2 px-1.5 py-0.5 text-[10px] font-normal text-muted" data-testid={`orch-col-count-${c.id}`}>{cols[c.id].length}</span>
            {c.id === "approval" && cols.approval.length > 0 && <CircleAlert size={13} className="text-warn" aria-label="Approval needed" />}</h3>
          <div className="min-h-0 flex-1 space-y-2 overflow-auto px-2 pb-2">
            {!cols[c.id].length && <p className="px-1 py-3 text-center text-[11px] text-muted">{c.id === "done" ? "Nothing approved yet" : "Empty"}</p>}
            {cols[c.id].map((s) => (
              <article key={s.n} draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(s.n)); e.dataTransfer.effectAllowed = "move"; }} onClick={() => onSelect(s.n)}
                data-testid={`orch-card-${s.n}`} data-status={s.status} aria-current={selected === s.n}
                className={cn("cursor-grab rounded-lg border bg-surface p-2.5 text-left shadow-sm active:cursor-grabbing", selected === s.n ? "border-accent" : "border-border hover:border-muted")}>
                <div className="flex items-start gap-1.5"><GripVertical size={12} className="mt-0.5 shrink-0 text-muted" />
                  <div className="min-w-0 flex-1"><div className="truncate text-[13px] font-medium">{s.name}</div>
                    <div className="truncate text-[10px] text-muted">{s.agent.replace(/-/g, " ")} · {s.n === 7 ? "real tests" : s.model ?? "no model"}</div></div></div>
                {s.status === "stale" && <div className="mt-1.5 text-[11px] text-warn">Needs doing again{s.change ? `: ${s.change}` : ""}</div>}
                {s.status === "review" && <div className="mt-1.5 flex items-center gap-1 text-[11px] text-warn"><CircleAlert size={12} />Waiting for your approval</div>}
                {s.status === "failed" && s.reason && <div className="mt-1.5 line-clamp-3 text-[11px] text-danger" title={s.reason}>{s.reason}</div>}
                {s.status === "running" && <div className="mt-1.5 text-[11px] text-accent">Working…</div>}
                <div className="mt-2 flex gap-1.5" onClick={(e) => e.stopPropagation()}>
                  {s.status === "running" && onStop && <Button size="sm" variant="outline" onClick={onStop} data-testid={`orch-card-stop-${s.n}`}><Square size={11} fill="currentColor" />Stop</Button>}
                  {s.status === "review" && <Button size="sm" onClick={() => onApprove(s.n)} disabled={busy || running} data-testid={`orch-card-approve-${s.n}`}><Check size={12} />Approve</Button>}
                  {(c.id === "todo" || c.id === "failed") && <Button size="sm" variant="outline" onClick={() => onRun(s.n)} disabled={busy || running || !!s.blocked} title={s.blocked ?? undefined} data-testid={`orch-card-run-${s.n}`}><Play size={12} />{c.id === "failed" ? "Retry" : "Run"}</Button>}
                </div>
              </article>))}
          </div>
        </section>))}
    </div>
  );
}
