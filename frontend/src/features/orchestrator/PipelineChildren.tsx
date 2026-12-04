import { useState } from "react";
import { ArrowUpLeft, GitBranch, GitMerge, Loader2, Lock } from "lucide-react";
import { Button } from "../../components/ui/button";
import { api } from "../../services/api";
import { cn } from "../../lib/utils";
import type { OrchStudioStage, OrchView } from "../../services/types";
import { Flow } from "./Flow";

const TONE: Record<string, string> = { queued: "text-warn", running: "text-accent", done: "text-ok", failed: "text-danger", stopped: "text-muted" };
const asFlow = (stages: { n: number; name: string; status: OrchStudioStage["status"] }[]): OrchStudioStage[] =>
  stages.map((s) => ({ n: s.n, name: s.name, agent: "", status: s.status, reason: "", attempts: 0, seconds: 0, tool_calls: 0, repair_rounds: 0, failing_tests: 0 }));

/** The pipelines the Orchestrator started from this one, drawn in the pipeline panel: each with its own phases, what it may write, whether it waits for another, its branch and worktree, and the merge that
 *  waits for you when they are all done. You cannot start one yourself; you can open one to follow it. For a child pipeline it shows whose child it is. */
export function PipelineChildren({ view, pid, onOpen, toast }: { view: OrchView; pid: number; onOpen(pipelineId: string): void; toast(text: string, level?: "info" | "error" | "success"): void }) {
  const [busy, setBusy] = useState(false);
  const kids = view.children ?? [], m = view.merge;
  if (!view.parent && !kids.length) return null;
  const approve = async () => {
    setBusy(true);
    try { const r = await api.orchApproveMerge(pid, view.pipeline.id); toast(r.merge.message ?? (r.merge.status === "done" ? "Merged." : "The merge stopped."), r.merge.status === "done" ? "success" : "error"); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } finally { setBusy(false); }
  };
  return (
    <section className="space-y-2 rounded-xl border border-border bg-surface p-3" aria-label="Pipelines the Orchestrator started" data-testid="orch-children">
      {view.parent && <div className="flex flex-wrap items-center gap-2 text-xs" data-testid="orch-parent-banner">
        <span className="rounded bg-accent/15 px-1.5 py-0.5 text-accent">Started by the Orchestrator</span>
        <button type="button" className="flex cursor-pointer items-center gap-1 text-accent underline" onClick={() => onOpen(view.parent!.pipeline)} data-testid="orch-open-parent"><ArrowUpLeft size={12} />Back to {view.parent.pipeline === "main" ? "the main pipeline" : view.parent.pipeline}</button>
        <span className="flex items-center gap-1 text-muted"><Lock size={11} />may write <span className="font-mono text-foreground">{(view.write_set ?? []).join(", ") || "-"}</span></span></div>}
      {kids.length > 0 && <>
        <h3 className="flex items-center gap-1.5 text-sm font-semibold"><GitBranch size={14} className="text-accent" />Pipelines started by the Orchestrator <span className="font-normal text-muted">({kids.length})</span></h3>
        <ul className="space-y-2" data-testid="orch-child-list">
          {kids.map((k) => (
            <li key={k.id} data-testid="orch-child" data-status={k.status} className="rounded-lg border border-border/70 bg-background p-2 text-xs">
              <div className="flex items-center gap-2"><button type="button" className="cursor-pointer truncate text-sm font-medium hover:text-accent" onClick={() => onOpen(k.id)} title="Open this pipeline" data-testid="orch-child-open">{k.name}</button>
                <span className={cn("ml-auto flex shrink-0 items-center gap-1", TONE[k.status])}>{k.status === "running" && <Loader2 size={11} className="animate-spin" />}{k.status}</span></div>
              {k.request && <p className="mt-0.5 line-clamp-2 text-muted">{k.request}</p>}
              <div className="mt-1"><Flow stages={asFlow(k.stages ?? [])} compact /></div>
              <div className="mt-1 text-muted">may write <span className="font-mono text-foreground">{k.write_set.join(", ")}</span></div>
              {k.status === "queued" && k.reason && <div className="text-warn" data-testid="orch-child-waiting">{k.reason}</div>}
              {k.status === "failed" && k.reason && <div className="text-danger">{k.reason}</div>}
              {(k.branch || k.worktree) && <div className="flex items-center gap-1 truncate font-mono text-muted" title={k.worktree ?? ""}><GitBranch size={10} />{k.branch ?? ""}{k.worktree ? ` · ${k.worktree}` : k.in_main ? " · in the project folder" : ""}</div>}
            </li>))}
        </ul>
        {m && m.status !== "none" && <div className="flex flex-wrap items-center gap-2 border-t border-border/60 pt-2 text-xs" data-testid="orch-merge" data-status={m.status}>
          <GitMerge size={13} className="text-accent" />
          {m.status === "waiting" && <span className="text-muted">The merge comes when every pipeline above has finished.</span>}
          {m.status === "ready" && <><span>The merge waits for your approval: {(m.order ?? []).join(" → ") || "nothing to merge"}{(m.skipped ?? []).length ? ` (not merged: ${m.skipped!.map((x) => x.id).join(", ")})` : ""}</span>
            <Button size="sm" className="ml-auto" disabled={busy} onClick={() => void approve()} data-testid="orch-merge-approve">Approve merge</Button></>}
          {m.status === "conflict" && <><span className="text-danger">The merge stopped: {(m.conflicts ?? []).join(", ") || m.message}</span><Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => void approve()}>Try again</Button></>}
          {m.status === "done" && <span className="text-ok">Merged into {m.branch ?? "a new branch"}; your branch is untouched.</span>}
        </div>}
      </>}
    </section>
  );
}
