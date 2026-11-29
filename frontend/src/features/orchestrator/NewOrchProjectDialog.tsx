import { useEffect, useState } from "react";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/dialog";

/** A new Orchestrator project: a name, and (with several workspace folders) which one; the folder is made inside it. */
export function NewOrchProjectDialog({ open, workspaces, onClose, onCreate }: { open: boolean; workspaces: string[]; onClose: () => void; onCreate: (name: string, workspace: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const [ws, setWs] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { setName(""); setErr(null); setWs(workspaces[0] ?? ""); } }, [open, workspaces]);
  const bad = !name.trim() || /[\\/\0]/.test(name) || name.trim() === "." || name.trim() === "..";
  const go = async () => { if (bad || !ws) return; try { await onCreate(name.trim(), ws); onClose(); } catch (e) { setErr(String(e instanceof Error ? e.message : e)); } };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="New Orchestrator project" description="Creates an empty folder inside a workspace folder and adds it to the Orchestrator.">
      <form className="space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); void go(); }}>
        {workspaces.length > 1 && <div><label className="mb-1 block text-xs text-muted" htmlFor="opw">Workspace folder</label>
          <select id="opw" value={ws} onChange={(e) => setWs(e.target.value)} data-testid="orch-new-workspace" className="h-9 w-full cursor-pointer rounded-md border border-border bg-surface px-2">{workspaces.map((w) => <option key={w} value={w}>{w}</option>)}</select></div>}
        <div><label className="mb-1 block text-xs text-muted" htmlFor="opn">Project name</label>
          <input id="opn" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="calculator-service" data-testid="orch-new-name" className="h-9 w-full rounded-md border border-border bg-surface px-2 outline-none focus:border-accent" />
          <div className="mt-1 truncate font-mono text-xs text-muted" data-testid="orch-new-path">{ws || "(add a workspace folder first)"}/{name || "…"}</div></div>
        {name && bad && <div className="text-xs text-danger">Use a plain name, without slashes.</div>}
        {err && <div className="text-xs text-danger" role="alert">{err}</div>}
        <div className="flex justify-end"><Button type="submit" disabled={bad || !ws} data-testid="orch-new-create">Create project</Button></div>
      </form>
    </Dialog>
  );
}
