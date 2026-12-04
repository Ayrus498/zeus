import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, Loader2, Square, Sparkles, KanbanSquare, MessagesSquare, Workflow } from "lucide-react";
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
import { ORCHESTRATOR_TITLE, pendingOf } from "./feed";
import { OrchPrompt, type Intent } from "./OrchPrompt";
import { OrchSidebar } from "./OrchSidebar";
import { RightPane, type PaneTab } from "./RightPane";
import { StageCard } from "./StageCard";
import { PhaseRail } from "./PhaseRail";
import { NameDialog, type NameRequest } from "../file-explorer/NameDialog";
import type { PendingMap } from "./OrchSidebar";
import { Board } from "./Board";
import { Studio } from "./Studio";
import { OrchPermissions } from "./OrchPermissions";
import { SandboxChip } from "./SandboxChip";
import { PipelineChildren } from "./PipelineChildren";
import { stageTitle } from "./phaseUi";
import { LaunchButton } from "./LaunchButton";
import { launchReport } from "./debugUi";
import { Conversation } from "./Conversation";
import { SkillsPanel } from "../skills/SkillsPanel";
import { ClarifyCard } from "../permissions/ClarifyCard";
import { DeployPanel } from "./DeployPanel";
import { SkillCreator } from "../skills/SkillCreator";
import { waiting } from "./board";

const LEFT_MIN = 288, RIGHT_MIN = 320, CENTER_MIN = 560, SPLIT_MIN = 260, TALK_MIN = 300;                                       // the panes can be dragged wider, never so wide that the middle gets unusable
const LAYOUT_KEY = "zeus.orch.layout";
const kept: { pid: number | null; pl: string; page: "pipeline" | "studio"; sel: number; tab: PaneTab } = { pid: null, pl: "main", page: "pipeline", sel: 1, tab: "document" };   // what was open, kept while the chat is shown

/** Zeus-Agentic Orchestrator: a project's staged development pipeline, laid out like a chat session. The left column has the projects and the pipeline runs, the middle is
 *  the pipeline as a conversation (one card per stage, the prompt box under it), and the right pane has the stage's document, the run's timeline, the analyzer report, the
 *  live usage (GPU and VRAM) and the settings. State and logs live in <project>/.zeus/orchestrator/, the documents in <project>/docs/. */
export function OrchestratorView() {
  const { models, toast, refreshModels } = useApp();
  const [creating, setCreating] = useState(false);
  const [listing, setListing] = useState<OrchListing>({ projects: [], candidates: [] });   // the Orchestrator projects (with their pipelines) and the normal projects that could join
  const [pl, setPl] = useState(kept.pl);                                                       // the pipeline of the project that is open
  const [page, setPage] = useState<"pipeline" | "studio">(kept.page);                          // one pipeline, or the studio over all of them
  const oa = useMemo(() => orchApi(pl), [pl]);
  const real = listing.projects;
  const [pid, setPid] = useState<number | null>(kept.pid);
  const [view, setView2] = useState<OrchView | null>(null);
  const [sel, setSel] = useState(kept.sel);
  const [tab, setTab] = useState<PaneTab>(kept.tab);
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
  const [asks, setAsks] = useState<PermissionRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const sock = useRef<Socket | null>(null);
  const [layout, setLayout] = useState<"pipeline" | "board">(() => { try { return localStorage.getItem(LAYOUT_KEY) === "board" ? "board" : "pipeline"; } catch { return "pipeline"; } });
  const chooseLayout = (l: "pipeline" | "board") => { setLayout(l); try { localStorage.setItem(LAYOUT_KEY, l); } catch { /* storage unavailable */ } };
  const [pendingMap, setPendingMap] = useState<PendingMap>({});
  const [naming, setNaming] = useState<NameRequest | null>(null);
  const [prefill, setPrefill] = useState<{ text: string; n: number; intent?: Intent }>({ text: "", n: 0 });                                  // an example the user picked: it fills the prompt box
  const [skillFromRun, setSkillFromRun] = useState(false);                                     // the skill creator, learning from this pipeline's conversation
  const [filesTick, setFilesTick] = useState(0);                                              // bumped when a file may have changed: the Files tab reads its folders again
  useEffect(() => { Object.assign(kept, { pid, pl, page, sel, tab }); }, [pid, pl, page, sel, tab]);     // what is open stays open when you switch to the chat and back
  const [permMode, setPermMode] = useState<string>("approval");
  const [leftW, setLeftW] = usePaneWidth("orch-left-v2", LEFT_MIN);
  const [rightW, setRightW] = usePaneWidth("orch-right", 440);
  const winW = useWindowWidth();
  const [splitW, setSplitW] = usePaneWidth("orch-split-v2", SPLIT_MIN, 520);                                // the two divisions of the centre: the pipeline (left) and the conversation (right)
  const leftMax = Math.max(LEFT_MIN, winW - rightW - CENTER_MIN), rightMax = Math.max(RIGHT_MIN, winW - leftW - CENTER_MIN);
  const left = Math.min(Math.max(leftW, LEFT_MIN), leftMax), right = Math.min(Math.max(rightW, RIGHT_MIN), rightMax);
  const splitMax = Math.max(SPLIT_MIN, winW - left - right - TALK_MIN - 12), split = Math.min(Math.max(splitW, SPLIT_MIN), splitMax);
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
    try { const l = await api.orchListing(); setListing(l); setPid((cur) => (cur !== null && l.projects.some((p) => p.id === cur) ? cur : l.projects[0]?.id ?? null)); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  }, [toast]);
  useEffect(() => { void loadListing(); }, [loadListing]);
  useEffect(() => { if (pid === null) { setRuns([]); setRunId(null); setDetail(null); } }, [pid]);                    // (no project open: no runs of a project that is gone)
  useEffect(() => { if (pid !== null && listing.projects.length && !listing.projects.some((x) => x.id === pid)) { setPid(null); setView2(null); setPl("main"); } }, [listing, pid]);   // (the open project was removed, here or elsewhere)
  useEffect(() => { const proj = listing.projects.find((x) => x.id === pid); if (proj && !proj.pipelines.some((x) => x.id === pl)) setPl(proj.pipelines[0]?.id ?? "main"); }, [listing, pid, pl]);
  const load = useCallback(async () => {
    if (pid === null) return;
    try {
      const [v, r] = await Promise.all([oa.view(pid), oa.runs(pid)]);
      setView2(v); setRuns(r.runs); setRunId((cur) => cur && r.runs.some((x) => x.id === cur) ? cur : v.current_run ?? r.runs[0]?.id ?? null);
    } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  }, [pid, oa, toast]);
  useEffect(() => { setView2(null); setAsks([]); setRunId(null); setDetail(null); setSel(1); void load(); }, [load]);                 // (a new project or pipeline: everything is read again)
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
  /** Changes to the projects: the answer is the new listing, and a project just made or added is selected. */
  const apply = async (fn: () => Promise<OrchListing & { project?: { id: number } }>) => {
    try { const l = await fn(); setListing(l); if (l.project) setPid(l.project.id); else setPid((cur) => (cur !== null && l.projects.some((p) => p.id === cur) ? cur : l.projects[0]?.id ?? null)); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  };
  const openFolder = async () => {                                                                // any folder, from any location
    try {
      const { path } = await api.pickFolder();
      if (path) await apply(() => api.orchAddProject({ path }));
      if (path) { setPl("main"); setPage("pipeline"); }
    } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  };
  const onLaunchError = (message: string) => { toast("Launch failed. The debugger is fixing it and will start the project again to confirm.", "error"); void submit(launchReport(message).replace(/\n\nWhat I expected: $/, "\n\nMake the project start (fix what stops it, or create a launcher script run.sh), and start it to confirm."), "debug"); };
  const answer = (id: string, decision: string) => { sock.current?.send({ type: "permission_response", id, decision }); setAsks((a) => a.filter((x) => x.id !== id)); };
  const setup = (b: Parameters<ReturnType<typeof orchApi>["setup"]>[1]) => act(async () => { if (pid !== null) setView2(await oa.setup(pid, b)); });
  const run = (n: number, feedback = "") => act(async () => { if (pid !== null) { await oa.run(pid, n, feedback); setSel(n); } });
  const next = view?.stages.find((s) => s.status !== "approved");
  const runningN = view?.stages.find((s) => s.status === "running")?.n;
  useEffect(() => { if (runningN) setSel(runningN); }, [runningN]);                           // follow the pipeline as it moves from stage to stage
  /** The one prompt box: the backend works out whether the message is a new request, feedback, a change request or an error to debug and handles it; a new request in a project that has one
   *  starts another pipeline, which is opened. */
  const submit = async (text: string, intent?: Intent) => {
    if (pid === null || !view) return;
    await act(async () => {
      const r = await oa.prompt(pid, text, stage?.n, intent);
      
      if (r.pipeline !== pl) { await loadListing(); setPl(r.pipeline); }
      if (r.intent === "request") setSel(1); else if (r.stage) setSel(r.stage);
      if (r.intent === "change") { const v = await orchApi(r.pipeline).view(pid); const first = v.stages.find((s) => s.status === "stale"); if (first) setSel(first.n); }
    });
  };
  const filesVersion = filesTick + (view?.stages.reduce((a, s) => a + s.chars + s.updated, 0) ?? 0);                 // (a stage that finishes writes files)
  useEffect(() => { if (pid === null) return; api.getPerms(pid).then((p) => setPermMode(p.mode)).catch(() => undefined); }, [pid, page]);
  useEffect(() => { if (!running) return; const t = setInterval(() => setFilesTick((n) => n + 1), 3000); return () => clearInterval(t); }, [running]);          // and while one runs, new files appear
  const dirty = !docName && !!doc && draft !== (doc.exists ? doc.text : "");
  const here = pid !== null && view ? { review: view.stages.filter((s) => s.status === "review").map((s) => s.n), permissions: asks.length } : null;
  const pendingNow: PendingMap = { ...pendingMap, ...(pid !== null && here ? { [String(pid)]: { ...here, pipelines: { ...(pendingMap[String(pid)]?.pipelines ?? {}), [pl]: here } } } : {}) };   // the open project: from what is on screen
  const waitingHere = view ? waiting(view.stages) : 0;
  const blockedReason = pid === null ? "Open a folder or create a project on the left, then choose it, before sending."
    : !view ? "Loading the project…" : running ? "A stage is running: wait for it to finish (or stop it) before sending." : null;

  /** Stop what the pipeline is running (a phase, the debugger, the deployment): the phase becomes "stopped" and can be retried. */
  const stopRun = () => act(async () => { if (pid !== null) { setView2(await oa.stop(pid)); } });
  const usedBy = useMemo(() => {                                                              // skill name -> the phases whose agents used it
    const out: Record<string, string[]> = {};
    for (const s of view?.stages ?? []) for (const name of s.skills ?? []) (out[name] ??= []).push(s.name);
    return out;
  }, [view?.stages]);
  const pipelineNode = view ? (
    <div className="space-y-3 p-3" data-testid="orch-monitor">
      {running && <div className="flex items-center gap-2 rounded-lg border border-accent/40 bg-accent/5 px-3 py-2 text-xs" data-testid="orch-running-bar" role="status">
        <Loader2 size={13} className="animate-spin text-accent" /><span className="min-w-0 flex-1 truncate">{runningN ? `${stageTitle(runningN)} is running` : "Something is running in this pipeline"}</span>
        <Button size="sm" variant="outline" onClick={() => void stopRun()} data-testid="orch-stop" title="Stop what is running now. A phase you stop can be retried."><Square size={12} fill="currentColor" />Stop</Button></div>}
      {pid !== null && <PipelineChildren view={view} pid={pid} onOpen={(id) => { setPl(id); setPage("pipeline"); }} toast={toast} />}
      {view && view.request && <PhaseRail stages={view.stages} selected={sel} onSelect={(n) => setSel(n)} />}
      {view?.request && view.stages.map((s) => <StageCard key={s.n} pid={pid!} pipeline={pl} stage={s} selected={sel === s.n} busy={busy} running={running} next={next?.n === s.n} excerpt={excerpts[s.n] ?? ""}
        onSelect={() => setSel(s.n)} onRun={() => { setSel(s.n); void run(s.n); }} onApprove={() => void act(async () => { if (pid !== null) await oa.approve(pid, s.n); })}
        onEdit={() => { setSel(s.n); setTab("document"); }} onStop={() => void stopRun()} />)}
      {view?.request && !next && pid !== null && <div className="rounded-xl border border-ok/40 bg-ok/5 p-3" data-testid="orch-done-card"><div className="mb-2 text-sm font-medium">Every stage is approved: the project is ready.</div>
        <LaunchButton key={`big:${pid}:${pl}`} pid={pid} pipeline={pl} toast={toast} onError={onLaunchError} big />
        <DeployPanel key={`deploy:${pid}:${pl}`} pid={pid} pipeline={pl} toast={toast} />
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-ok/30 pt-3 text-xs text-muted"><Sparkles size={13} className="text-accent" />Keep what worked for next time:
          <Button size="sm" variant="outline" onClick={() => setSkillFromRun(true)} disabled={!view?.session_id} data-testid="orch-skill-from-run">Make a skill from this run</Button></div></div>}
      {!view.request && <p className="text-xs text-muted" data-testid="orch-pipeline-empty">The phases appear here, and you follow them as they run, once you send a request.</p>}
    </div>) : null;
  /** The questions and permission requests of the running pipeline. In the Conversation layout they sit in the conversation division, just above the prompt box (they never move the pipeline); they scroll when there are many. */
  const skillsNode = <SkillsPanel project={view ? { id: view.project.id, path: view.project.path, name: view.project.name } : null} usedBy={usedBy} sessionId={view?.session_id ?? null} />;                                                // the skills the phases use: in the left panel and in the right pane
  const asksNode = page === "pipeline" && asks.length > 0 ? <div className={cn("max-h-[50vh] shrink-0 space-y-2 overflow-auto border-warn/40 bg-warn/5 px-4 py-2", layout === "board" ? "border-b" : "border-t")} data-testid="orch-asks">
          {asks.map((a) => a.action === "clarify" ? <ClarifyCard key={a.id} req={a} count={1} respond={answer} /> : (
            <div key={a.id} className="rounded-lg border border-warn/50 bg-surface p-3 text-sm" role="alertdialog" data-testid="orch-ask">
              <div className="font-medium">Permission needed: {a.action}</div><div className="mt-1 break-all font-mono text-xs text-muted">{a.target}</div>
              <div className="mt-2 flex gap-2"><Button variant="outline" size="sm" onClick={() => answer(a.id, "reject")}>Reject</Button><Button size="sm" onClick={() => answer(a.id, "once")} data-testid="orch-ask-once">Approve once</Button>
                <Button variant="secondary" size="sm" onClick={() => answer(a.id, "session")}>Approve for this session</Button></div>
            </div>))}
        
  </div> : null;

  return (
    <div className="flex min-h-0 flex-1" data-testid="orchestrator">
      <div className="shrink-0" style={{ width: left }}><OrchSidebar skills={skillsNode} pending={pendingNow} projects={real} candidates={listing.candidates} pid={pid} pl={pl} page={page} onStudio={() => setPage("studio")} onPipeline={() => setPage("pipeline")}
        onProject={(id, plid) => { setPid(id); setPl(plid); setPage("pipeline"); }}
        onOpenFolder={() => void openFolder()} onNewProject={() => setCreating(true)} onAdopt={(id) => void apply(() => api.orchAdopt(id))}
        onDeletePipeline={(id, plid) => setConfirm({ title: "Remove this pipeline?", confirmLabel: "Remove", description: "Its state and run logs are forgotten. Its documents stay in the project's docs folder.",
          onConfirm: async () => { try { await api.orchDeletePipeline(id, plid); await loadListing(); if (pl === plid) setPl("main"); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } } })}
        onDeleteProject={(id, name) => setConfirm({ title: `Delete the project "${name}"?`, confirmLabel: "Delete",
          description: "It is removed from the Orchestrator: its pipelines, conversations and run history here are forgotten, and a server it launched is stopped. The files in its folder stay where they are.",
          option: { label: "Also delete the project folder from disk", hint: "Everything in the folder, including your code and the .zeus data. This cannot be undone. Never your home folder, a folder that holds another project, or a link." },
          onConfirm: async (deleteFiles) => { try { const l = await api.orchDeleteProject(id, !!deleteFiles); setListing(l); if (pid === id) { setPid(null); setView2(null); setPl("main"); setRuns([]); setRunId(null); setDetail(null); } toast(l.warning ?? (deleteFiles ? `Deleted ${name} and its folder.` : `Deleted ${name} (its folder is untouched).`), l.warning ? "error" : "success"); } catch (e) { void loadListing(); toast(String(e instanceof Error ? e.message : e), "error"); } } })}
        onRelease={(id) => void apply(async () => { const l = await api.orchRelease(id); toast("Moved back to the normal projects.", "success"); return l; })} runs={runs} runId={runId}
        onRun={(id) => { setRunId(id); setTab("run"); setPage("pipeline"); }} /></div>
      <Resizer side="left" label="Resize left pane" width={left} min={LEFT_MIN} max={leftMax} onChange={setLeftW} />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-col gap-2 border-b border-border px-4 py-2">
          <div className="flex items-center gap-3">
          <Workflow size={20} className="text-accent" />
          <div className="min-w-0"><h1 className="text-base font-semibold" data-testid="orch-title">{ORCHESTRATOR_TITLE}</h1>
            <div className="truncate text-[11px] text-muted" data-testid="orch-project-line">{page === "studio" ? "Studio · every pipeline in every project" : view ? `${view.project.name} · ${view.pipeline.name} · ${view.project.path}` : "Choose a project"}</div></div></div>
          <div className="flex flex-wrap items-center justify-start gap-3" data-testid="orch-controls">
          {page === "pipeline" && view && <div className="flex rounded-md border border-border p-0.5" role="tablist" aria-label="Layout">
            {([["pipeline", "Conversation", MessagesSquare], ["board", "Board", KanbanSquare]] as const).map(([id, label, Icon]) => (
              <button key={id} role="tab" aria-selected={layout === id} data-testid={`orch-layout-${id}`} onClick={() => chooseLayout(id)}
                className={cn("flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-xs", layout === id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}><Icon size={13} />{label}</button>))}</div>}
          {page === "pipeline" && pid !== null && view && <OrchPermissions pid={pid} toast={toast} />}
          {page === "pipeline" && view && <SandboxChip sandbox={view.sandbox} onOpen={() => setTab("settings")} />}
          {page === "pipeline" && view && <label className="flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs" data-testid="orch-auto-label"
            title="On: every finished stage is approved automatically and the next one starts, until the last stage or a failure. Off: each document waits for your approval (approving starts the next stage).">
            <input type="checkbox" checked={view.auto_proceed} onChange={(e) => { const on = e.target.checked; setView2((v) => (v ? { ...v, auto_proceed: on } : v)); void setup({ auto_proceed: on }); }} data-testid="orch-auto" aria-label="Auto proceed" />Auto proceed</label>}
          {page === "pipeline" && view && asks.length > 0 && <span className="flex items-center gap-1 rounded-md bg-warn/15 px-2 py-1 text-xs text-warn" data-testid="orch-permission-chip"><CircleAlert size={13} />{asks.length === 1 ? "1 permission needed" : `${asks.length} permissions needed`}</span>}
          {page === "pipeline" && view && waitingHere > 0 && <span className="flex items-center gap-1 rounded-md bg-warn/15 px-2 py-1 text-xs text-warn" data-testid="orch-waiting"><CircleAlert size={13} />{waitingHere === 1 ? "1 approval needed" : `${waitingHere} approvals needed`}</span>}
          {page === "pipeline" && view && next && <span className="rounded-md bg-surface-2 px-2 py-1 text-xs text-muted" data-testid="orch-next">Next: {next.name}</span>}
          {page === "pipeline" && view && !next && <span className="rounded-md bg-ok/15 px-2 py-1 text-xs text-ok" data-testid="orch-next">Every stage is approved</span>}
          {page === "pipeline" && view && !next && pid !== null && <LaunchButton key={`${pid}:${pl}`} pid={pid} pipeline={pl} toast={toast} onError={onLaunchError} />}
          </div>
        </header>
        {page === "pipeline" && layout === "board" && asksNode}
        {page === "studio" ? <Studio onOpen={(id, plid, stage) => { setPid(id); setPl(plid); setPage("pipeline"); if (stage) setSel(stage); }} /> : layout === "board" && view?.request ? <div className="min-h-0 flex-1 overflow-hidden" data-testid="orch-stream">
          <Board stages={view.stages} selected={sel} busy={busy} running={running} onSelect={(n) => { setSel(n); setTab("document"); }} onRun={(n) => { setSel(n); void run(n); }}
            onApprove={(n) => void act(async () => { if (pid !== null) await oa.approve(pid, n); })} onRefuse={(why) => toast(why, "error")} onStop={() => void stopRun()} /></div> :
        <div className="flex min-h-0 flex-1" data-testid="orch-center">
          <section className="flex min-w-0 flex-1 flex-col " aria-label="Conversation" data-testid="orch-conversation-division">
            <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-3" data-testid="orch-stream">
              {view && pid !== null && <Conversation view={view} pid={pid} pipeline={pl} onExample={(text) => setPrefill((p) => ({ text, n: p.n + 1 }))} />}
            </div>
            {asksNode}
            <OrchPrompt request={view?.request ?? ""} blocked={blockedReason} busy={busy} onSubmit={submit} prefill={prefill} />
          </section>
          <Resizer side="right" label="Resize pipeline pane" width={split} min={SPLIT_MIN} max={splitMax} onChange={setSplitW} />
          <section className="min-h-0 shrink-0 overflow-auto border-l border-border" style={{ width: split }} aria-label="Pipeline" data-testid="orch-pipeline-division">
            {pid === null ? <p className="p-4 text-sm text-muted" data-testid="orch-nothing">Open a folder or create a project on the left (any location), or move a normal project to the Orchestrator.</p>
              : !view ? <p className="p-4 text-sm text-muted">Loading…</p> : pipelineNode}
          </section>
        </div>}
        {page === "pipeline" && layout === "board" && view?.request && <OrchPrompt request={view.request} blocked={blockedReason} busy={busy} onSubmit={submit} prefill={prefill} />}
      </main>
      {page === "pipeline" && view && stage && <Resizer side="right" label="Resize right pane" width={right} min={RIGHT_MIN} max={rightMax} onChange={setRightW} />}
      {page === "pipeline" && view && stage && <RightPane pipeline={pl} filesVersion={filesVersion} filesReadOnly={permMode === "read_only"} onFilesChanged={() => setFilesTick((n) => n + 1)} notify={(text, level) => toast(text, level === "error" ? "error" : "info")} width={right} tab={tab} setTab={setTab} files={files} selectedDoc={selectedDoc} onPickDoc={pickDoc} docView={files.find((f) => f.name === selectedDoc) ?? null} docText={fileText} docLoading={fileLoading}
        stageStatus={Object.fromEntries(view.stages.map((s) => [s.n, s.status]))} draft={draft} setDraft={setDraft} running={running} dirty={dirty}
        onSave={() => void act(async () => { if (pid !== null) setView2(await oa.saveDoc(pid, stage.n, draft)); })} detail={detail} report={detail?.report ?? null} view={view} models={models} onSetup={(b) => void setup(b)}
        exported={exported} onExport={() => void act(async () => { if (pid !== null && runId) { await oa.exportReport(pid, runId); setExported(true); } })} />}
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
      <NewOrchProjectDialog open={creating} onClose={() => setCreating(false)} onCreate={async (name, parent) => { const l = await api.orchAddProject({ name, parent }); setListing(l); setPid(l.project.id); setPl("main"); setPage("pipeline"); }} />
      <NameDialog request={naming} onClose={() => setNaming(null)} />
      <SkillCreator open={skillFromRun} onClose={() => setSkillFromRun(false)} edit={null} fromChat={false} sessionId={view?.session_id ?? null} projectOverride={view ? { id: view.project.id, path: view.project.path, name: view.project.name } : null} onSaved={() => void useApp.getState().refreshSkills()} />
    </div>
  );
}
