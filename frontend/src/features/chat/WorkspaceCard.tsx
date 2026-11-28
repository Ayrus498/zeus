import { useState } from "react";
import { FolderOpen, Home } from "lucide-react";
import { Button } from "../../components/ui/button";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";

const VERB: Record<string, string> = { create_file: "create", edit_file: "edit", delete_file: "delete", run_command: "run", read_file: "read", list_files: "look at", search_files: "search", remember: "remember", git_status: "check git in", git_diff: "check git in" };

/** In the chat, when it has no folder yet and the agent first needs files: ask which folder to work in. Answering moves the chat into that folder. */
export function WorkspaceCard() {
  const { pendingWorkspace, respondWorkspace, notify } = useApp();
  const [typed, setTyped] = useState("");
  const req = pendingWorkspace[0];
  if (!req) return null;
  const what = `${VERB[req.tool] ?? "work on"}${req.target ? ` ${req.target}` : ""}`;
  const choose = async () => {
    try { const r = await api.pickFolder(); if (r.path) respondWorkspace(req.id, r.path); }
    catch (e) { notify(String(e instanceof Error ? e.message : e), "error"); }
  };
  return (
    <div className="rounded-xl border border-accent/50 bg-surface p-4" data-testid="workspace-card" role="group" aria-label="Choose a folder">
      <div className="text-sm font-medium">Which folder should I work in?</div>
      <p className="mt-1 text-xs text-muted">To {what}, Zeus-Agent needs a project folder. This chat moves into the folder you choose; nothing is touched before that.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => void choose()} data-testid="workspace-choose"><FolderOpen size={14} /> Choose folder…</Button>
        <Button variant="secondary" onClick={() => respondWorkspace(req.id, req.home)} data-testid="workspace-home"><Home size={14} /> Use home folder</Button>
        <Button variant="secondary" onClick={() => respondWorkspace(req.id, null)} data-testid="workspace-decline">Not now</Button>
      </div>
      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (typed.trim()) respondWorkspace(req.id, typed.trim()); }}>
        <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="…or type a folder path, e.g. /home/you/notes" aria-label="Folder path" data-testid="workspace-path"
          className="h-8 min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 font-mono text-xs outline-none focus:border-accent" />
        <Button type="submit" variant="outline" disabled={!typed.trim()} data-testid="workspace-use">Use this folder</Button>
      </form>
    </div>
  );
}
