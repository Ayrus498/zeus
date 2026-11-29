import { useEffect, useState } from "react";
import { FolderOpen, FolderPlus, MessageSquare, RotateCcw, Workflow, Zap } from "lucide-react";
import { useApp } from "../../stores/app";
import { api } from "../../services/api";
import { NewProjectDialog } from "../projects/ProjectsSidebar";
import { cn } from "../../lib/utils";
import { displayTitle, nounFor, pickResume } from "../../lib/words";
import type { SavedState, Session } from "../../services/types";

/** "/home/me/code/app" -> "~/code/app" when it sits under the user's home folder. */
export const tidyPath = (path: string, home?: string) => (home && path.startsWith(home + "/") ? "~" + path.slice(home.length) : path);
const when = (t: number) => new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

/** Shown when Zeus-Agent opens, like the start page of a code editor. With history, the first tile picks up where you left off (the conversation that was open when
 *  Zeus-Agent was closed); otherwise it starts a new chat. A conversation with no folder is a "chat", one inside a folder is a "session". */
export function WelcomeScreen() {
  const { projects, projectsReady, settings, backendUp, selectProject, setChatSetup, addProjectFromPicker, openConversation, setView } = useApp();
  const [creating, setCreating] = useState(false);
  const [history, setHistory] = useState<{ saved: SavedState | null; recent: Session[] } | null>(null);
  useEffect(() => {                                                       // what was open last time, and what the history holds
    if (!backendUp || !projectsReady) return;
    let live = true;
    Promise.all([api.savedState().catch(() => null), api.recentSessions().catch(() => [] as Session[])]).then(([saved, recent]) => live && setHistory({ saved, recent }));
    return () => { live = false; };
  }, [backendUp, projectsReady]);
  const resume = history ? pickResume(history.saved, history.recent, projects) : null;
  const rNoun = nounFor(resume?.folder ? {} : null);
  const folderIds = new Set(projects.map((p) => p.id));
  const chats = (history?.recent ?? []).filter((s) => !folderIds.has(s.project_id)).slice(0, 5);   // the no-folder chats (a folder's sessions are reached through the folder)
  const newChat = () => setChatSetup({ projectId: null });                // no folder needed: files go to a folder of the chat's own, until you choose one
  const tile = "group flex aspect-square cursor-pointer flex-col items-center justify-center gap-2.5 rounded-xl border border-border bg-surface p-2 text-center shadow-md transition-all hover:-translate-y-0.5 hover:border-accent hover:bg-surface-2 hover:shadow-lg disabled:translate-y-0 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-border disabled:hover:bg-surface";
  const label = "text-sm font-semibold";
  const primary = cn(tile, "border-2 border-dashed border-accent bg-accent/10 hover:bg-accent/20");
  const empty = backendUp && projectsReady && history !== null && !projects.length && !chats.length;
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-8 overflow-auto px-6 py-10" data-testid="welcome">
      <div className="flex flex-col items-center gap-2 text-center">
        <Zap className="text-accent" size={56} fill="currentColor" />
        <h1 className="text-6xl font-bold tracking-wide">Zeus-Agent</h1>
        <p className="text-base text-muted">Local AI coding agent</p>
      </div>

      <div className="grid w-[min(620px,92vw)] grid-cols-4 gap-4">
        {resume ? (
          <button className={primary} onClick={() => void openConversation(resume.session)} disabled={!backendUp} data-testid="welcome-resume"
            title={`Continue where you left off: ${displayTitle(resume.session.title, rNoun)}${resume.folder ? ` (in ${resume.folder.name})` : ""}`}>
            <RotateCcw size={38} strokeWidth={1.6} className="text-accent" />
            <span className={label}>Resume {rNoun}</span>
            <span className="line-clamp-2 w-full break-words px-1 text-[11px] font-normal text-muted">{displayTitle(resume.session.title, rNoun)}{resume.folder ? ` · ${resume.folder.name}` : ""}</span>
          </button>
        ) : (
          <button className={primary} onClick={newChat} disabled={!backendUp} data-testid="welcome-new-chat">
            <MessageSquare size={38} strokeWidth={1.6} className="text-accent" /><span className={label}>+ New chat</span>
          </button>)}
        <button className={tile} onClick={() => void addProjectFromPicker()} disabled={!backendUp} data-testid="welcome-open-folder">
          <FolderOpen size={38} strokeWidth={1.6} className="text-accent" /><span className={label}>Open folder</span>
        </button>
        <button className={tile} onClick={() => setCreating(true)} disabled={!backendUp} data-testid="welcome-new-project">
          <FolderPlus size={38} strokeWidth={1.6} className="text-accent" /><span className={label}>New project</span>
        </button>
        <button className={tile} onClick={() => setView("orchestrator")} disabled={!backendUp} data-testid="welcome-orchestrator" title="Run a full development process: requirements, design, code, tests, with your approval at each step">
          <Workflow size={38} strokeWidth={1.6} className="text-accent" /><span className={label}>Orchestrator</span>
        </button>
      </div>

      <div className="flex max-h-72 w-[min(620px,92vw)] flex-col rounded-xl border border-border bg-surface p-4 shadow-lg">
        <div className="mx-3 mb-1 flex items-center justify-between text-[11px] font-medium uppercase tracking-wide text-muted">
          <span>Recent</span>
          {resume && <button className="cursor-pointer normal-case tracking-normal text-accent hover:underline" onClick={newChat} disabled={!backendUp} data-testid="welcome-start-new">Start a new chat</button>}
        </div>
        {(!backendUp || !projectsReady || history === null) && <p className="px-3 py-1 text-sm text-muted">Starting the backend…</p>}
        {empty && <p className="px-3 py-1 text-sm text-muted" data-testid="welcome-empty">Nothing recent yet. Start a new chat, open a folder or create a new project to begin.</p>}
        <div className="min-h-0 flex-1 overflow-auto">
          {chats.length > 0 && <div className="mx-3 mb-0.5 mt-1 text-[10px] font-medium uppercase tracking-wide text-muted">Chats</div>}
          <ul>
            {chats.map((s) => (
              <li key={s.id}>
                <button onClick={() => void openConversation(s)} title={s.model ?? ""} data-testid="recent-chat"
                  className="flex w-full cursor-pointer items-baseline gap-3 rounded-lg px-3 py-2 text-left hover:bg-surface-2">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-accent">{displayTitle(s.title, "chat")}</span>
                  <span className="shrink-0 text-xs text-muted">{when(s.updated)}</span>
                </button>
              </li>))}
          </ul>
          {projects.length > 0 && <div className="mx-3 mb-0.5 mt-1 text-[10px] font-medium uppercase tracking-wide text-muted">Projects</div>}
          <ul>
            {projects.slice(0, 8).map((p) => (
              <li key={p.id}>
                <button disabled={p.exists === false} onClick={() => void selectProject(p.id)} title={p.path} data-testid="recent-project"
                  className={cn("flex w-full cursor-pointer items-baseline gap-3 rounded-lg px-3 py-2 text-left hover:bg-surface-2", p.exists === false && "cursor-not-allowed opacity-50")}>
                  <span className="shrink-0 text-sm font-medium text-accent">{p.name}</span>
                  <span className="min-w-0 truncate font-mono text-xs text-muted">{p.exists === false ? "folder not found" : tidyPath(p.path, settings?.home)}</span>
                </button>
              </li>))}
          </ul>
        </div>
      </div>
      <NewProjectDialog open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
