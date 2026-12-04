import { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { Button } from "../../components/ui/button";
import { orchApi } from "../../services/api";
import type { OrchHistory } from "../../services/types";

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const OPS: Record<string, string> = { create: "created", write: "changed", edit: "changed", delete: "deleted" };

/** Every file the agents wrote in this pipeline, newest first. Each row is a checkpoint: "Go back here" keeps that step and undoes everything after it, file by file, through the permission
 *  engine (a file someone else changed since is left alone). Not while a run is going. */
export function HistoryTab({ pid, pipeline, refresh, running, notify }: { pid: number; pipeline: string; refresh: string; running: boolean; notify(text: string, level?: "info" | "error"): void }) {
  const [h, setH] = useState<OrchHistory | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const load = useCallback(() => { orchApi(pipeline).history(pid).then(setH).catch(() => setH(null)); }, [pid, pipeline]);
  useEffect(load, [load, refresh]);
  const restore = async (mark: number) => {
    setBusy(mark);
    try {
      const r = await orchApi(pipeline).restore(pid, mark);
      const parts = [`${r.restored.length} restored`, `${r.deleted.length} removed`, ...(r.skipped.length ? [`${r.skipped.length} left alone (changed since)`] : []), ...(r.denied.length ? [`${r.denied.length} not allowed`] : [])];
      notify("Went back to the checkpoint: " + parts.join(", ") + ".", r.denied.length ? "error" : "info");
    } catch (e) { notify(e instanceof Error ? e.message : "Could not go back.", "error"); }
    finally { setBusy(null); setConfirm(null); load(); }
  };
  if (!h) return <p className="p-4 text-xs text-muted">Loading…</p>;
  if (!h.steps.length) return <p className="p-4 text-xs text-muted" data-testid="orch-history-empty">No file has been written yet. Each file the agents write appears here as a checkpoint.</p>;
  return (
    <div className="p-3 text-xs" data-testid="orch-history">
      <p className="mb-2 text-[11px] text-muted">Go back to a step to undo everything written after it. Files you changed yourself since are left alone.{running && " A run is going: stop it first."}</p>
      <ul className="space-y-0.5">{h.steps.map((s) => (
        <li key={s.id} className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-surface-2" data-testid="orch-history-step" data-mark={s.id}>
          <span className="shrink-0 font-mono text-muted">{clock(s.created)}</span><span className="shrink-0 text-muted">{OPS[s.op] ?? s.op}</span><span className="min-w-0 flex-1 truncate font-mono" title={s.path}>{s.path}</span>
          {s.id === h.mark ? <span className="shrink-0 text-[10px] text-muted" data-testid="orch-history-now">now</span>
            : confirm === s.id
              ? <span className="flex shrink-0 gap-1"><Button size="sm" variant="secondary" disabled={busy !== null || running} onClick={() => void restore(s.id)} data-testid="orch-history-confirm">Undo what came after</Button>
                  <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button></span>
              : <button type="button" disabled={running} onClick={() => setConfirm(s.id)} data-testid="orch-history-restore" title="Undo every file change made after this step"
                  className="flex shrink-0 cursor-pointer items-center gap-1 rounded-md border border-border px-1.5 py-0.5 text-[11px] hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50"><RotateCcw size={11} />Go back here</button>}
        </li>))}</ul>
    </div>
  );
}
