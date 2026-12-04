import { Files, GitCompare, Gauge, Sparkles, SquareTerminal } from "lucide-react";
import { lazy, Suspense, useEffect } from "react";
import { ProjectsSidebar } from "../features/projects/ProjectsSidebar";
import { Timeline } from "../features/chat/Timeline";
import { PromptInput } from "../features/chat/PromptInput";
import { PermissionModeSelector } from "../features/permissions/PermissionModeSelector";
import { ModelSelector } from "../features/models/ModelSelector";
import { ModelLoadStatus } from "../features/models/ModelLoadStatus";
import { ResetDialog } from "../features/maintenance/ResetDialog";
import { MemoryDialog } from "../features/memory/MemoryDialog";
import { SettingsDialog } from "../features/models/SettingsDialog";
import { UsagePanel } from "../features/models/UsagePanel";
import { ModelsWindow } from "../features/models/ModelsWindow";
import { ToastHost } from "../features/models/ToastHost";
import { FileTree } from "../features/file-explorer/FileTree";
import { SkillsPanel } from "../features/skills/SkillsPanel";
import { ChangesPanel } from "../features/file-explorer/ChangesPanel";
// The editor (Monaco) is large: it loads only when a file or diff is first opened.
const FileViewer = lazy(() => import("../features/file-explorer/FileViewer").then((m) => ({ default: m.FileViewer })));
const OrchestratorView = lazy(() => import("../features/orchestrator/OrchestratorView").then((m) => ({ default: m.OrchestratorView })));
import { TerminalPanel } from "../features/terminal/TerminalPanel";
import { TOOLS } from "../features/tools/registry";
import { StatusBar } from "./StatusBar";
import { WelcomeScreen } from "../features/welcome/WelcomeScreen";
import { NewChatDialog } from "../features/welcome/NewChatDialog";
import { KitDialog } from "../features/agentkit/KitDialog";
import { useApp, type RightTab } from "../stores/app";
import { cn } from "../lib/utils";
import { Resizer, usePaneWidth, useWindowWidth } from "../components/ui/resizer";

const LEFT_MIN = 256;    // original sidebar width (w-64)
const RIGHT_MIN = 440;   // original right pane width
const CENTER_MIN = 420;  // always keep the conversation usable

const TABS: Array<[RightTab, string, typeof Files]> = [["files", "Files", Files], ["changes", "Changes", GitCompare], ["terminal", "Terminal", SquareTerminal], ["usage", "Usage", Gauge], ["skills", "Skills", Sparkles], ...TOOLS.map((t) => [t.id, t.label, t.icon] as [RightTab, string, typeof Files])];

export function AppLayout() {
  const { timeline, rightTab, setRightTab, openFile, changes, backendUp, ollama, project, view, session } = useApp();
  const tool = TOOLS.find((t) => t.id === rightTab);               // a tool (features/tools) owns the tab, or one of the built-in panels does
  const { overview, refreshOverview, modelsOpen, setModelsOpen } = useApp();
  const activeDownloads = overview?.downloads.filter((d) => d.status === "queued" || d.status === "running").length ?? 0;
  // Poll Ollama state while the Models window is open or a download is running, so progress and errors are always current.
  useEffect(() => {
    if (!backendUp) return;
    void refreshOverview();
    if (!modelsOpen && !activeDownloads) return;
    const t = setInterval(() => void refreshOverview(), 1500);
    return () => clearInterval(t);
  }, [backendUp, modelsOpen, activeDownloads, refreshOverview]);
  const [leftW, setLeftW] = usePaneWidth("left", LEFT_MIN);
  const [rightW, setRightW] = usePaneWidth("right", RIGHT_MIN);
  const winW = useWindowWidth();
  // Each pane may grow until the conversation would drop below CENTER_MIN; never below its original width.
  const leftMax = Math.max(LEFT_MIN, winW - rightW - CENTER_MIN);
  const rightMax = Math.max(RIGHT_MIN, winW - leftW - CENTER_MIN);
  const left = Math.min(Math.max(leftW, LEFT_MIN), leftMax);
  const right = Math.min(Math.max(rightW, RIGHT_MIN), rightMax);
  return (
    <div className="flex h-full flex-col">
      {view === "welcome" && <WelcomeScreen />}
      {view === "orchestrator" && <Suspense fallback={<div className="p-6 text-sm text-muted">Loading…</div>}><OrchestratorView /></Suspense>}
      {view === "chat" && <div className="flex min-h-0 flex-1">
        <div className="shrink-0" style={{ width: left }}><ProjectsSidebar /></div>
        <Resizer side="left" label="Resize left pane" width={left} min={LEFT_MIN} max={leftMax} onChange={setLeftW} />
        <main className="flex min-w-0 flex-1 flex-col">
          <header className="border-b border-border px-4 py-2"><div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2"><div className="flex min-w-0 flex-col"><div className="flex flex-wrap items-center gap-3"><ModelSelector />{session?.agent && <span className="rounded-md bg-accent/15 px-2 py-1 text-[11px] text-accent" data-testid="agent-chip" title="This chat started with a saved agent">agent: {session.agent}</span>}</div><ModelLoadStatus /></div><PermissionModeSelector /></div></header>
          {!backendUp && <div className="bg-danger/15 px-4 py-2 text-xs text-danger">Cannot reach the Zeus-Agent backend. Retrying…</div>}
          {backendUp && ollama && !ollama.connected && <div className="bg-warn/10 px-4 py-2 text-xs text-warn">Ollama is not reachable at {ollama.endpoint}. Start it with <span className="font-mono">ollama serve</span> or change the endpoint in Settings. <button className="cursor-pointer underline" onClick={() => setModelsOpen(true)}>Open the setup guide</button></div>}
          {backendUp && !project && <div className="px-4 py-3 text-sm text-muted">Open an existing folder or create a new project from the sidebar to get started.</div>}
          <div className="min-h-0 flex-1 overflow-auto"><Timeline items={timeline} /></div>
          <PromptInput />
        </main>
        <Resizer side="right" label="Resize right pane" width={right} min={RIGHT_MIN} max={rightMax} onChange={setRightW} />
        <section className="flex shrink-0 flex-col border-l border-border bg-background" style={{ width: right }}>
          <nav className="flex border-b border-border">
            {TABS.map(([id, label, Icon]) => (
              <button key={id} onClick={() => setRightTab(id)} className={cn("flex flex-1 cursor-pointer items-center justify-center gap-1.5 py-2 text-xs", rightTab === id ? "border-b-2 border-accent text-foreground" : "text-muted hover:text-foreground")}>
                <Icon size={13} />{label}{id === "changes" && changes.length > 0 && <span className="rounded bg-accent px-1 text-[10px] text-accent-foreground">{changes.length}</span>}</button>))}
          </nav>
          <div className={cn("min-h-0 overflow-auto", openFile && !tool?.fullHeight ? "h-[38%] shrink-0" : "flex-1")}>
            {rightTab === "files" && <FileTree />}{rightTab === "changes" && <ChangesPanel />}{rightTab === "terminal" && <TerminalPanel />}{rightTab === "usage" && <UsagePanel />}{rightTab === "skills" && <SkillsPanel />}{tool && <tool.Panel />}
          </div>
          {openFile && !tool?.fullHeight && <div className="min-h-0 flex-1"><Suspense fallback={<div className="p-3 text-xs text-muted-foreground">Loading editor…</div>}><FileViewer /></Suspense></div>}
        </section>
      </div>}
      <StatusBar /><NewChatDialog /><KitDialog /><SettingsDialog /><ModelsWindow /><MemoryDialog /><ResetDialog /><ToastHost />
    </div>
  );
}
