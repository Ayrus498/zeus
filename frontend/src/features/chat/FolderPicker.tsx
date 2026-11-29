import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Folder, FolderOpen, FolderX } from "lucide-react";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";
import { cn } from "../../lib/utils";
import { tidyPath } from "../welcome/WelcomeScreen";
import type { SessionWorkspace } from "../../services/types";

/** The name on the button: the folder the conversation works in, or "No folder" for a chat that saves its files in a folder of its own. */
export const folderLabel = (w: SessionWorkspace | null): string => (!w ? "Folder" : w.folder ? (w.name ?? "Folder") : "No folder");

/** What is said next to the button about where files go (nothing for a conversation in a folder: the button is the answer). */
export function filesNote(w: SessionWorkspace | null, home?: string): string | null {
  if (!w || w.folder) return null;
  return w.exists ? `files are in ${tidyPath(w.path, home)}` : "a folder of its own is made when files are needed";
}

/** The folder button under the prompt box (like Claude's): shows where this conversation works and lets you move it to another folder, or to none. */
export function FolderPicker() {
  const { session, workspace, projects, settings, running, setSessionFolder, refreshWorkspace } = useApp();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => { void refreshWorkspace(); }, [session?.id]);                       // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", down); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);
  if (!session) return null;
  const pick = (target: { project_id?: number | null; path?: string }) => () => { setOpen(false); void setSessionFolder(target); };
  const choose = async () => {
    setOpen(false);
    try { const r = await api.pickFolder(); if (r.path) await setSessionFolder({ path: r.path }); }
    catch (e) { useApp.getState().notify(String(e instanceof Error ? e.message : e), "error"); }
  };
  const note = filesNote(workspace, settings?.home);
  const item = "flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50";
  return (
    <div className="mt-1.5 flex min-w-0 items-center gap-2 px-2 text-xs" data-testid="folder-bar">
      <div className="relative" ref={root}>
        <button type="button" disabled={running} onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} aria-label="Working folder" data-testid="folder-button"
          title={running ? "Wait for the answer to change the folder" : workspace ? `Working in ${workspace.path}. Click to choose another folder` : "Choose a folder"}
          className="flex cursor-pointer items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-1 hover:border-accent hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-60">
          {workspace?.folder ? <Folder size={13} className="text-accent" /> : <FolderX size={13} className="text-muted" />}
          <span className="max-w-[16rem] truncate font-medium" data-testid="folder-name">{folderLabel(workspace)}</span><ChevronDown size={12} className="text-muted" />
        </button>
        {open && (
          <div role="menu" className="absolute bottom-full left-0 z-20 mb-1 w-80 rounded-lg border border-border bg-surface p-1 shadow-xl" data-testid="folder-menu">
            <div className="px-2 pb-1 pt-1.5 text-[11px] font-medium uppercase tracking-wide text-muted">Work in a folder</div>
            <div className="max-h-56 overflow-auto">
              {projects.map((p) => (
                <button key={p.id} role="menuitem" type="button" disabled={p.exists === false} className={item} onClick={pick({ project_id: p.id })} title={p.path} data-testid="folder-option">
                  <Folder size={13} className="shrink-0 text-accent" />
                  <span className="min-w-0 flex-1"><span className="block truncate font-medium">{p.name}</span><span className="block truncate font-mono text-[10px] text-muted">{p.exists === false ? "folder not found" : tidyPath(p.path, settings?.home)}</span></span>
                  {workspace?.project_id === p.id && <Check size={13} className="shrink-0 text-ok" />}
                </button>))}
              {!projects.length && <div className="px-2 py-2 text-muted">No folders yet. Choose one below.</div>}
            </div>
            <div className="my-1 border-t border-border" />
            <button role="menuitem" type="button" className={item} onClick={() => void choose()} data-testid="folder-choose"><FolderOpen size={13} className="shrink-0 text-accent" />Choose a folder…</button>
            <button role="menuitem" type="button" className={cn(item)} onClick={pick({})} data-testid="folder-none"
              title="Files are saved in a folder of this conversation's own, inside Zeus-Agent's data folder">
              <FolderX size={13} className="shrink-0 text-muted" /><span className="min-w-0 flex-1">No folder<span className="block text-[10px] text-muted">save files in a folder of its own</span></span>
              {workspace && !workspace.folder && <Check size={13} className="shrink-0 text-ok" />}
            </button>
          </div>)}
      </div>
      {note && <span className="min-w-0 truncate text-muted" title={workspace?.path} data-testid="folder-note">{note}</span>}
    </div>
  );
}
