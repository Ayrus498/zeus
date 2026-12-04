import { useState } from "react";
import { ChevronDown, ChevronRight, CircleAlert, Sparkles, Trash2, FolderOpen, FolderPlus, GitBranch, LayoutDashboard, MessageSquare, Workflow, X, Zap } from "lucide-react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useApp } from "../../stores/app";
import { SettingsMenu } from "../models/SettingsMenu";
import { ViewSwitch } from "../projects/ViewSwitch";
import type { OrchListing, OrchProjectRow, OrchRunSummary } from "../../services/types";

const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
export type PendingMap = Record<string, { review: number[]; permissions?: number; pipelines?: Record<string, { review: number[]; permissions?: number }> }>;
const need = (e?: { review: number[]; permissions?: number }) => (e?.review.length ?? 0) + (e?.permissions ?? 0);      // documents to approve + permission questions to answer

/** The left column, laid out like the chat's: the app name (back to the start page), the studio, the Orchestrator projects with their pipelines, and the runs of the open pipeline. */
export function OrchSidebar({ skills, projects, candidates, pid, pl, page, onStudio, onPipeline, onProject, onOpenFolder, onNewProject, onDeletePipeline, onAdopt, onRelease, onDeleteProject, runs, runId, onRun, pending }: {
  skills: React.ReactNode; projects: OrchProjectRow[]; candidates: OrchListing["candidates"]; pid: number | null; pl: string; page: "pipeline" | "studio"; onStudio(): void; onPipeline(): void; onProject(id: number, pipeline: string): void;
  onOpenFolder(): void; onNewProject(): void; onDeletePipeline(id: number, pipeline: string): void;
  onAdopt(id: number): void; onRelease(id: number): void; onDeleteProject(id: number, name: string): void; runs: OrchRunSummary[]; runId: string | null; onRun(id: string): void; pending: PendingMap;
}) {
  const [skillsOpen, setSkillsOpen] = useState(false);
  const ollama = useApp((s) => s.ollama);
  const setView = useApp((s) => s.setView);
  const icon = "cursor-pointer rounded p-1 hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-40";
  const totalWaiting = projects.reduce((a, p) => a + need(pending[String(p.id)]), 0);          // documents waiting for approval, in all projects
  const badge = (n: number, label: string) => n > 0 && <span className="shrink-0 text-warn" data-testid="orch-pending-badge" role="img" aria-label={label} title={label}><CircleAlert size={16} strokeWidth={2.4} /></span>;
  return (
    <aside className="flex h-full w-full flex-col overflow-hidden border-r border-border bg-surface" data-testid="orch-sidebar">
      <div className="flex items-center gap-2 px-4 pb-2 pt-3"><Zap className="text-accent" size={20} fill="currentColor" />
        <div><button className="cursor-pointer text-sm font-semibold tracking-wide hover:text-accent" title="Start page" data-testid="orch-back" onClick={() => setView("welcome")}>Zeus-Agent</button>
          <div className="flex items-center gap-1 text-[11px] text-muted"><span className={cn("h-1.5 w-1.5 rounded-full", ollama?.connected ? "bg-ok" : "bg-danger")} />{ollama?.connected ? "Ollama connected" : "Ollama offline"}</div></div></div>
      <div className="flex min-h-0 flex-1 flex-col overflow-auto border-t border-border pt-2">
      <div className="space-y-1 px-3 pb-2">
        <Button className="w-full" variant={page === "studio" ? "default" : "secondary"} onClick={onStudio} data-testid="orch-studio-button"><LayoutDashboard size={14} />Studio{totalWaiting > 0 && <span className="ml-1 flex items-center gap-0.5 rounded-full bg-warn/20 px-1.5 text-[11px] text-warn" data-testid="orch-studio-badge" title={`${totalWaiting} approval(s) wait for you`}><CircleAlert size={12} strokeWidth={2.4} />{totalWaiting}</span>}</Button>
        <Button className="w-full" variant={page === "pipeline" ? "default" : "secondary"} onClick={onPipeline} data-testid="orch-page-pipeline"><Workflow size={14} />Pipeline</Button>
      </div>

      <div className="flex items-center justify-between px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Orchestrator projects
        <span className="flex gap-0.5"><button title="Open a folder from anywhere as an Orchestrator project" aria-label="Open folder" data-testid="orch-open-folder" className={icon} onClick={onOpenFolder}><FolderOpen size={14} /></button>
          <button title="Create a new project folder in a location you choose" aria-label="New project" data-testid="orch-new-project" className={icon} onClick={onNewProject}><FolderPlus size={14} /></button></span></div>
      <div className="px-2 py-1" data-testid="orch-projects">
        {!projects.length && <p className="px-2 py-1 text-xs text-muted" data-testid="orch-empty">No Orchestrator projects yet. Open a folder or create a new project with the buttons above.</p>}
        <div className="mb-1">
            {projects.map((p) => {
              const pp = pending[String(p.id)];
              const open = p.id === pid;
              return (
                <div key={p.id} data-testid="orch-project-group">
                  <div className={cn("group flex items-center gap-1 rounded-md px-2 py-1.5", open ? "bg-surface-2" : "hover:bg-surface-2/60")}>
                    <button onClick={() => onProject(p.id, open ? pl : p.pipelines[0]?.id ?? "main")} title={p.path} data-testid="orch-project" data-active={open} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left text-sm">
                      <Workflow size={14} className="shrink-0 text-accent" /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{p.name}</span><span className="block truncate font-mono text-[10px] text-muted">{p.path}</span></span>
                      {badge(need(pp), `${need(pp)} approval(s) wait for you (documents to approve, permission questions to answer)`)}
                    </button>
                    <button className="hidden shrink-0 cursor-pointer rounded p-1 text-muted hover:text-accent group-hover:block" title="Move back to the normal (chat) projects" aria-label={`Move ${p.name} back to the normal projects`} data-testid="orch-release" onClick={() => onRelease(p.id)}><MessageSquare size={13} /></button>
                    <button className="hidden shrink-0 cursor-pointer rounded p-1 text-muted hover:text-danger focus-visible:block group-hover:block" title="Delete this project" aria-label={`Delete the project ${p.name}`} data-testid="orch-delete-project" onClick={() => onDeleteProject(p.id, p.name)}><Trash2 size={13} /></button>
                  </div>
                  {(open || p.pipelines.length > 1) && (
                    <ul className="ml-4 border-l border-border pl-1" data-testid="orch-pipelines">
                      {p.pipelines.map((x) => {
                        const rv = need(pp?.pipelines?.[x.id]);
                        return (
                          <li key={x.id} className="group/pl flex items-center gap-1">
                            <button onClick={() => onProject(p.id, x.id)} data-testid="orch-pipeline" data-pipeline={x.id} data-active={open && x.id === pl && page === "pipeline"} title={x.name}
                              className={cn("flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs", open && x.id === pl ? "bg-accent/15 text-accent" : "hover:bg-surface-2")}>
                              <GitBranch size={12} className="shrink-0" /><span className="min-w-0 flex-1 truncate">{x.name}</span>{x.parent && <span className="shrink-0 rounded bg-surface-2 px-1 text-[9px] text-muted" title={`A child of ${x.parent}, started by the Orchestrator`} data-testid="orch-child-tag">child</span>}{badge(rv, `${rv} approval(s) wait for you (documents to approve, permission questions to answer)`)}</button>
                            {x.id !== "main" && <button className="hidden shrink-0 cursor-pointer rounded p-0.5 text-muted hover:text-danger group-hover/pl:block" title="Remove this pipeline (its documents stay in docs/)" aria-label={`Remove pipeline ${x.name}`} data-testid="orch-delete-pipeline" onClick={() => onDeletePipeline(p.id, x.id)}><X size={11} /></button>}
                          </li>);
                      })}
                    </ul>)}
                </div>);
            })}
        </div>
      </div>

      {candidates.length > 0 && <>
        <div className="px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted" title="Normal projects: any of them can move to the Orchestrator">Normal projects</div>
        <div className="max-h-32 overflow-auto px-2 py-1" data-testid="orch-candidates">
          {candidates.map((p) => (
            <div key={p.id} className="flex items-center gap-1 rounded-md px-2 py-1 hover:bg-surface-2/60">
              <MessageSquare size={13} className="shrink-0 text-muted" /><span className="min-w-0 flex-1 truncate text-xs" title={p.path}>{p.name}</span>
              <button className="shrink-0 cursor-pointer rounded-md border border-border px-1.5 py-0.5 text-[11px] hover:border-accent hover:text-accent" data-testid="orch-adopt" aria-label={`Make ${p.name} an Orchestrator project`} onClick={() => onAdopt(p.id)}>Use in Orchestrator</button>
            </div>))}
        </div></>}

      <div className="px-2 pt-2" data-testid="orch-skills-section" data-open={skillsOpen}>
        <button type="button" onClick={() => setSkillsOpen((o) => !o)} aria-expanded={skillsOpen} data-testid="orch-skills-toggle" title="The skills the phases use: which ones, and the ones you add"
          className="flex w-full cursor-pointer items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium uppercase tracking-wide text-muted hover:bg-surface-2/60">
          {skillsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}<Sparkles size={12} />Skills</button>
        {skillsOpen && <div className="mt-1 h-80 overflow-hidden rounded-md border border-border" data-testid="orch-skills-tab">{skills}</div>}
      </div>

      <div className="px-4 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Runs</div>
      <div className="min-h-16 flex-1 px-2 py-1" data-testid="orch-runs">
        {!runs.length && <p className="px-2 py-1 text-xs text-muted">No runs yet.</p>}
        {runs.map((r) => (
          <button key={r.id} onClick={() => onRun(r.id)} data-testid="orch-run-item" data-active={r.id === runId}
            className={cn("block w-full cursor-pointer rounded-md px-2 py-1.5 text-left text-sm", r.id === runId ? "bg-surface-2" : "hover:bg-surface-2/60")}>
            <span className="block truncate">{r.label || "pipeline run"}</span><span className="block text-[10px] text-muted">{when(r.started)} · {r.events} events</span></button>))}
      </div>
      </div>
      <ViewSwitch to="chat" />
      <SettingsMenu />
    </aside>
  );
}
