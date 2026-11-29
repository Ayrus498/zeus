import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, KanbanSquare, LayoutDashboard, MessagesSquare, Workflow } from "lucide-react";
import { Button } from "../../components/ui/button";
import { ConfirmDialog, type ConfirmRequest } from "../../components/ui/confirm";
import { NewOrchProjectDialog } from "./NewOrchProjectDialog";
import { Resizer, usePaneWidth, useWindowWidth } from "../../components/ui/resizer";
import { cn } from "../../lib/utils";
import { api, orchApi } from "../../services/api";
import { Socket } from "../../services/socket";
import { setWindowTitle } from "../../lib/windowTitle";
import { useApp } from "../../stores/app";
import type { OrchDocFile, OrchListing, OrchDocument, OrchRunDetail, OrchRunSummary, OrchView, PermissionRequest } from "../../services/types";
import { addToFeed, ORCHESTRATOR_TITLE, pendingOf, type FeedLine } from "./feed";
import { OrchPrompt, type PromptMode } from "./OrchPrompt";
import { OrchSidebar } from "./OrchSidebar";
import { RightPane, type PaneTab } from "./RightPane";
import { StageCard } from "./StageCard";
import { NameDialog, type NameRequest } from "../file-explorer/NameDialog";
import type { PendingMap } from "./OrchSidebar";
import { Board } from "./Board";
import { Studio } from "./Studio";
import { waiting } from "./board";

const LEFT_MIN = 200, RIGHT_MIN = 320, CENTER_MIN = 380;                                       // the panes can be dragged wider, never so wide that the middle gets unusable
const LAYOUT_KEY = "zeus.orch.layout";

/** Zeus-Agentic Orchestrator: a project's staged development pipeline, laid out like a chat session. The left column has the projects and the pipeline runs, the middle is
 *  the pipeline as a conversation (one card per stage, the prompt box under it), and the right pane has the stage's document, the run's timeline, the analyzer report, the
 *  live usage (GPU and VRAM) and the settings. State and logs live in <project>/.zeus/orchestrator/, the documents in <project>/docs/. */
export function OrchestratorView() {
  const { models, toast, refreshModels } = useApp();
  const [creating, setCreating] = useState(false);
  const [listing, setListing] = useState<OrchListing>({ workspace: null, workspaces: [], projects: [], candidates: [] });   // the workspace folders, the Orchestrator projects (with their pipelines), the normal projects that could join
  const [pl, setPl] = useState("main");                                                       // the pipeline of the project that is open
  const [page, setPage] = useState<"pipeline" | "studio">("pipeline");                          // one pipeline, or the studio over all of them
  const oa = useMemo(() => orchApi(pl), [pl]);
  const real = listing.projects;
  const [pid, setPid] = useState<number | null>(null);
  const [view, setView2] = useState<OrchView | null>(null);
  const [sel, setSel] = useState(1);
  const [tab, setTab] = useState<PaneTab>("document");
  const [doc, setDoc] = useState<OrchDocument | null>(null);
  const [files, setFiles] = useState<OrchDocFile[]>([]);                                       // the documents that exist in docs/
  const [docName, setDocName] = useState<string | null>(null);                                  // a document picked in the list that is not the selected stage's
  const [fileText, setFileText] = useState("");
  const [fileLoading, setFileLoading] = useState(false);
  const [draft, setDraft] = useState("");
  const [excerpts, setExcerpts] = useState<Record<number, string>>({});
  const [runs, setRuns] = useState<OrchRunSummary[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [detail, setDetail] = useState<OrchRunDetail | null>(null);
  const [exported, setExported] = useState(false);
  const [feed, setFeed] = useState<FeedLine[]>([]);
  const [asks, setAsks] = useState<PermissionRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const sock = useRef<Socket | null>(null);
  const ids = useRef(0);
  const [layout, setLayout] = useState<"pipeline" | "board">(() => { try { return localStorage.getItem(LAYOUT_KEY) === "board" ? "board" : "pipeline"; } catch { return "pipeline"; } });
  const chooseLayout = (l: "pipeline" | "board") => { setLayout(l); try { localStorage.setItem(LAYOUT_KEY, l); } catch { /* storage unavailable */ } };
  const [pendingMap, setPendingMap] = useState<PendingMap>({});
  const [naming, setNaming] = useState<NameRequest | null>(null);
  const [leftW, setLeftW] = usePaneWidth("orch-left", LEFT_MIN);
  const [rightW, setRightW] = usePaneWidth("orch-right", 440);
  const winW = useWindowWidth();
  const leftMax = Math.max(LEFT_MIN, winW - rightW - CENTER_MIN), rightMax = Math.max(RIGHT_MIN, winW - leftW - CENTER_MIN);
  const left = Math.min(Math.max(leftW, LEFT_MIN), leftMax), right = Math.min(Math.max(rightW, RIGHT_MIN), rightMax);
  useEffect(() => {                                                                           // which projects have documents waiting for approval (the yellow exclamation mark)
    let stop = false;
    const pull = () => api.orchPending().then((p) => { if (!stop) setPendingMap(p.projects); }).catch(() => undefined);
    void pull();
    const t = setInterval(pull, 4000);
    return () => { stop = true; clearInterval(t); };
  }, []);

  useEffect(() => { void setWindowTitle(ORCHESTRATOR_TITLE); return () => { void setWindowTitle("Zeus-Agent"); }; }, []);        // the window heading
  useEffect(() => { void refreshModels(); }, [refreshModels]);
  const loadListing = useCallback(async () => {
    try { const l = await api.orchWorkspace(); setListing(l); void useApp.getState().refreshOrchWorkspace(); setPid((cur) => (cur !== null && l.projects.some((p) => p.id === cur) ? cur : l.projects[0]?.id ?? null)); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  }, [toast]);
  useEffect(() => { void loadListing(); }, [loadListing]);
  useEffect(() => { const proj = listing.projects.find((x) => x.id === pid); if (proj && !proj.pipelines.some((x) => x.id === pl)) setPl(proj.pipelines[0]?.id ?? "main"); }, [listing, pid, pl]);
  const load = useCallback(async () => {
    if (pid === null) return;
    try {
      const [v, r] = await Promise.all([oa.view(pid), oa.runs(pid)]);
      setView2(v); setRuns(r.runs); setRunId((cur) => cur && r.runs.some((x) => x.id === cur) ? cur : v.current_run ?? r.runs[0]?.id ?? null);
    } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  }, [pid, oa, toast]);
  useEffect(() => { setView2(null); setFeed([]); setAsks([]); setRunId(null); setDetail(null); setSel(1); void load(); }, [load]);                 // (a new project or pipeline: everything is read again)
  const stage = view?.stages[sel - 1];
  const running = !!view?.running || view?.stages.some((s) => s.status === "running") === true;

  const loadDoc = useCallback(async () => {
    if (pid === null || !stage) return;
    try { const d = await oa.doc(pid, stage.n); setDoc(d); setDraft(d.exists ? d.text : ""); } catch { setDoc(null); }
  }, [pid, oa, stage?.n, stage?.status, stage?.chars]);                    // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { void loadDoc(); }, [loadDoc]);
  useEffect(() => { setDocName(null); }, [sel, pid, pl]);                                            // choosing a stage shows its document
  const selectedDoc = docName ?? stage?.doc ?? null;
  useEffect(() => {                                                                              // a document that is not a stage's (changelog, report, notes): read-only
    if (pid === null || !docName) { setFileText(""); return; }
    let live = true;
    setFileLoading(true);
    oa.file(pid, docName).then((d) => { if (live) setFileText(d.text); }).catch(() => { if (live) setFileText(""); }).finally(() => { if (live) setFileLoading(false); });
    return () => { live = false; };
  }, [pid, oa, docName, files.find((f) => f.name === docName)?.modified]);                          // eslint-disable-line react-hooks/exhaustive-deps
  const pickDoc = (name: string) => { const f = files.find((x) => x.name === name); if (f?.stage) { setSel(f.stage); setDocName(null); } else setDocName(name); };
  const sig = view?.stages.map((s) => `${s.n}${s.status}${s.chars}`).join(",") ?? "";
  useEffect(() => {                                                    // the first lines of each finished document, for the cards
    if (pid === null || !view) return;
    let live = true;
    void Promise.all(view.stages.filter((s) => s.exists && (s.status === "review" || s.status === "approved")).map((s) => oa.doc(pid, s.n).then((d) => [s.n, d.text.split("\n").filter((l) => l.trim()).slice(0, 6).join("\n")] as const).catch(() => [s.n, ""] as const)))
      .then((rows) => { if (live) setExcerpts(Object.fromEntries(rows)); });
    return () => { live = false; };
  }, [pid, oa, sig]);                                                  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (pid !== null) void oa.files(pid).then((r) => setFiles(r.files)).catch(() => setFiles([])); else setFiles([]); }, [pid, oa, sig, exported]);
  const loadDetail = useCallback(async () => {
    if (pid === null || !runId) { setDetail(null); return; }
    try { setDetail(await oa.runDetail(pid, runId)); } catch { setDetail(null); }
  }, [pid, oa, runId]);
  useEffect(() => { setExported(false); void loadDetail(); }, [loadDetail, sig]);

  const sid = view?.session_id ?? null;                                // live activity and permission questions come over the Orchestrator conversation's socket
  useEffect(() => {
    if (!sid) return;
    const s = new Socket(`/ws/sessions/${sid}`, (ev) => {
      if (ev.type === "state") { setAsks(ev.pending ?? []); return; }
      setFeed((f) => addToFeed(f, ev, () => ++ids.current));
      setAsks((a) => pendingOf(a, ev));
      if (ev.type === "run_end" || ev.type === "orchestrator") { void load(); void loadDetail(); }
    });
    sock.current = s;
    return () => { s.close(); sock.current = null; };
  }, [sid, load, loadDetail]);
  useEffect(() => { if (!running) return; const t = setInterval(() => { void load(); void loadDetail(); }, 2000); return () => clearInterval(t); }, [running, load, loadDetail]);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try { await fn(); await load(); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } finally { setBusy(false); }
  };
  /** Changes to the workspace and its projects: the answer is the new listing, and a project just made or added is selected. */
  const apply = async (fn: () => Promise<OrchListing & { project?: { id: number } }>) => {
    try { const l = await fn(); setListing(l); void useApp.getState().refreshOrchWorkspace(); if (l.project) setPid(l.project.id); else setPid((cur) => (cur !== null && l.projects.some((p) => p.id === cur) ? cur : l.projects[0]?.id ?? null)); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  };
  const addWorkspace = async () => { try { const { path } = await api.pickFolder(); if (path) await apply(() => api.orchAddWorkspace(path)); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } };
  const openFolder = async () => { try { const { path } = await api.pickFolder(); if (path) await apply(() => api.orchAddProject({ path })); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } };
  const answer = (id: string, decision: string) => { sock.current?.send({ type: "permission_response", id, decision }); setAsks((a) => a.filter((x) => x.id !== id)); };
  const setup = (b: Parameters<ReturnType<typeof orchApi>["setup"]>[1]) => act(async () => { if (pid !== null) setView2(await oa.setup(pid, b)); });
  const run = (n: number, feedback = "") => act(async () => { if (pid !== null) { setFeed([]); await oa.run(pid, n, feedback); setSel(n); } });
  const next = view?.stages.find((s) => s.status !== "approved");
  const runningN = view?.stages.find((s) => s.status === "running")?.n;
  useEffect(() => { if (runningN) setSel(runningN); }, [runningN]);                           // follow the pipeline as it moves from stage to stage
  const submit = async (mode: PromptMode, text: string) => {
    if (pid === null || !view) return;
    if (mode === "request") { await act(async () => { await oa.setup(pid, { request: text }); setFeed([]); await oa.run(pid, 1); setSel(1); }); }
    else if (mode === "feedback") { await run(stage?.n ?? next?.n ?? 1, text); }
    else { await act(async () => { const v = await oa.change(pid, text); setView2(v); const first = v.stages.find((s) => s.status === "stale"); if (first) setSel(first.n); }); }
  };
  const dirty = !docName && !!doc && draft !== (doc.exists ? doc.text : "");
  const pendingNow = { ...pendingMap, ...(pid !== null && view ? { [String(pid)]: { review: view.stages.filter((s) => s.status === "review").map((s) => s.n) } } : {}) };   // the open project: from what is on screen
  const waitingHere = view ? waiting(view.stages) : 0;

  return (
    <div className="flex min-h-0 flex-1" data-testid="orchestrator">
      <div className="shrink-0" style={{ width: left }}><OrchSidebar pending={pendingNow} workspaces={listing.workspaces} projects={real} candidates={listing.candidates} pid={pid} pl={pl} page={page} onStudio={() => setPage("studio")}
        onProject={(id, plid) => { setPid(id); setPl(plid); setPage("pipeline"); }} onAddWorkspace={() => void addWorkspace()} onRemoveWorkspace={(w) => void apply(() => api.orchRemoveWorkspace(w))}
        onOpenFolder={() => void openFolder()} onNewProject={() => setCreating(true)} onAdopt={(id) => void apply(() => api.orchAdopt(id))}
        onNewPipeline={(id) => setNaming({ title: "New pipeline", label: "A pipeline is another request in this project, with its own stages, approvals and documents (docs/<name>/). The code in src/ and tests/ is shared.", confirmLabel: "Create",
          onSubmit: async (name) => { try { const r = await api.orchCreatePipeline(id, name); await loadListing(); setPid(id); setPl(r.pipeline.id); setPage("pipeline"); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } } })}
        onDeletePipeline={(id, plid) => setConfirm({ title: "Remove this pipeline?", confirmLabel: "Remove", description: "Its state and run logs are forgotten. Its documents stay in the project's docs folder.",
          onConfirm: async () => { try { await api.orchDeletePipeline(id, plid); await loadListing(); if (pl === plid) setPl("main"); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } } })}
        onRelease={(id) => void apply(async () => { const l = await api.orchRelease(id); toast("Moved back to the normal projects.", "success"); return l; })} runs={runs} runId={runId}
        onRun={(id) => { setRunId(id); setTab("timeline"); setPage("pipeline"); }} busy={busy || running}
        onNewRun={() => setConfirm({ title: "Start a new pipeline run?", confirmLabel: "Start over", description: "Every stage of this pipeline goes back to not started and needs approving again. The documents stay on disk until each stage writes them again, and the old runs stay in the list.",
          onConfirm: () => act(async () => { if (pid !== null) setView2(await oa.reset(pid, 1)); setSel(1); }) })} /></div>
      <Resizer side="left" label="Resize left pane" width={left} min={LEFT_MIN} max={leftMax} onChange={setLeftW} />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2">
          <Workflow size={20} className="text-accent" />
          <div className="min-w-0"><h1 className="text-base font-semibold" data-testid="orch-title">{ORCHESTRATOR_TITLE}</h1>
            <div className="truncate text-[11px] text-muted" data-testid="orch-project-line">{page === "studio" ? "Studio · every pipeline in every workspace" : view ? `${view.project.name} · ${view.pipeline.name} · ${view.project.path}` : "Choose a project"}</div></div>
          <div className="ml-auto flex rounded-md border border-border p-0.5" role="tablist" aria-label="Page">
            {([["studio", "Studio", LayoutDashboard], ["pipeline", "Pipeline", Workflow]] as const).map(([id, label, Icon]) => (
              <button key={id} role="tab" aria-selected={page === id} data-testid={`orch-page-${id}`} onClick={() => setPage(id)}
                className={cn("flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-xs", page === id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}><Icon size={13} />{label}</button>))}</div>
          {page === "pipeline" && view && <label className="flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs" data-testid="orch-auto-label"
            title="On: every finished stage is approved automatically and the next one starts, until the last stage or a failure. Off: each document waits for your approval (approving starts the next stage).">
            <input type="checkbox" checked={view.auto_proceed} onChange={(e) => { const on = e.target.checked; setView2((v) => (v ? { ...v, auto_proceed: on } : v)); void setup({ auto_proceed: on }); }} data-testid="orch-auto" aria-label="Auto proceed" />Auto proceed</label>}
          {page === "pipeline" && view && waitingHere > 0 && <span className="flex items-center gap-1 rounded-md bg-warn/15 px-2 py-1 text-xs text-warn" data-testid="orch-waiting"><CircleAlert size={13} />{waitingHere === 1 ? "1 approval needed" : `${waitingHere} approvals needed`}</span>}
          {page === "pipeline" && view && <div className="flex rounded-md border border-border p-0.5" role="tablist" aria-label="Layout">
            {([["pipeline", "Pipeline", MessagesSquare], ["board", "Board", KanbanSquare]] as const).map(([id, label, Icon]) => (
              <button key={id} role="tab" aria-selected={layout === id} data-testid={`orch-layout-${id}`} onClick={() => chooseLayout(id)}
                className={cn("flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-xs", layout === id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}><Icon size={13} />{label}</button>))}</div>}
          {page === "pipeline" && view && next && <span className="rounded-md bg-surface-2 px-2 py-1 text-xs text-muted" data-testid="orch-next">Next: {next.n}. {next.name}</span>}
          {page === "pipeline" && view && !next && <span className="rounded-md bg-ok/15 px-2 py-1 text-xs text-ok" data-testid="orch-next">Every stage is approved</span>}
        </header>
        {page === "studio" ? <Studio onOpen={(id, plid, stage) => { setPid(id); setPl(plid); setPage("pipeline"); if (stage) setSel(stage); }} /> : layout === "board" && view ? <div className="min-h-0 flex-1 overflow-hidden" data-testid="orch-stream">
          <Board stages={view.stages} selected={sel} busy={busy} running={running} onSelect={(n) => { setSel(n); setTab("document"); }} onRun={(n) => { setSel(n); void run(n); }}
            onApprove={(n) => void act(async () => { if (pid !== null) await oa.approve(pid, n); })} onRefuse={(why) => toast(why, "error")} /></div> :
        <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-3" data-testid="orch-stream">
          {pid === null && <p className="text-sm text-muted" data-testid="orch-nothing">{listing.workspaces.length ? "Create an Orchestrator project, or add a normal project from the workspace, on the left." : "Choose the workspace folder on the left. Orchestrator projects live inside it."}</p>}
          {pid !== null && !view && <p className="text-sm text-muted">Loading…</p>}
          {view && !view.request && <div className="rounded-xl border border-dashed border-accent bg-accent/5 p-4 text-sm" data-testid="orch-intro">
            <div className="mb-1 font-medium">Describe what to build</div>
            <p className="text-xs text-muted">Seven stages turn it into software, each one writing a document in <span className="font-mono">docs/</span>. Approving a document starts the next stage; tick <b className="font-medium">Auto proceed</b> to skip the waiting and let the stages follow each other: requirements, system design, architecture, detailed design, implementation, testing and verification. Type it in the box below.</p></div>}
          {view && view.request && <div className="ml-auto max-w-[85%] rounded-2xl bg-surface-2 px-4 py-2 text-sm" data-testid="orch-request-bubble">{view.request}</div>}
          {view?.stages.map((s) => <StageCard key={s.n} stage={s} selected={sel === s.n} busy={busy} running={running} feed={s.status === "running" ? feed : []} excerpt={excerpts[s.n] ?? ""}
            onSelect={() => { setSel(s.n); setTab("document"); }} onRun={() => { setSel(s.n); void run(s.n); }} onApprove={() => void act(async () => { if (pid !== null) await oa.approve(pid, s.n); })}
            onEdit={() => { setSel(s.n); setTab("document"); }} />)}
          {asks.map((a) => (
            <div key={a.id} className="rounded-lg border border-warn/50 bg-surface p-3 text-sm" role="alertdialog" data-testid="orch-ask">
              <div className="font-medium">Permission needed: {a.action}</div><div className="mt-1 break-all font-mono text-xs text-muted">{a.target}</div>
              <div className="mt-2 flex gap-2"><Button variant="outline" size="sm" onClick={() => answer(a.id, "reject")}>Reject</Button><Button size="sm" onClick={() => answer(a.id, "once")} data-testid="orch-ask-once">Approve once</Button>
                <Button variant="secondary" size="sm" onClick={() => answer(a.id, "session")}>Approve for this session</Button></div>
            </div>))}
        </div>}
        {page === "pipeline" && <OrchPrompt request={view?.request ?? ""} disabled={pid === null || !view || running} busy={busy} onSubmit={submit} />}
      </main>
      {page === "pipeline" && view && stage && <Resizer side="right" label="Resize right pane" width={right} min={RIGHT_MIN} max={rightMax} onChange={setRightW} />}
      {page === "pipeline" && view && stage && <RightPane width={right} tab={tab} setTab={setTab} files={files} selectedDoc={selectedDoc} onPickDoc={pickDoc} docView={files.find((f) => f.name === selectedDoc) ?? null} docText={fileText} docLoading={fileLoading}
        stageStatus={Object.fromEntries(view.stages.map((s) => [s.n, s.status]))} draft={draft} setDraft={setDraft} running={running} dirty={dirty}
        onSave={() => void act(async () => { if (pid !== null) setView2(await oa.saveDoc(pid, stage.n, draft)); })} detail={detail} report={detail?.report ?? null} view={view} models={models} onSetup={(b) => void setup(b)}
        exported={exported} onExport={() => void act(async () => { if (pid !== null && runId) { await oa.exportReport(pid, runId); setExported(true); } })} />}
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
      <NewOrchProjectDialog open={creating} workspaces={listing.workspaces} onClose={() => setCreating(false)} onCreate={async (name, workspace) => { const l = await api.orchAddProject({ name, workspace }); setListing(l); setPid(l.project.id); setPl("main"); setPage("pipeline"); void useApp.getState().refreshOrchWorkspace(); }} />
      <NameDialog request={naming} onClose={() => setNaming(null)} />
    </div>
  );
}
