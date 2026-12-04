import { create } from "zustand";
import { api, type PermInfo, type Settings } from "../services/api";
import { Socket } from "../services/socket";
import type {
  ChangeEntry, ContextInfo, Mode, ModelInfo, ModelMeta, OllamaStatus, PermissionRequest, TodoItem, Policy, Project, Session, TimelineItem, Usage, Overview, Toast, Attachment, MissionState, ModelLoadView, MemoryModel, SessionWorkspace, SettingsView, KitItem,
} from "../services/types";

export type RightTab = "files" | "changes" | "terminal" | "usage" | "browser" | "skills";          // "browser": features/tools/browser
export interface OpenFile { path: string; mode: "file" | "diff" }

interface State {
  backendUp: boolean; error: string | null;
  ollama: OllamaStatus | null; settings: Settings | null;
  models: ModelInfo[]; modelMeta: ModelMeta | null;
  memoryOpen: boolean; resetOpen: boolean; pendingModel: { name: string } | null; ctxInfo: ContextInfo | null; modelsTarget: string | null;
  projects: Project[]; project: Project | null; sessions: Session[]; session: Session | null; allSessions: Record<number, Session[]>;
  perms: PermInfo | null;
  timeline: TimelineItem[]; running: boolean; modelState: "idle" | "loading" | "ready"; activeModel: string | null;
  pending: PermissionRequest[]; usage: Usage | null;
  changes: ChangeEntry[]; treeVersion: number; openFile: OpenFile | null; rightTab: RightTab; settingsOpen: boolean; settingsView: SettingsView; modelsOpen: boolean;
  overview: Overview | null; toasts: Toast[]; attachment: Attachment | null;
  setAttachment(a: Attachment | null): void; sendMission(o: { note: string; rounds: number; verifier: "same" | "think" }): void;
  refreshOverview(): Promise<void>; pullModel(name: string): Promise<void>; cancelDownload(id: number): Promise<void>;
  dismissDownload(id: number): Promise<void>; unloadModel(name: string): Promise<void>; deleteModel(name: string): Promise<boolean>;
  toast(text: string, level?: Toast["level"]): void; dismissToast(id: number): void;
  init(): Promise<void>; refreshOllama(): Promise<void>; refreshModels(): Promise<void>;
  setMemoryOpen(o: boolean): void; setResetOpen(o: boolean): void; refreshContext(): Promise<ContextInfo | null>; addLocal(item: Extract<TimelineItem, { kind: "local" }>): void; clearTimeline(): void; openModels(target?: string | null): void;
  /** The skills the engine chose for the last request in this conversation (the Skills tab shows them). */
  usedSkills: { slug: string; name: string; scope: string; why: string[] }[];
  kitOpen: "agent" | "skill" | null; setKitOpen(k: "agent" | "skill" | null): void; skills: KitItem[]; refreshSkills(): Promise<void>;
  chatSetup: { projectId: number | null } | null; setChatSetup(v: { projectId: number | null } | null): void;      // projectId null = the default folder (the home folder)
  startChat(o: { projectId: number | null; agent?: string | null; model: string | null; num_ctx: number }): Promise<void>;
  projectsReady: boolean; view: "welcome" | "chat" | "orchestrator"; setView(v: "welcome" | "chat" | "orchestrator"): void;
  /** A normal project becomes an Orchestrator project (it leaves the normal list). */
  adoptProject(id: number): Promise<void>;
  selectProject(id: number): Promise<void>; addProjectFromPicker(): Promise<void>; addProjectPath(p: string): Promise<void>;
  createProject(parent: string, name: string): Promise<void>; removeProject(id: number): Promise<void>;
  newSession(): Promise<void>; selectSession(id: number): Promise<void>; renameSession(id: number, t: string): Promise<void>; deleteSession(id: number): Promise<void>;
  setModel(name: string): Promise<void>; setCtx(n: number): Promise<void>;
  /** Unload the previous model and load the conversation's one now; `modelLoad` says how far it is. Resolves true when the model is ready. */
  warmModel(): Promise<boolean>; modelLoad: ModelLoadView | null;
  /** Where the open conversation works (null until read): its folder, or the folder of its own a chat with no folder saves files in. */
  workspace: SessionWorkspace | null; refreshWorkspace(): Promise<void>;
  /** The folder button under the prompt box: move the open conversation to a project, to a folder opened from a path, or (neither) to no folder. */
  setSessionFolder(target: { project_id?: number | null; path?: string }): Promise<void>;
  /** Open a conversation from anywhere (the start page): its project first, then that conversation. */
  openConversation(sess: Session): Promise<void>;
  /** What Ollama has in memory right now (null until first read); kept fresh by the status under the model dropdown. */
  loaded: MemoryModel[] | null; refreshLoaded(): Promise<void>;
  sendPrompt(t: string, skill?: string): void; stop(): void; respond(id: string, d: "once" | "session" | "reject"): void;
  setMode(m: Mode, custom?: Record<string, Policy>): Promise<void>;
  refreshChanges(): Promise<void>; bump(): void; setOpenFile(f: OpenFile | null): void; setRightTab(t: RightTab): void; setSettingsOpen(o: boolean): void; openSettings(v: SettingsView): void; setModelsOpen(o: boolean): void;
  saveSettings(s: Partial<Settings>): Promise<void>; notify(text: string, level?: "info" | "error"): void;
}

let sock: Socket | null = null;
let loadSeq = 0;                                   // the newest model load wins: answers of older ones are ignored
let seq = 0;
let toastSeq = 0;
let started = false;

export function timelineFromMessages(msgs: Awaited<ReturnType<typeof api.messages>>): TimelineItem[] {
  const out: TimelineItem[] = [];
  const open: Array<Extract<TimelineItem, { kind: "tool" }>> = [];
  for (const m of msgs) {
    if (m.role === "user") {
      const mk = /^<!--zeus:mission id=(\d+) name=(.*?)-->\n/.exec(m.content);
      if (mk) {
        const doc = /```+markdown\n([\s\S]*?)\n```+\s*$/.exec(m.content)?.[1] ?? "";
        out.push({ kind: "mission", mid: Number(mk[1]), name: mk[2], title: mk[2], objective: "", criteria: [], status: "stopped", round: 0, maxRounds: 0, plan: {}, feedback: "", summary: "", doc });
      } else if (/^<!--zeus:feedback round=(\d+)-->/.test(m.content)) {
        const r = /^<!--zeus:feedback round=(\d+)-->/.exec(m.content)![1];
        out.push({ kind: "notice", level: "info", text: `Zeus-Agent review (round ${r}): not accepted yet. The unmet criteria were sent back to the agent.` });
      } else out.push({ kind: "user", text: m.content });
    }
    else if (m.role === "assistant") {
      if (m.content.trim()) out.push({ kind: "assistant", agent: m.agent, text: m.content });
      for (const c of m.tool_calls ?? []) {
        const t: Extract<TimelineItem, { kind: "tool" }> = { kind: "tool", id: `h${seq++}`, name: c.function.name, args: c.function.arguments ?? {} };
        out.push(t); open.push(t);
      }
    } else if (m.role === "tool") {
      const t = open.shift();
      if (t) { t.result = m.content; t.ok = !/^(Permission denied|Blocked|Invalid tool call)/.test(m.content) && !/^exit code: [1-9-]/.test(m.content); }
    }
  }
  return out;
}

/** The Browser tool, loaded on demand (it imports this store, so it cannot be imported at the top). `onlyIfAuto`: skip when the user turned automatic opening off. */
function withBrowser(fn: (b: import("../features/tools/browser/browserStore").BrowserApi) => void, onlyIfAuto = false) {
  void import("../features/tools/browser/browserStore").then((m) => { const b = m.useBrowser.getState(); if (!onlyIfAuto || b.auto) fn(b); });
}

export const useApp = create<State>((set, get) => {
  const patchLast = (fn: (it: TimelineItem) => TimelineItem | null, pred: (it: TimelineItem) => boolean) =>
    set((s) => {
      for (let i = s.timeline.length - 1; i >= 0; i--) if (pred(s.timeline[i])) {
        const nx = fn(s.timeline[i]); const t = s.timeline.slice(); if (nx) t[i] = nx; return { timeline: t };
      }
      return {};
    });

  const patchMission = (mid: number, fn: (m: MissionState) => MissionState) =>
    set((st) => ({ timeline: st.timeline.map((it) => (it.kind === "mission" && it.mid === mid ? { ...fn(it), kind: "mission" as const } : it)) }));

  // Streamed tokens are buffered and applied in one update (see the "token" case).
  const tokenBuf = { agent: "coder", text: "" };
  let tokenTimer: ReturnType<typeof setTimeout> | null = null;
  function flushTokens() {
    if (tokenTimer) { clearTimeout(tokenTimer); tokenTimer = null; }
    if (!tokenBuf.text) return;
    const { agent, text } = tokenBuf; tokenBuf.text = "";
    set((s) => {
      const t = s.timeline.slice(); const last = t[t.length - 1];
      if (last?.kind === "assistant" && last.streaming) t[t.length - 1] = { ...last, text: last.text + text };
      else t.push({ kind: "assistant", agent, text, streaming: true });
      return { timeline: t };
    });
  }

  function handle(ev: Record<string, any>) { // eslint-disable-line @typescript-eslint/no-explicit-any
    if (ev.type !== "token") flushTokens();            // keep event order: pending text lands before whatever comes next
    switch (ev.type) {
      case "state": set({ running: ev.running, pending: ev.pending.map((p: PermissionRequest) => ({ ...p, session_id: ev.session_id })) }); break;
      case "run_start": set({ running: true }); withBrowser((b) => b.newRun()); break;
      case "mission_start":
        set((st) => ({ running: true, timeline: [...st.timeline, { kind: "mission", mid: ev.id, name: ev.name, title: ev.title, objective: ev.objective, criteria: ev.criteria,
          status: "running", round: 0, maxRounds: ev.max_rounds, plan: ev.plan ?? {}, feedback: "", summary: "", doc: st.attachment?.content ?? "" }], attachment: null })); break;
      case "mission_round": patchMission(ev.id, (m) => ({ ...m, round: ev.round, status: "running" })); break;
      case "mission_verifying": patchMission(ev.id, (m) => ({ ...m, status: "reviewing" })); break;
      case "mission_check": patchMission(ev.id, (m) => ({ ...m, criteria: ev.results, feedback: ev.feedback ?? "", status: "running" })); break;
      case "mission_end": patchMission(ev.id, (m) => ({ ...m, status: ev.status, summary: ev.summary })); break;
      case "model_selected":
        set((st) => ({ activeModel: ev.model, session: st.session ? { ...st.session, last_model: ev.model } : st.session,
          timeline: [...st.timeline, { kind: "route", model: ev.model, role: ev.role, reason: ev.reason, previous: ev.previous, tools: ev.tools }] })); break;
      case "model_loading": set({ modelState: "loading" }); break;
      case "model_ready": set({ modelState: "ready" }); break;
      case "token":
        // Tokens arrive far faster than the screen can usefully repaint; coalesce them so a big code block is
        // re-parsed ~12x/second instead of once per token.
        tokenBuf.agent = ev.agent; tokenBuf.text += ev.text;
        if (!tokenTimer) tokenTimer = setTimeout(flushTokens, 80);
        break;
      case "assistant_end":
        // `text` is the final content with any text-form tool-call JSON removed; empty => drop the bubble
        set((s) => ({ timeline: s.timeline.flatMap<TimelineItem>((i) => (i.kind === "assistant" && i.streaming ? (ev.text?.trim() ? [{ ...i, text: ev.text, streaming: false }] : []) : [i])) })); break;
      case "tool_call":
        set((s) => ({ timeline: [...s.timeline, { kind: "tool", id: `t${seq++}`, name: ev.name, args: ev.args }] })); break;
      case "tool_result":
        if (ev.ok && (ev.name === "create_file" || ev.name === "edit_file")) {                // an HTML page the agent wrote opens in the Browser tool
          const call = [...get().timeline].reverse().find((i) => i.kind === "tool" && i.name === ev.name && i.result === undefined);
          const path = call && call.kind === "tool" ? (call.args as Record<string, unknown> | undefined)?.path : undefined;
          if (typeof path === "string") withBrowser((b) => b.openFile(path, get().project?.path), true);
        }
        patchLast((i) => (i.kind === "tool" ? { ...i, result: ev.output, ok: ev.ok } : i), (i) => i.kind === "tool" && i.result === undefined && i.name === ev.name); break;
      case "permission_request": set((s) => ({ pending: [...s.pending, ev as PermissionRequest] })); break;
      case "permission_decision": break;
      case "command_start":
        set((s) => ({ timeline: [...s.timeline, { kind: "command", runId: ev.run_id, command: ev.command, output: "", status: "running" }], rightTab: s.rightTab })); break;
      case "command_output":
        set((s) => ({ timeline: s.timeline.map((i) => (i.kind === "command" && i.runId === ev.run_id ? { ...i, output: (i.output + ev.text).slice(-20000) } : i)) }));
        { const cmd = get().timeline.find((i) => i.kind === "command" && i.runId === ev.run_id); if (cmd && cmd.kind === "command") withBrowser((b) => b.noticeOutput(cmd.output)); }       // a web service started: show it
        break;
      case "command_end":
        set((s) => ({ timeline: s.timeline.map((i) => (i.kind === "command" && i.runId === ev.run_id ? { ...i, status: ev.status, exitCode: ev.exit_code } : i)) }));
        get().bump(); break;
      case "file_change": get().bump(); void get().refreshChanges(); break;
      case "usage":
        set((s) => ({ session: s.session ? { ...s.session, input_tokens: ev.session_input, output_tokens: ev.session_output } : s.session, usage: { prompt_tokens: ev.prompt_tokens, output_tokens: ev.output_tokens, tokens_per_sec: ev.tokens_per_sec,
          session_input: ev.session_input, session_output: ev.session_output, context_used: ev.context_used } })); break;
      case "compaction":
        set((st) => ({ timeline: [...st.timeline, { kind: "local", title: "Conversation summarised", tone: "ok", body: `The older ${ev.covers} messages were folded into a summary so the conversation keeps fitting the context window (about ${ev.tokens_before.toLocaleString()} → ${ev.tokens_after.toLocaleString()} tokens). The full transcript is kept.\n\n${ev.summary}`, actions: [{ label: "Show context", cmd: "/context" }] }] }));
        void get().refreshContext(); break;
      case "todo_updated": set((s) => { const t = [...s.timeline]; const at = t.map((x) => x.kind).lastIndexOf("plan"); const run = t.map((x) => x.kind === "user").lastIndexOf(true); const item = { kind: "plan" as const, todos: ev.todos as TodoItem[] };
        if (at > run && at >= 0) t[at] = item; else t.push(item); return { timeline: t }; }); break;
      case "subagent": set((s) => { const t = [...s.timeline]; const at = t.map((x, i) => (x.kind === "subagent" && x.index === ev.index && x.status === "started" ? i : -1)).filter((i) => i >= 0).pop();
        const item = { kind: "subagent" as const, index: ev.index, status: ev.status, goal: ev.goal ?? (at !== undefined ? (t[at] as { goal: string }).goal : ""), role: ev.role ?? (at !== undefined ? (t[at] as { role: string }).role : ""), summary: ev.summary };
        if (ev.status !== "started" && at !== undefined) t[at] = item; else t.push(item); return { timeline: t }; }); break;
      case "memory_saved": if (ev.learned) break; get().notify(`${ev.added ? "Saved to" : "Already in"} project memory: ${ev.note}`); break;
      case "error": get().notify(ev.message, "error"); break;
      case "skills_used": {                                                  // the engine chose skills for this request
        const list = ev.skills as { slug: string; name: string; scope: string; why: string[] }[];
        set({ usedSkills: list });
        get().notify(`Using ${list.length === 1 ? "the skill" : "the skills"} ${list.map((x) => `${x.name} (${x.why.slice(0, 2).join(", ")})`).join("; ")}.`);
        break;
      }
      case "skill_saved": if (!ev.learned) get().toast(ev.patched ? `Improved the skill "${ev.name}".` : `Saved the skill "${ev.name}". It is used for requests that match it.`, "success"); void get().refreshSkills(); break;
      case "notice": get().notify(ev.text, ev.level === "error" ? "error" : "info"); break;
      case "run_end":
        set((s) => ({ running: false, modelState: "idle", pending: [], timeline: s.timeline.map((i) => (i.kind === "assistant" && i.streaming ? { ...i, streaming: false } : i)) }));
        if (ev.status === "stopped") get().notify("Generation stopped.");
        if (ev.status === "step_limit") get().notify("Stopped after reaching the step limit.", "error");
        void get().refreshChanges(); get().bump(); void get().refreshContext(); void get().refreshWorkspace();       // (a chat may have just made its own folder)
        void api.sessions(get().project?.id).then((sessions) => set({ sessions, session: sessions.find((x) => x.id === get().session?.id) ?? get().session }));
        break;
    }
  }

  async function loadSession(sess: Session | null) {
    sock?.close(); sock = null; tokenBuf.text = ""; if (tokenTimer) { clearTimeout(tokenTimer); tokenTimer = null; }
    loadSeq++;                                                                              // another conversation: whatever was loading is not what this one shows
    set({ session: sess, timeline: [], pending: [], running: false, usage: null, modelState: "idle", activeModel: sess?.last_model ?? null, modelLoad: null, workspace: null, usedSkills: [] });
    if (!sess) return;
    const msgs = await api.messages(sess.id);
    const tl = timelineFromMessages(msgs);
    set({ timeline: tl });
    if (tl.some((i) => i.kind === "mission")) {
      try {      // the Nth mission document in the conversation is the Nth mission row
        const rows = await api.missions(sess.id);
        let n = 0;
        set((st) => ({ timeline: st.timeline.map((it) => {
          if (it.kind !== "mission") return it;
          const r = rows[n++];
          return r ? { ...it, mid: r.id, title: r.title, objective: r.objective, criteria: r.criteria, status: r.status === "running" ? "stopped" : r.status, round: r.round, maxRounds: r.max_rounds,
            plan: r.plan, feedback: [...r.log].reverse().find((l) => l.feedback)?.feedback ?? "" } : it;
        }) }));
      } catch { /* mission details are optional on reload */ }
    }
    sock = new Socket(`/ws/sessions/${sess.id}`, handle);
    void api.openSession(sess.id).catch(() => undefined);                       // remember it as the conversation you were last in (state.json)
    void get().refreshModels();
    void get().refreshContext();
    void get().refreshWorkspace();
    if (sess.model && sess.model !== "auto") void api.modelInfo(sess.model, sess.num_ctx ?? undefined).then((m) => set({ modelMeta: m })).catch(() => set({ modelMeta: null }));
    else set({ modelMeta: null });
  }

  return {
    backendUp: false, error: null, modelLoad: null, loaded: null, workspace: null, ollama: null, settings: null, models: [], modelMeta: null, memoryOpen: false, resetOpen: false, pendingModel: null, ctxInfo: null, modelsTarget: null,
    usedSkills: [], kitOpen: null, setKitOpen: (kitOpen) => set({ kitOpen }), skills: [],
    async refreshSkills() { try { set({ skills: (await api.kit(get().project?.id ?? null)).skills }); } catch { set({ skills: [] }); } },
    chatSetup: null, setChatSetup: (chatSetup) => set({ chatSetup }),
    projectsReady: false, view: "welcome", setView: (view) => set({ view }),
    projects: [], project: null, sessions: [], session: null, allSessions: {}, perms: null,
    timeline: [], running: false, modelState: "idle", activeModel: null, pending: [], usage: null,
    changes: [], treeVersion: 0, openFile: null, rightTab: "files", settingsOpen: false, settingsView: "endpoint", modelsOpen: false,

    overview: null, toasts: [], attachment: null,
    setAttachment: (attachment) => set({ attachment }),
    sendMission({ note, rounds, verifier }) {
      const a = get().attachment; const sess = get().session;
      if (!a || !sess) return;
      set({ running: true });
      sock?.send({ type: "mission", name: a.name, content: a.content, note, max_rounds: rounds, verifier });
    },
    toast(text, level = "info") {
      const id = ++toastSeq;
      set((s) => ({ toasts: [...s.toasts, { id, level, text }].slice(-4) }));
      if (level !== "error") setTimeout(() => get().dismissToast(id), 6000);   // errors stay until dismissed
    },
    dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
    async refreshOverview() {
      let o: Overview;
      try { o = await api.overview(); } catch { return; }
      const prev = new Map((get().overview?.downloads ?? []).map((d) => [d.id, d.status]));
      set({ overview: o });
      for (const d of o.downloads) {
        const was = prev.get(d.id);
        if (!was || was === d.status) continue;
        if (d.status === "completed") { get().toast(`${d.model} downloaded.`, "success"); void get().refreshModels(); }
        else if (d.status === "failed") get().toast(`Download of ${d.model} failed: ${d.error ?? "unknown error"}`, "error");
      }
    },
    async pullModel(name) {
      try { await api.pullModel(name); } catch (e) { get().toast(`Could not start download of ${name}: ${e instanceof Error ? e.message : e}`, "error"); }
      await get().refreshOverview();
    },
    async cancelDownload(id) {
      try { await api.cancelDownload(id); } catch (e) { get().toast(`Could not cancel: ${e instanceof Error ? e.message : e}`, "error"); }
      await get().refreshOverview();
    },
    async dismissDownload(id) { try { await api.dismissDownload(id); } catch { /* already gone */ } await get().refreshOverview(); },
    async unloadModel(name) {
      try { await api.unloadModel(name); get().toast(`${name} unloaded from memory.`, "success"); }
      catch (e) { get().toast(e instanceof Error ? e.message : String(e), "error"); }
      await get().refreshOverview();
    },
    async deleteModel(name) {
      try { await api.deleteModel(name); get().toast(`${name} uninstalled.`, "success"); }
      catch (e) { get().toast(e instanceof Error ? e.message : String(e), "error"); await get().refreshOverview(); return false; }
      await Promise.all([get().refreshOverview(), get().refreshModels()]);
      return true;
    },
    notify: (text, level = "info") => set((s) => ({ timeline: [...s.timeline, { kind: "notice", level, text }] })),
    bump: () => set((s) => ({ treeVersion: s.treeVersion + 1 })),
    setOpenFile: (openFile) => set({ openFile }),
    setRightTab: (rightTab) => set({ rightTab }),
    setSettingsOpen: (settingsOpen) => set({ settingsOpen }),
    openSettings: (settingsView) => set({ settingsView, settingsOpen: true }),
    setModelsOpen: (modelsOpen) => set(modelsOpen ? { modelsOpen, settingsOpen: false } : { modelsOpen }),

    async init() {
      if (started) return;
      started = true;
      try {
        await api.health(); set({ backendUp: true });
      } catch { started = false; set({ backendUp: false }); setTimeout(() => void get().init(), 1500); return; }
      const settings = await api.settings(); set({ settings });
      await Promise.all([get().refreshOllama(), get().refreshModels()]);
      const projects = await api.projects(); set({ projects, projectsReady: true });
      setInterval(() => void get().refreshOllama(), 10000);
    },
    async adoptProject(id) {                                                                // a normal project becomes an Orchestrator project and leaves this list
      try {
        await api.orchAdopt(id);
        const projects = await api.projects();
        set((s) => ({ projects, ...(s.project?.id === id ? { project: null, session: null, sessions: [], timeline: [], view: "welcome" as const } : {}) }));
        get().toast("Moved to the Orchestrator. Open it there from the Orchestrator's project list.", "success");
      } catch (e) { get().toast(String(e instanceof Error ? e.message : e), "error"); }
    },
    async refreshOllama() { try { set({ ollama: await api.ollama() }); } catch { set({ ollama: { connected: false, endpoint: get().settings?.ollama_url ?? "", error: "backend unreachable" } }); } },
    async refreshModels() { try { set({ models: await api.models() }); } catch { set({ models: [] }); } },
    setResetOpen: (resetOpen) => set(resetOpen ? { resetOpen, settingsOpen: false } : { resetOpen }),
    setMemoryOpen: (memoryOpen) => set(memoryOpen ? { memoryOpen, settingsOpen: false } : { memoryOpen }),
    async refreshContext() {
      const sid = get().session?.id; if (!sid) { set({ ctxInfo: null }); return null; }
      try { const c = await api.context(sid); if (get().session?.id === sid) set({ ctxInfo: c }); return c; } catch { return null; }
    },
    addLocal: (item) => set((s) => ({ timeline: [...s.timeline, item] })),
    clearTimeline: () => set({ timeline: [] }),
    openModels: (modelsTarget = null) => set({ modelsOpen: true, modelsTarget, settingsOpen: false }),

    async selectProject(id) {
      const project = await api.openProject(id);
      const [perms, sessions] = await Promise.all([api.getPerms(id), api.sessions(id)]);
      set({ project, perms, sessions, projects: await api.projects(), openFile: null, changes: [], view: "chat" });
      void get().refreshSkills();
      await loadSession(sessions[0] ?? null);   // resume the most recent conversation
      void get().refreshChanges(); get().bump();
    },
    async addProjectPath(path) { try { const p = await api.addProject(path); await get().selectProject(p.id); } catch (e) { get().notify(String(e instanceof Error ? e.message : e), "error"); } },
    async addProjectFromPicker() {
      try { const { path } = await api.pickFolder(); if (path) await get().addProjectPath(path); }
      catch (e) { get().notify(String(e instanceof Error ? e.message : e), "error"); }
    },
    async createProject(parent, name) { const p = await api.createProject(parent, name); await get().selectProject(p.id); set({ chatSetup: { projectId: p.id } }); },   // a new project starts by choosing its model
    async startChat({ projectId, model, num_ctx, agent }) {
      const sess = await api.createSession({ project_id: projectId, model, num_ctx, agent });   // projectId null: a chat with no folder yet
      await get().selectProject(sess.project_id);                                           // opens its project; the newest conversation there is this one
      set({ chatSetup: null, view: "chat", pendingModel: null });
      try { await api.saveSettings({ default_num_ctx: num_ctx, ...(model ? { default_model: model } : {}) }); } catch { /* defaults are a convenience */ }
      void get().warmModel();                                                                // the chosen model loads now, not at the first prompt
    },
    async removeProject(id) {
      try { await api.removeProject(id); } catch (e) { get().notify(`Could not remove project: ${e instanceof Error ? e.message : e}`, "error"); return; }
      const projects = await api.projects(); set({ projects });
      if (get().project?.id === id) {
        set({ project: null, sessions: [], changes: [] }); await loadSession(null);
        if (projects[0]) await get().selectProject(projects[0].id);
      }
    },

    async newSession() {
      const p = get().project;
      if (!p) { get().notify("Open or create a project first: a conversation belongs to a project.", "error"); return; }
      const s = get().settings;
      const prev = get().session;
      const chosen = get().pendingModel?.name;                                       // a model picked before any project was open
      const model = prev?.model ?? chosen ?? s?.default_model;
      const sess = await api.createSession({ project_id: p.id, model, num_ctx: prev?.num_ctx ?? s?.default_num_ctx });
      set({ sessions: [sess, ...get().sessions], pendingModel: null }); await loadSession(sess);
    },
    async openConversation(sess) {
      await get().selectProject(sess.project_id);                                       // (this resumes the project's newest conversation...)
      if (get().session?.id !== sess.id) await get().selectSession(sess.id);              // ...unless another one was asked for
      set({ view: "chat" });
    },
    async selectSession(id) { const s = get().sessions.find((x) => x.id === id); if (s) await loadSession(s); },
    async renameSession(id, title) { const s = await api.patchSession(id, { title }); set((st) => ({ sessions: st.sessions.map((x) => (x.id === id ? s : x)), session: st.session?.id === id ? s : st.session })); },
    async deleteSession(id) {
      try { await api.deleteSession(id); } catch (e) { get().notify(`Could not delete session: ${e instanceof Error ? e.message : e}`, "error"); return; }
      const sessions = get().sessions.filter((x) => x.id !== id); set({ sessions });
      if (get().session?.id === id) await loadSession(sessions[0] ?? null);
    },

    async setModel(name) {
      let sess = get().session;
      if (!sess && !get().project) {                                    // nothing to attach a model to yet (a fresh install, or after a reset): remember the choice and say so
        set({ pendingModel: { name } });
        get().notify(`${name === "auto" ? "Auto mode" : name} will be used for your first conversation. Open or create a project to begin.`);
        return;
      }
      if (!sess) { await get().newSession(); sess = get().session; }
      if (!sess) return;
      const s = await api.patchSession(sess.id, { model: name });
      await api.saveSettings({ default_model: name });
      set((st) => ({ session: s, sessions: st.sessions.map((x) => (x.id === s.id ? s : x)) }));
      void get().warmModel();                                           // unload the previous model, load this one (Auto resolves a real model per prompt: nothing to load)
      if (name === "auto") { set({ modelMeta: null }); return; }
      try { set({ modelMeta: await api.modelInfo(name, s.num_ctx ?? undefined) }); } catch (e) { set({ modelMeta: null }); get().notify(String(e instanceof Error ? e.message : e), "error"); }
    },
    async setCtx(n) {
      const sess = get().session; if (!sess) return;
      const s = await api.patchSession(sess.id, { num_ctx: n });
      await api.saveSettings({ default_num_ctx: n });
      set((st) => ({ session: s, sessions: st.sessions.map((x) => (x.id === s.id ? s : x)) }));
      void get().warmModel();                                           // a new context window reloads the model
      if (s.model && s.model !== "auto") try { set({ modelMeta: await api.modelInfo(s.model, n) }); } catch { /* keep old */ }
    },
    async refreshWorkspace() {
      const sid = get().session?.id;
      if (!sid) { set({ workspace: null }); return; }
      try { const w = await api.sessionWorkspace(sid); if (get().session?.id === sid) set({ workspace: w }); } catch { /* the button keeps what it last knew */ }
    },
    async setSessionFolder(target) {
      const sess = get().session;
      if (!sess) return;
      if (get().running) { get().notify("Zeus-Agent is working: wait for the answer, or stop it, before changing the folder.", "error"); return; }
      try {
        const r = await api.moveSession(sess.id, target);
        await get().openConversation(r.session);                                         // its project first (permissions, files), then the conversation
        get().notify(r.project.scratch ? "This conversation has no folder now: its files are saved in a folder of its own." : `This conversation now works in ${r.project.name} (${r.project.path}).`);
      } catch (e) { get().notify(`Could not change the folder: ${e instanceof Error ? e.message : e}`, "error"); }
    },
    async refreshLoaded() {
      try { set({ loaded: (await api.loadedModels()).models }); } catch { /* the status keeps what it last knew */ }
    },
    async warmModel() {
      const s = get().session;
      const seq = ++loadSeq;
      if (!s || !s.model || s.model === "auto") { set({ modelLoad: null }); return true; }
      const model = s.model;
      set({ modelLoad: { model, phase: "loading" } });
      const poll = setInterval(async () => {                              // the backend says whether it is still unloading the previous model or already loading this one
        try {
          const st = await api.loadState();
          if (seq === loadSeq && st.model === model && (st.phase === "unloading" || st.phase === "loading")) set({ modelLoad: { model, phase: st.phase, unloading: st.unloading } });
        } catch { /* the load request itself reports a real failure */ }
      }, 400);
      try {
        const r = await api.loadModel({ model, num_ctx: s.num_ctx ?? undefined });
        if (seq !== loadSeq) return false;
        set({ modelLoad: { model, phase: "ready", unloaded: r.unloaded, processor: r.processor, seconds: r.seconds } });
        void get().refreshLoaded();
        return true;
      } catch (e) {
        if (seq !== loadSeq) return false;
        set({ modelLoad: { model, phase: "error", error: e instanceof Error ? e.message : String(e) } });
        return false;
      } finally { clearInterval(poll); }
    },


    sendPrompt(text, skill) {
      if (!get().session) return;
      set((s) => ({ timeline: [...s.timeline, { kind: "user", text: skill ? `/${skill} ${text}` : text }], running: true }));
      sock?.send({ type: "prompt", content: text, ...(skill ? { skill } : {}) });
    },
    stop() { sock?.send({ type: "stop" }); },
    respond(id, decision) {
      sock?.send({ type: "permission_response", id, decision });
      set((s) => ({ pending: s.pending.filter((p) => p.id !== id) }));
    },

    async setMode(mode, custom) { const p = get().project; if (!p) return; set({ perms: await api.setPerms(p.id, mode, custom) }); },
    async refreshChanges() { const p = get().project; if (p) try { set({ changes: await api.changes(p.id) }); } catch { /* ignore */ } },
    async saveSettings(s) { set({ settings: await api.saveSettings(s) }); await Promise.all([get().refreshOllama(), get().refreshModels()]); },
  };
});
