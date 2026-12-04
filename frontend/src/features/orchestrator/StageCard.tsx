import { useEffect, useState } from "react";
import { AlertTriangle, Sparkles, Bot, Check, ChevronDown, CircleDot, Clock, Cpu, FileText, Loader2, Play, RotateCcw, Square } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { OrchStage, OrchStatus } from "../../services/types";
import { STATUS_LABEL } from "./feed";
import { OrchConsole } from "./OrchConsole";
import { LOOK, PHASES, startsOpen } from "./phaseUi";

export const TONE: Record<OrchStatus, string> = { pending: "text-muted", running: "text-accent", review: "text-warn", approved: "text-ok", stale: "text-warn", failed: "text-danger" };
export const ICON: Record<OrchStatus, typeof Check> = { pending: CircleDot, running: Loader2, review: Clock, approved: Check, stale: RotateCcw, failed: AlertTriangle };

/** One phase of the pipeline as a card: its icon and what it is for, where it stands, and what you can do with it. A phase that is approved folds to one line; the phase in progress, waiting for you,
 *  failed, or next in line is open, and a running one shows a moving bar and what the agent is doing. */
export function StageCard({ pid, pipeline, stage, selected, busy, running, next, excerpt, onSelect, onRun, onApprove, onEdit, onStop }: {
  pid: number; pipeline: string; stage: OrchStage; selected: boolean; busy: boolean; running: boolean; next: boolean; excerpt: string;
  onSelect(): void; onRun(): void; onApprove(): void; onEdit(): void; onStop?(): void;
}) {
  const Icon = ICON[stage.status];
  const Phase = PHASES[stage.n].icon;
  const look = LOOK[stage.status];
  const [open, setOpen] = useState(startsOpen(stage.status, next));
  useEffect(() => { setOpen(startsOpen(stage.status, next)); }, [stage.status, next]);              // approving folds a phase away, a phase that starts or needs you opens
  const canRun = !busy && !running && (!stage.blocked || stage.status === "review");
  return (
    <article className={cn("overflow-hidden rounded-xl border border-l-4 bg-surface shadow-sm transition-colors", look.bar, selected ? "border-accent/60 ring-1 ring-accent/30" : "border-border", stage.status === "review" && "bg-warn/5")}
      data-testid={`orch-stage-${stage.n}`} data-status={stage.status} data-open={open} aria-current={selected}>
      <header className="flex cursor-pointer items-center gap-3 px-3 py-2.5" onClick={() => { onSelect(); setOpen(true); }}>
        <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-lg", look.tile)}><Phase size={18} /></span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold">{stage.name}</h3>
          <p className="truncate text-[11px] text-muted">{PHASES[stage.n].blurb}</p>
        </div>
        <span className={cn("flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium", look.pill)} data-testid={`orch-status-${stage.n}`}>
          <Icon size={12} className={cn(stage.status === "running" && "animate-spin")} />{STATUS_LABEL[stage.status]}</span>
        <button type="button" className="grid h-6 w-6 shrink-0 cursor-pointer place-items-center rounded text-muted hover:bg-surface-2 hover:text-foreground" aria-expanded={open} aria-label={open ? `Fold ${stage.name}` : `Open ${stage.name}`}
          data-testid={`orch-fold-${stage.n}`} onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}><ChevronDown size={15} className={cn("transition-transform", open && "rotate-180")} /></button>
      </header>
      {stage.status === "running" && <div className="orch-indeterminate relative h-1 overflow-hidden bg-surface-2" role="progressbar" aria-label="Working"><span className="absolute inset-y-0 w-1/3 rounded bg-accent" /></div>}
      {open && (
        <div className="space-y-2.5 border-t border-border/60 px-3 pb-3 pt-2.5">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
            <span className="flex items-center gap-1 rounded-md bg-surface-2 px-1.5 py-0.5"><Bot size={11} />{stage.agent.replace(/-/g, " ")}</span>
            <span className="flex items-center gap-1 rounded-md bg-surface-2 px-1.5 py-0.5"><Cpu size={11} />{stage.n === 7 ? "real tests" : stage.model ?? "no model"}</span>
            <span className="flex items-center gap-1 rounded-md bg-surface-2 px-1.5 py-0.5 font-mono"><FileText size={11} />docs/{stage.doc}</span>
            {(stage.skills?.length ?? 0) > 0 && <span className="flex items-center gap-1 rounded-md bg-accent/10 px-1.5 py-0.5 text-accent" title="The skills Zeus-Agent chose for this phase" data-testid={`orch-skills-${stage.n}`}><Sparkles size={11} />{stage.skills!.join(", ")}</span>}
          </div>
          {stage.status === "review" && <p className="flex items-center gap-2 rounded-lg bg-warn/15 px-3 py-2 text-xs font-medium text-warn"><Clock size={14} />The document is written. Read it, then approve it to start the next phase.</p>}
          {stage.reason && <p className={cn("rounded-lg px-3 py-2 text-xs", stage.status === "failed" ? "bg-danger/15 text-danger" : "bg-warn/10 text-warn")} role="alert" data-testid={`orch-reason-${stage.n}`}>{stage.reason}</p>}
          {stage.change && <p className="rounded-lg bg-surface-2 px-3 py-1.5 text-xs text-muted">Change to apply: {stage.change}</p>}
          {stage.status !== "pending" && stage.status !== "stale" && <OrchConsole pid={pid} pipeline={pipeline} stage={stage.n} running={stage.status === "running"} />}
          {(stage.status === "review" || stage.status === "approved") && excerpt && (
            <pre className="max-h-28 overflow-hidden whitespace-pre-wrap rounded-lg bg-background p-2.5 font-mono text-[11px] text-muted [mask-image:linear-gradient(to_bottom,black_70%,transparent)]" data-testid={`orch-excerpt-${stage.n}`}>{excerpt}</pre>)}
          <div className="flex flex-wrap items-center gap-2">
            {stage.status === "review" && <Button size="sm" onClick={onApprove} disabled={busy || running} data-testid={`orch-approve-${stage.n}`}><Check size={13} />{stage.n < 7 ? "Approve and continue" : "Approve"}</Button>}
            {stage.status === "review" && <Button size="sm" variant="secondary" onClick={onEdit} data-testid={`orch-edit-${stage.n}`}>Edit the document</Button>}
            {stage.status === "running" && onStop && <Button size="sm" variant="outline" onClick={onStop} data-testid={`orch-stop-${stage.n}`} title="Stop this phase now. You can retry it afterwards."><Square size={12} fill="currentColor" />Stop</Button>}
            <Button size="sm" variant={stage.status === "review" || stage.status === "approved" ? "outline" : "default"} onClick={onRun} disabled={!canRun} title={stage.blocked ?? undefined} data-testid={`orch-run-${stage.n}`}>
              <Play size={13} />{stage.status === "pending" ? "Run" : stage.status === "review" ? "Redo with feedback" : stage.status === "failed" ? "Retry" : "Run again"}</Button>
            {stage.blocked && stage.status !== "review" && stage.status !== "running" && <span className="text-[11px] text-muted" data-testid={`orch-blocked-${stage.n}`}>{stage.blocked}</span>}
          </div>
        </div>)}
    </article>
  );
}
