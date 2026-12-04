import { useState } from "react";
import { GitBranch, GitMerge, Lock, Loader2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { api } from "../../services/api";
import { cn } from "../../lib/utils";
import type { OrchChild, OrchStudioCard } from "../../services/types";

const TONE: Record<OrchChild["status"], string> = { queued: "text-warn", running: "text-accent", done: "text-ok", failed: "text-danger", stopped: "text-muted" };

/** Child pipelines in the studio: for a child, whose it is and what it may write; for a parent, each child with its write set, the lock it waits for, its worktree and branch, and the merge step that waits for you.
 *  Children are started by the Orchestrator itself, never by hand. */
export function ChildrenBlock({ card, onDone, toast }: { card: OrchStudioCard; onDone(): void; toast(text: string, level?: "info" | "error" | "success"): void }) {
  const [busy, setBusy] = useState(false);
  const kids = card.children ?? [];
  const m = card.merge;
  if (!card.parent && !kids.length) return null;
  const approve = async () => {
    setBusy(true);
    try { const r = await api.orchApproveMerge(card.project.id, card.pipeline.id); toast(r.merge.status === "done" ? (r.merge.message ?? "Merged.") : (r.merge.message ?? "The merge stopped."), r.merge.status === "done" ? "success" : "error"); onDone(); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } finally { setBusy(false); }
  };
  return (
    <div className="mt-2 space-y-1.5 rounded-md border border-border/70 bg-surface-2/40 p-2 text-[11px]" data-testid="studio-children" onClick={(e) => e.stopPropagation()}>
      {card.parent && <div data-testid="studio-parent"><span className="text-muted">Child of</span> <span className="font-mono">{card.parent.pipeline}</span>
        <div className="mt-0.5 flex items-center gap-1 text-muted"><Lock size={11} />may write <span className="font-mono text-foreground">{(card.write_set ?? []).join(", ") || "-"}</span></div>
        {card.waiting_lock && <div className="text-warn" data-testid="studio-waiting">waiting for pipeline {card.waiting_lock.waiting_for} on {card.waiting_lock.on || "the whole project"}</div>}
        {card.worktree && <div className="truncate font-mono text-muted" title={card.worktree}>worktree {card.worktree}</div>}</div>}
      {kids.length > 0 && <ul className="space-y-1" data-testid="studio-child-list">
        {kids.map((k) => (
          <li key={k.id} data-testid="studio-child" data-status={k.status} className="rounded border border-border/60 bg-surface px-1.5 py-1">
            <div className="flex items-center gap-1.5"><span className="font-medium">{k.name}</span><span className={cn("ml-auto", TONE[k.status])}>{k.status === "running" && <Loader2 size={10} className="mr-1 inline animate-spin" />}{k.status}</span></div>
            <div className="text-muted">writes <span className="font-mono text-foreground">{k.write_set.join(", ")}</span></div>
            {k.status === "queued" && k.reason && <div className="text-warn" data-testid="studio-child-waiting">{k.reason}</div>}
            {(k.branch || k.worktree) && <div className="flex items-center gap-1 truncate font-mono text-muted" title={k.worktree ?? ""}><GitBranch size={10} />{k.branch ?? ""}{k.worktree ? ` · ${k.worktree}` : k.in_main ? " · in the project folder" : ""}</div>}
            {k.status === "failed" && k.reason && <div className="text-danger">{k.reason}</div>}
          </li>))}
      </ul>}
      {m && m.status !== "none" && kids.length > 0 && <div className="flex flex-wrap items-center gap-2 border-t border-border/60 pt-1.5" data-testid="studio-merge" data-status={m.status}>
        <GitMerge size={12} className="text-accent" />
        {m.status === "waiting" && <span className="text-muted">Merge: waiting for the children to finish</span>}
        {m.status === "ready" && <><span>Merge waits for your approval: {(m.order ?? []).join(" → ") || "nothing to merge"}{(m.skipped ?? []).length ? ` (not merged: ${m.skipped!.map((x) => x.id).join(", ")})` : ""}</span>
          <Button size="sm" className="ml-auto" disabled={busy} onClick={() => void approve()} data-testid="studio-merge-approve">Approve merge</Button></>}
        {m.status === "conflict" && <><span className="text-danger">Merge stopped: {(m.conflicts ?? []).join(", ") || m.message}</span><Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => void approve()} data-testid="studio-merge-approve">Try again</Button></>}
        {m.status === "done" && <span className="text-ok">Merged into {m.branch ?? "a new branch"}; your branch is untouched.</span>}
      </div>}
    </div>
  );
}
