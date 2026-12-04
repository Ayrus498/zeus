import { Bot, CheckCircle2, Circle, CircleDot, ListChecks, MinusCircle } from "lucide-react";
import type { TimelineItem, TodoItem } from "../../services/types";
import { planProgress, planRows } from "./plan";

const ICON = { pending: Circle, in_progress: CircleDot, completed: CheckCircle2, cancelled: MinusCircle } as const;

/** The agent's plan (`todo` tool), kept up to date in place as it works through it. */
export function PlanCard({ todos }: { todos: TodoItem[] }) {
  const { done, total } = planProgress(todos);
  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2 text-sm" data-testid="plan-card">
      <div className="mb-1 flex items-center gap-2 text-xs font-medium text-muted"><ListChecks size={14} className="text-accent" />Plan<span className="ml-auto" data-testid="plan-progress">{done}/{total} done</span></div>
      <ul className="space-y-0.5">
        {planRows(todos).map(({ item, depth }) => { const I = ICON[item.status]; return (
          <li key={item.id} className="flex items-start gap-1.5" style={{ paddingLeft: depth * 16 }} data-testid={`plan-item-${item.id}`} data-status={item.status}>
            <I size={14} className={`mt-0.5 shrink-0 ${item.status === "completed" ? "text-ok" : item.status === "in_progress" ? "text-accent" : "text-muted"}`} />
            <span className={item.status === "completed" || item.status === "cancelled" ? "text-muted line-through" : item.status === "in_progress" ? "font-medium" : ""}>{item.content}</span></li>); })}
      </ul>
    </div>
  );
}

/** A subagent started by `delegate_task`: its goal, role and, when it ends, its report. */
export function SubagentCard({ item }: { item: Extract<TimelineItem, { kind: "subagent" }> }) {
  const run = item.status === "started";
  return (
    <div className="flex items-start gap-2 rounded-md border border-border bg-surface px-3 py-2 text-xs" data-testid={`subagent-${item.index}`} data-status={item.status}>
      <Bot size={14} className={`mt-0.5 shrink-0 ${run ? "animate-pulse text-accent" : item.status === "completed" ? "text-ok" : "text-danger"}`} />
      <div className="min-w-0"><div><span className="font-medium">Subagent {item.index}</span> <span className="text-muted">({item.role}) {run ? "working…" : item.status === "completed" ? "done" : item.status}</span></div>
        <div className="text-muted">{item.goal}</div>{!run && item.summary && <div className="mt-1 whitespace-pre-wrap">{item.summary}</div>}</div>
    </div>
  );
}
