import { useEffect, useState } from "react";
import { FolderOpen } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/dialog";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";

const LAST_KEY = "zeus.orch.lastParent";

/** A new Orchestrator project: a name and the folder to create it in (any location; the last one used is remembered). */
export function NewOrchProjectDialog({ open, onClose, onCreate }: { open: boolean; onClose: () => void; onCreate: (name: string, parent: string) => Promise<void> }) {
  const home = useApp((s) => s.settings?.home) ?? "";
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { setName(""); setErr(null); let last = ""; try { last = localStorage.getItem(LAST_KEY) ?? ""; } catch { /* none */ } setParent(last || home); } }, [open, home]);
  const bad = !name.trim() || /[\\/\0]/.test(name) || name.trim() === "." || name.trim() === "..";
  const choose = async () => { try { const { path } = await api.pickFolder(); if (path) setParent(path); } catch (e) { setErr(String(e instanceof Error ? e.message : e)); } };
  const go = async () => {
    if (bad || !parent) return;
    try { await onCreate(name.trim(), parent); try { localStorage.setItem(LAST_KEY, parent); } catch { /* not remembered */ } onClose(); } catch (e) { setErr(String(e instanceof Error ? e.message : e)); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="New Orchestrator project" description="Creates an empty folder with this name inside the folder you choose, and adds it to the Orchestrator.">
      <form className="space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); void go(); }}>
        <div><label className="mb-1 block text-xs text-muted" htmlFor="opn">Project name</label>
          <input id="opn" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="calculator-service" data-testid="orch-new-name" className="h-9 w-full rounded-md border border-border bg-surface px-2 outline-none focus:border-accent" /></div>
        <div><label className="mb-1 block text-xs text-muted" htmlFor="opp">Create it in</label>
          <div className="flex gap-2"><input id="opp" value={parent} onChange={(e) => setParent(e.target.value)} placeholder="/home/you/projects" data-testid="orch-new-parent" className="h-9 min-w-0 flex-1 rounded-md border border-border bg-surface px-2 font-mono text-xs outline-none focus:border-accent" />
            <Button type="button" variant="outline" onClick={() => void choose()} data-testid="orch-new-choose"><FolderOpen size={14} />Choose…</Button></div>
          <div className="mt-1 truncate font-mono text-xs text-muted" data-testid="orch-new-path">{parent || "(choose a folder)"}/{name || "…"}</div></div>
        {name && bad && <div className="text-xs text-danger">Use a plain name, without slashes.</div>}
        {err && <div className="text-xs text-danger" role="alert">{err}</div>}
        <div className="flex justify-end"><Button type="submit" disabled={bad || !parent} data-testid="orch-new-create">Create project</Button></div>
      </form>
    </Dialog>
  );
}
