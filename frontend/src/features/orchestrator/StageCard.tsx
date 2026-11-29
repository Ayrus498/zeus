import { AlertTriangle, Check, CircleDot, Clock, Loader2, Play, RotateCcw } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { OrchStage, OrchStatus } from "../../services/types";
import { STATUS_LABEL, type FeedLine } from "./feed";

export const TONE: Record<OrchStatus, string> = { pending: "text-muted", running: "text-accent", review: "text-warn", approved: "text-ok", stale: "text-warn", failed: "text-danger" };
export const ICON: Record<OrchStatus, typeof Check> = { pending: CircleDot, running: Loader2, review: Clock, approved: Check, stale: RotateCcw, failed: AlertTriangle };

/** One stage in the pipeline conversation: what it is, where it stands, and what you can do with it. */
export function StageCard({ stage, selected, busy, running, feed, excerpt, onSelect, onRun, onApprove, onEdit }: {
  stage: OrchStage; selected: boolean; busy: boolean; running: boolean; feed: FeedLine[]; excerpt: string;
  onSelect(): void; onRun(): void; onApprove(): void; onEdit(): void;
}) {
  const Icon = ICON[stage.status];
  const canRun = !busy && !running && (!stage.blocked || stage.status === "review");
  return (
    <article className={cn("rounded-xl border bg-surface p-3", selected ? "border-accent" : "border-border")} data-testid={`orch-stage-${stage.n}`} data-status={stage.status} aria-current={selected}>
      <header className="flex cursor-pointer flex-wrap items-center gap-2" onClick={onSelect}>
        <Icon size={16} className={cn("shrink-0", TONE[stage.status], stage.status === "running" && "animate-spin")} />
        <h3 className="text-sm font-semibold">{stage.n}. {stage.name}</h3>
        <span className={cn("text-xs", TONE[stage.status])} data-testid={`orch-status-${stage.n}`}>{STATUS_LABEL[stage.status]}</span>
        <span className="ml-auto truncate text-[11px] text-muted">{stage.agent.replace(/-/g, " ")} · {stage.n === 7 ? "real tests" : stage.model ?? "no model"} · docs/{stage.doc}</span>
      </header>
      {stage.reason && <p className={cn("mt-2 rounded-md px-3 py-2 text-xs", stage.status === "failed" ? "bg-danger/15 text-danger" : "bg-warn/10 text-warn")} role="alert" data-testid={`orch-reason-${stage.n}`}>{stage.reason}</p>}
      {stage.change && <p className="mt-2 rounded-md bg-surface-2 px-3 py-1.5 text-xs text-muted">Change to apply: {stage.change}</p>}
      {stage.status === "running" && feed.length > 0 && (
        <div className="mt-2 rounded-md border border-border bg-background p-2 font-mono text-[11px]" data-testid="orch-feed" aria-live="polite">
          {feed.slice(-8).map((l) => <div key={l.id} className={cn("truncate", l.kind === "error" ? "text-danger" : l.kind === "tool" ? "text-accent" : l.kind === "end" ? "text-ok" : "text-muted")}>{l.kind === "tool" ? "▸ " : ""}{l.text}</div>)}
          <div className="text-muted">working…</div>
        </div>)}
      {(stage.status === "review" || stage.status === "approved") && excerpt && (
        <pre className="mt-2 max-h-28 overflow-hidden whitespace-pre-wrap rounded-md bg-background p-2 font-mono text-[11px] text-muted" data-testid={`orch-excerpt-${stage.n}`}>{excerpt}</pre>)}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {stage.status === "review" && <Button size="sm" onClick={onApprove} disabled={busy || running} data-testid={`orch-approve-${stage.n}`}><Check size={13} />{stage.n < 7 ? "Approve and continue" : "Approve"}</Button>}
        {stage.status === "review" && <Button size="sm" variant="secondary" onClick={onEdit} data-testid={`orch-edit-${stage.n}`}>Edit the document</Button>}
        <Button size="sm" variant={stage.status === "review" ? "outline" : "default"} onClick={onRun} disabled={!canRun} title={stage.blocked ?? undefined} data-testid={`orch-run-${stage.n}`}>
          <Play size={13} />{stage.status === "pending" ? "Run" : stage.status === "review" ? "Redo with feedback" : "Run again"}</Button>
        {stage.blocked && stage.status !== "review" && stage.status !== "running" && <span className="text-[11px] text-muted" data-testid={`orch-blocked-${stage.n}`}>{stage.blocked}</span>}
      </div>
    </article>
  );
}
