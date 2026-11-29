import { CircleAlert, FolderCog, FolderOpen, FolderPlus, GitBranch, LayoutDashboard, MessageSquare, Plus, Workflow, X, Zap } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useApp } from "../../stores/app";
import type { OrchListing, OrchProjectRow, OrchRunSummary } from "../../services/types";

const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
export type PendingMap = Record<string, { review: number[]; pipelines?: Record<string, { review: number[] }> }>;

/** The left column, laid out like the chat's: the app name (back to the start page), the studio, the workspace folders, the Orchestrator projects with their pipelines, and the runs of the open pipeline. */
export function OrchSidebar({ workspaces, projects, candidates, pid, pl, page, onStudio, onProject, onAddWorkspace, onRemoveWorkspace, onOpenFolder, onNewProject, onNewPipeline, onDeletePipeline, onAdopt, onRelease, runs, runId, onRun, onNewRun, busy, pending }: {
  workspaces: string[]; projects: OrchProjectRow[]; candidates: OrchListing["candidates"]; pid: number | null; pl: string; page: "pipeline" | "studio"; onStudio(): void; onProject(id: number, pipeline: string): void;
  onAddWorkspace(): void; onRemoveWorkspace(path: string): void; onOpenFolder(): void; onNewProject(): void; onNewPipeline(id: number): void; onDeletePipeline(id: number, pipeline: string): void;
  onAdopt(id: number): void; onRelease(id: number): void; runs: OrchRunSummary[]; runId: string | null; onRun(id: string): void; onNewRun(): void; busy: boolean; pending: PendingMap;
}) {
  const ollama = useApp((s) => s.ollama);
  const setView = useApp((s) => s.setView);
  const icon = "cursor-pointer rounded p-1 hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-40";
  const has = workspaces.length > 0;
  const groups = [...workspaces.map((w) => ({ w: w as string | null, items: projects.filter((p) => p.workspace === w) })), { w: null as string | null, items: projects.filter((p) => !p.workspace) }].filter((g) => g.items.length || g.w);
  const waitingIn = (items: OrchProjectRow[]) => items.reduce((a, p) => a + (pending[String(p.id)]?.review.length ?? 0), 0);          // documents waiting for approval in these projects
  const totalWaiting = waitingIn(projects);
  const badge = (n: number, label: string) => n > 0 && <span className="shrink-0 text-warn" data-testid="orch-pending-badge" role="img" aria-label={label} title={label}><CircleAlert size={16} strokeWidth={2.4} /></span>;
  return (
    <aside className="flex h-full w-full flex-col overflow-auto border-r border-border bg-surface" data-testid="orch-sidebar">
      <div className="flex items-center gap-2 px-4 pb-2 pt-3"><Zap className="text-accent" size={20} fill="currentColor" />
        <div><button className="cursor-pointer text-sm font-semibold tracking-wide hover:text-accent" title="Start page" data-testid="orch-back" onClick={() => setView("welcome")}>Zeus-Agent</button>
          <div className="flex items-center gap-1 text-[11px] text-muted"><span className={cn("h-1.5 w-1.5 rounded-full", ollama?.connected ? "bg-ok" : "bg-danger")} />{ollama?.connected ? "Ollama connected" : "Ollama offline"}</div></div></div>
      <div className="space-y-1 px-3 pb-2">
        <Button className="w-full" variant={page === "studio" ? "default" : "secondary"} onClick={onStudio} data-testid="orch-studio-button"><LayoutDashboard size={14} />Studio{totalWaiting > 0 && <span className="ml-1 flex items-center gap-0.5 rounded-full bg-warn/20 px-1.5 text-[11px] text-warn" data-testid="orch-studio-badge" title={`${totalWaiting} document(s) wait for your approval`}><CircleAlert size={12} strokeWidth={2.4} />{totalWaiting}</span>}</Button>
        <Button className="w-full" variant="outline" onClick={onNewRun} disabled={pid === null || busy} data-testid="orch-new-run"><Plus size={14} />New pipeline run</Button>
      </div>

      <div className="flex items-center justify-between px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Workspace folders
        <button className={icon} title="Add a workspace folder: a folder that holds Orchestrator projects" aria-label="Add workspace folder" data-testid="orch-add-workspace" onClick={onAddWorkspace}><FolderCog size={14} /></button></div>
      <div className="px-3 py-1" data-testid="orch-workspace">
        {!has && (
          <div className="rounded-md border border-dashed border-accent bg-accent/5 p-2 text-xs"><p className="mb-1.5 text-muted">Choose a folder that holds your Orchestrator projects. You can add several; each project and pipeline lives inside one.</p>
            <Button size="sm" className="w-full" onClick={onAddWorkspace} data-testid="orch-choose-workspace"><FolderCog size={13} />Add a workspace folder</Button></div>)}
        {workspaces.map((w) => (
          <div key={w} className="group flex items-center gap-1.5 rounded-md border border-border px-2 py-1" data-testid="orch-workspace-item"><FolderCog size={13} className="shrink-0 text-accent" />
            <span className="min-w-0 flex-1 truncate font-mono text-[11px]" title={w} data-testid="orch-workspace-path">{w}</span>
            {waitingIn(projects.filter((p) => p.workspace === w)) > 0 && <span className="shrink-0 text-warn" data-testid="orch-workspace-badge" role="img" aria-label="Approval needed in this workspace" title={`${waitingIn(projects.filter((p) => p.workspace === w))} document(s) wait for your approval in this workspace`}><CircleAlert size={14} strokeWidth={2.4} /></span>}
            <button className="hidden shrink-0 cursor-pointer rounded p-0.5 text-muted hover:text-danger group-hover:block" title="Forget this workspace folder (its projects and files are kept)" aria-label={`Forget workspace ${w}`} data-testid="orch-remove-workspace" onClick={() => onRemoveWorkspace(w)}><X size={12} /></button></div>))}
      </div>

      <div className="flex items-center justify-between px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Orchestrator projects
        <span className="flex gap-0.5"><button title="Open a folder inside a workspace as an Orchestrator project" aria-label="Open folder" data-testid="orch-open-folder" disabled={!has} className={icon} onClick={onOpenFolder}><FolderOpen size={14} /></button>
          <button title="Create a new project folder in a workspace" aria-label="New project" data-testid="orch-new-project" disabled={!has} className={icon} onClick={onNewProject}><FolderPlus size={14} /></button></span></div>
      <div className="px-2 py-1" data-testid="orch-projects">
        {!projects.length && <p className="px-2 py-1 text-xs text-muted" data-testid="orch-empty">{has ? "No Orchestrator projects yet. Create one with the buttons above, or add a normal project from below." : "Add a workspace folder first."}</p>}
        {groups.map((g) => (
          <div key={g.w ?? "outside"} className="mb-1">
            {(workspaces.length > 1 || g.w === null) && g.items.length > 0 && <div className="truncate px-2 pt-1 font-mono text-[10px] text-muted" title={g.w ?? ""}>{g.w ?? "outside every workspace"}</div>}
            {g.items.map((p) => {
              const pp = pending[String(p.id)];
              const open = p.id === pid;
              return (
                <div key={p.id} data-testid="orch-project-group">
                  <div className={cn("group flex items-center gap-1 rounded-md px-2 py-1.5", open ? "bg-surface-2" : "hover:bg-surface-2/60")}>
                    <button onClick={() => onProject(p.id, open ? pl : p.pipelines[0]?.id ?? "main")} title={p.path} data-testid="orch-project" data-active={open} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left text-sm">
                      <Workflow size={14} className="shrink-0 text-accent" /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{p.name}</span><span className="block truncate font-mono text-[10px] text-muted">{p.path}</span></span>
                      {badge(pp?.review.length ?? 0, `${pp?.review.length ?? 0} document(s) wait for your approval`)}
                    </button>
                    <button className="hidden shrink-0 cursor-pointer rounded p-1 text-muted hover:text-accent group-hover:block" title="Move back to the normal (chat) projects" aria-label={`Move ${p.name} back to the normal projects`} data-testid="orch-release" onClick={() => onRelease(p.id)}><MessageSquare size={13} /></button>
                  </div>
                  {(open || p.pipelines.length > 1) && (
                    <ul className="ml-4 border-l border-border pl-1" data-testid="orch-pipelines">
                      {p.pipelines.map((x) => {
                        const rv = pp?.pipelines?.[x.id]?.review.length ?? 0;
                        return (
                          <li key={x.id} className="group/pl flex items-center gap-1">
                            <button onClick={() => onProject(p.id, x.id)} data-testid="orch-pipeline" data-pipeline={x.id} data-active={open && x.id === pl && page === "pipeline"} title={x.name}
                              className={cn("flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs", open && x.id === pl ? "bg-accent/15 text-accent" : "hover:bg-surface-2")}>
                              <GitBranch size={12} className="shrink-0" /><span className="min-w-0 flex-1 truncate">{x.name}</span>{badge(rv, `${rv} document(s) wait for your approval`)}</button>
                            {x.id !== "main" && <button className="hidden shrink-0 cursor-pointer rounded p-0.5 text-muted hover:text-danger group-hover/pl:block" title="Remove this pipeline (its documents stay in docs/)" aria-label={`Remove pipeline ${x.name}`} data-testid="orch-delete-pipeline" onClick={() => onDeletePipeline(p.id, x.id)}><X size={11} /></button>}
                          </li>);
                      })}
                      <li><button onClick={() => onNewPipeline(p.id)} data-testid="orch-new-pipeline" className="flex w-full cursor-pointer items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs text-muted hover:bg-surface-2 hover:text-accent"><Plus size={12} />New pipeline</button></li>
                    </ul>)}
                </div>);
            })}
          </div>))}
      </div>

      {has && candidates.length > 0 && <>
        <div className="px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted" title="Normal projects that are inside a workspace folder">Normal projects in a workspace</div>
        <div className="max-h-32 overflow-auto px-2 py-1" data-testid="orch-candidates">
          {candidates.map((p) => (
            <div key={p.id} className="flex items-center gap-1 rounded-md px-2 py-1 hover:bg-surface-2/60">
              <MessageSquare size={13} className="shrink-0 text-muted" /><span className="min-w-0 flex-1 truncate text-xs" title={p.path}>{p.name}</span>
              <button className="shrink-0 cursor-pointer rounded-md border border-border px-1.5 py-0.5 text-[11px] hover:border-accent hover:text-accent" data-testid="orch-adopt" aria-label={`Make ${p.name} an Orchestrator project`} onClick={() => onAdopt(p.id)}>Use in Orchestrator</button>
            </div>))}
        </div></>}

      <div className="px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Runs</div>
      <div className="min-h-16 flex-1 px-2 py-1" data-testid="orch-runs">
        {!runs.length && <p className="px-2 py-1 text-xs text-muted">No runs yet.</p>}
        {runs.map((r) => (
          <button key={r.id} onClick={() => onRun(r.id)} data-testid="orch-run-item" data-active={r.id === runId}
            className={cn("block w-full cursor-pointer rounded-md px-2 py-1.5 text-left text-sm", r.id === runId ? "bg-surface-2" : "hover:bg-surface-2/60")}>
            <span className="block truncate">{r.label || "pipeline run"}</span><span className="block text-[10px] text-muted">{when(r.started)} · {r.events} events</span></button>))}
      </div>
    </aside>
  );
}
