import type { OrchProcess, LogPage, OrchPlan, OrchHistory, OrchRestore, ChangeEntry, Execution, ModelInfo, ModelMeta, OllamaStatus, Project, Session, TreeNode, Mode, Policy, Metrics, Catalog, DownloadRow, Overview, AutoPlan, AutoPreview, MissionRow, ConvertFormats, ConvertResult, Kit, KitItem, LibraryInfo, LibraryList, LibrarySearch, AboutInfo, ResetPlan, ResetReport, MemoryInfo, ContextInfo, CompactResult, ArenaOverview, ArenaFamily, ArenaHardware, ArenaFit, SavedState, ModelLoadResult, ModelLoadState, MemoryModel, MemoryTarget, DeployView, DebugView, ConsolePage, LaunchResult, LaunchView, SkillDraft, SkillPreview, OrchActivity, OrchDocFile, OrchListing, OrchDocument, OrchPending, OrchPipeline, OrchRunDetail, OrchRunSummary, OrchStudio, OrchView, SessionWorkspace, WebProbe, UsageSessions, UsageSessionData, Unchanged } from "./types";

export const API = (import.meta.env.VITE_ZEUS_API as string | undefined) ?? "http://127.0.0.1:8765";
export const WS = API.replace(/^http/, "ws");

async function req<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const r = await fetch(API + path, { method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* keep */ }
    throw new Error(msg);
  }
  return r.json();
}
const q = (o: Record<string, string | number | undefined>) =>
  "?" + Object.entries(o).filter(([, v]) => v !== undefined).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

/** Upload a document (raw body) and get Markdown back; conversion happens in the backend with MarkItDown. */
async function convertFile(file: File): Promise<ConvertResult> {
  const r = await fetch(`${API}/api/convert?filename=${encodeURIComponent(file.name)}`, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* keep */ }
    throw new Error(msg);
  }
  return r.json();
}

/** The calls that work on one pipeline of a project (`main` is the first one every project has). */
export function orchApi(pl: string) {
  const pq = (o: Record<string, string | number | undefined> = {}) => q({ ...o, pipeline: pl === "main" ? undefined : pl });
  return {
    files: (pid: number) => req<{ files: OrchDocFile[] }>(`/api/orchestrator/${pid}/files` + pq()),
    file: (pid: number, name: string) => req<{ name: string; text: string }>(`/api/orchestrator/${pid}/file` + pq({ name })),
    view: (pid: number) => req<OrchView>(`/api/orchestrator/${pid}` + pq()),
    setup: (pid: number, b: { request?: string; models?: Record<string, string>; test_command?: string; auto_proceed?: boolean }) => req<OrchView>(`/api/orchestrator/${pid}/setup` + pq(), "PUT", b),
    doc: (pid: number, n: number) => req<OrchDocument>(`/api/orchestrator/${pid}/docs/${n}` + pq()),
    saveDoc: (pid: number, n: number, text: string) => req<OrchView>(`/api/orchestrator/${pid}/docs/${n}` + pq(), "PUT", { text }),
    console: (pid: number, o: { stage?: number; after?: number; before?: number; limit?: number } = {}) => req<ConsolePage>(`/api/orchestrator/${pid}/console` + pq({ ...o })),
    stop: (pid: number) => req<OrchView>(`/api/orchestrator/${pid}/stop` + pq(), "POST", {}),
    run: (pid: number, n: number, feedback = "") => req<{ session_id: number; stage: number }>(`/api/orchestrator/${pid}/stages/${n}/run` + pq(), "POST", { feedback }),
    approve: (pid: number, n: number) => req<OrchView>(`/api/orchestrator/${pid}/stages/${n}/approve` + pq(), "POST", {}),
    reset: (pid: number, n: number) => req<OrchView>(`/api/orchestrator/${pid}/stages/${n}/reset` + pq(), "POST", {}),
    change: (pid: number, text: string, from_stage?: number) => req<OrchView>(`/api/orchestrator/${pid}/change` + pq(), "POST", { text, from_stage }),
    runs: (pid: number) => req<{ current: string | null; runs: OrchRunSummary[] }>(`/api/orchestrator/${pid}/runs` + pq()),
    runDetail: (pid: number, rid: string) => req<OrchRunDetail>(`/api/orchestrator/${pid}/runs/${rid}` + pq()),
    launchView: (pid: number) => req<LaunchView>(`/api/orchestrator/${pid}/launch` + pq()),
    launch: (pid: number) => req<LaunchResult>(`/api/orchestrator/${pid}/launch` + pq(), "POST", {}),
    launchStop: (pid: number) => req<LaunchView & { stopped: boolean }>(`/api/orchestrator/${pid}/launch` + pq(), "DELETE"),
    launchSet: (pid: number, b: { kind?: string | null; command?: string | null; port?: number | null; reset?: boolean }) => req<LaunchView>(`/api/orchestrator/${pid}/launch` + pq(), "PUT", b),
    prompt: (pid: number, text: string, stage?: number | null, intent?: string) => req<{ intent: "request" | "feedback" | "change" | "debug"; via: string; pipeline: string; stage?: number }>(`/api/orchestrator/${pid}/prompt` + pq(), "POST", { text, stage: stage ?? null, intent: intent ?? null }),
    obsidian: (pid: number, file?: string | null) => req<{ ok: boolean; uri: string; vault: string }>(`/api/orchestrator/${pid}/obsidian` + pq(), "POST", { file: file ?? null }),
    debugView: (pid: number) => req<DebugView>(`/api/orchestrator/${pid}/debug` + pq()),
    debugSend: (pid: number, text: string) => req<{ id: string; session_id: number }>(`/api/orchestrator/${pid}/debug` + pq(), "POST", { text }),
    deployView: (pid: number) => req<DeployView>(`/api/orchestrator/${pid}/deploy` + pq()),
    deployPrepare: (pid: number) => req<{ session_id: number; stage: number }>(`/api/orchestrator/${pid}/deploy/prepare` + pq(), "POST", {}),
    deploySet: (pid: number, command: string) => req<DeployView>(`/api/orchestrator/${pid}/deploy` + pq(), "PUT", { command }),
    deployRun: (pid: number) => req<{ ok: boolean; terminal: string; command: string }>(`/api/orchestrator/${pid}/deploy/run` + pq(), "POST", {}),
    events: (pid: number, o: { names?: string; after?: number; limit?: number; tail?: boolean } = {}) => req<LogPage>(`/api/orchestrator/${pid}/events` + pq({ names: o.names, after: o.after ? String(o.after) : undefined, limit: o.limit ? String(o.limit) : undefined, tail: o.tail ? "true" : undefined })),
    process: (pid: number) => req<OrchProcess>(`/api/orchestrator/${pid}/process` + pq()),
    plan: (pid: number) => req<OrchPlan>(`/api/orchestrator/${pid}/plan` + pq()),
    history: (pid: number) => req<OrchHistory>(`/api/orchestrator/${pid}/history` + pq()),
    restore: (pid: number, mark: number) => req<OrchRestore>(`/api/orchestrator/${pid}/history/${mark}/restore` + pq(), "POST", {}),
    exportReport: (pid: number, rid: string) => req<{ ok: boolean; path: string }>(`/api/orchestrator/${pid}/runs/${rid}/report/export` + pq(), "POST", {}),
  };
}

export interface Settings { home: string; ollama_url: string; default_model: string | null; default_num_ctx: number; sandbox?: "bwrap" | "off" }
export interface PermInfo { mode: Mode; custom: Record<string, Policy>; policy: Record<string, Policy> }

export const api = {
  health: () => req<{ ok: boolean }>("/api/health"),
  settings: () => req<Settings>("/api/settings"),
  saveSettings: (s: Partial<Settings>) => req<Settings>("/api/settings", "PUT", s),
  ollama: () => req<OllamaStatus>("/api/ollama/status"),
  autoPlan: () => req<AutoPlan>("/api/auto/plan"),
  autoPreview: (prompt: string, last_model?: string | null) => req<AutoPreview>("/api/auto/preview", "POST", { prompt, last_model }),
  autoPins: (b: { code?: string; think?: string; clear?: string[] }) => req<{ code: string | null; think: string | null }>("/api/auto/pins", "PUT", b),
  convertFormats: () => req<ConvertFormats>("/api/convert/formats"),
  convertFile,
  kit: (project_id?: number | null) => req<Kit>("/api/kit" + (project_id != null ? q({ project_id }) : "")),
  saveKit: (kind: "agent" | "skill", b: { scope: "project" | "user"; project_id: number | null; name: string; description: string; instructions: string; model?: string | null; tools?: string[]; overwrite?: boolean; triggers?: string[]; tags?: string[]; applies_to?: string[] }) =>
    req<KitItem>(kind === "agent" ? "/api/agents" : "/api/skills", "POST", b),
  skillSettings: (auto_skills: boolean) => req<{ auto_skills: boolean }>("/api/kit/settings", "PUT", { auto_skills }),
  learningSettings: (learning: boolean) => req<{ learning: boolean }>("/api/kit/settings", "PUT", { learning }),
  skillPreview: (prompt: string, project_id?: number | null) => req<SkillPreview>("/api/skills/preview" + q({ prompt, project_id: project_id ?? undefined })),
  generateSkill: (b: { description?: string; project_id?: number | null; session_id?: number | null; model?: string | null }) =>
    req<{ draft: SkillDraft; warnings: string[]; model: string; raw: string }>("/api/skills/generate", "POST", b),
  memoryTargets: () => req<Record<"user" | "notes", MemoryTarget>>("/api/memory"),
  putMemoryTarget: (target: "user" | "notes", b: { text?: string; note?: string }) => req<MemoryTarget>(`/api/memory/${target}`, "PUT", b),
  deleteKit: (kind: "agent" | "skill", scope: string, slug: string, project_id?: number | null) =>
    req<{ ok: boolean }>(`/api/${kind}s/${scope}/${slug}` + (project_id != null ? q({ project_id }) : ""), "DELETE"),
  convertInstall: () => req<ConvertFormats>("/api/convert/install", "POST"),
  catalog: () => req<Catalog>("/api/ollama/catalog"),
  overview: () => req<Overview>("/api/ollama/overview"),
  pullModel: (model: string) => req<DownloadRow>("/api/ollama/pull", "POST", { model }),
  cancelDownload: (id: number) => req<{ ok: boolean }>(`/api/ollama/downloads/${id}/cancel`, "POST"),
  dismissDownload: (id: number) => req<{ ok: boolean }>(`/api/ollama/downloads/${id}`, "DELETE"),
  about: () => req<AboutInfo>("/api/about"),
  library: (family: string, refresh = false) => req<LibraryInfo>(`/api/ollama/library/${family.split("/").map(encodeURIComponent).join("/")}` + q({ refresh: refresh ? "true" : undefined })),
  libraryList: (refresh = false) => req<LibraryList>("/api/ollama/library" + q({ refresh: refresh ? "true" : undefined })),
  searchLibrary: (query: string) => req<LibrarySearch>("/api/ollama/search" + q({ q: query })),
  deleteModel: (model: string) => req<{ ok: boolean }>("/api/ollama/delete", "POST", { model }),
  unloadModel: (model: string) => req<{ ok: boolean }>("/api/ollama/unload", "POST", { model }),
  openUrl: (url: string) => req<{ ok: boolean }>("/api/open-url", "POST", { url }),
  metrics: () => req<Metrics>("/api/metrics"),
  models: () => req<ModelInfo[]>("/api/models"),
  loadModel: (b: { model: string; num_ctx?: number }) => req<ModelLoadResult>("/api/models/load", "POST", b),
  loadState: () => req<ModelLoadState>("/api/models/load-state"),
  usageSessions: (since?: string) => req<UsageSessions | Unchanged>("/api/usage/sessions" + q({ since })),
  usageExportText: async (session?: number): Promise<string> => {                      // the export as text (the file the Import button reads)
    const r = await fetch(API + "/api/usage/export" + q({ session }));
    if (!r.ok) throw new Error(r.status === 404 ? "That conversation no longer exists." : r.statusText);
    return r.text();
  },
  usageSession: (id: number, since?: string) => req<UsageSessionData | Unchanged>(`/api/usage/sessions/${id}` + q({ since })),
  browserProbe: (url: string) => req<WebProbe>("/api/browser/probe" + q({ url })),
  browserOpenExternal: (url: string) => req<{ ok: boolean }>("/api/browser/open-external", "POST", { url }),
  orchListing: () => req<OrchListing>("/api/orchestrator/projects"),                                                             // the Orchestrator projects and the normal projects that could join
  orchAddProject: (b: { name?: string; path?: string; parent?: string }) => req<OrchListing & { project: Project }>("/api/orchestrator/projects", "POST", b),
  orchAdopt: (pid: number) => req<OrchListing>(`/api/orchestrator/projects/${pid}/adopt`, "POST", {}),
  orchDeleteProject: (pid: number, deleteFiles: boolean) => req<OrchListing>(`/api/orchestrator/projects/${pid}` + (deleteFiles ? "?delete_files=true" : ""), "DELETE"),
  orchApproveMerge: (pid: number, pipeline: string) => req<{ merge: import("./types").OrchMerge }>(`/api/orchestrator/${pid}/merge/approve?pipeline=${encodeURIComponent(pipeline)}`, "POST", {}),
  orchRelease: (pid: number) => req<OrchListing>(`/api/orchestrator/projects/${pid}/release`, "POST", {}),
  orchPending: () => req<OrchPending>("/api/orchestrator/pending"),
  orchDeletePipeline: (pid: number, plid: string) => req<{ pipelines: OrchPipeline[] }>(`/api/orchestrator/${pid}/pipelines/${plid}`, "DELETE"),
  orchStudio: () => req<OrchStudio>("/api/orchestrator/studio"),
  orchActivity: (o: { creations?: boolean; project?: number; pipeline?: string; limit?: number } = {}) =>
    req<{ events: OrchActivity[] }>("/api/orchestrator/studio/activity" + q({ creations: o.creations ? "true" : undefined, project: o.project, pipeline: o.pipeline, limit: o.limit })),
  osApps: (pid: number, path: string) => req<{ apps: { id: string; name: string }[] }>(`/api/projects/${pid}/os/apps` + q({ path })),
  osAction: (pid: number, path: string, action: "open" | "reveal" | "app", app?: string) => req<{ ok: boolean }>(`/api/projects/${pid}/os`, "POST", { path, action, app }),
  fsOp: (pid: number, op: "delete" | "rename" | "create_file" | "create_folder", path: string, to?: string) =>
    req<{ ok: boolean; path: string; trashed?: boolean }>(`/api/projects/${pid}/fs`, "POST", { op, path, to }),
  sessionWorkspace: (sid: number) => req<SessionWorkspace>(`/api/sessions/${sid}/workspace`),
  moveSession: (sid: number, b: { project_id?: number | null; path?: string }) => req<{ project: Project; session: Session }>(`/api/sessions/${sid}/project`, "PUT", b),
  recentSessions: () => req<Session[]>("/api/sessions"),
  loadedModels: () => req<{ models: MemoryModel[] }>("/api/models/loaded"),
  modelInfo: (name: string, num_ctx?: number) => req<ModelMeta>("/api/models/info" + q({ name, num_ctx })),
  arena: (refresh = false, ctx = 8192) => req<ArenaOverview>("/api/arena" + q({ refresh: refresh ? "true" : undefined, ctx })),
  arenaFamily: (family: string, ctx = 8192) => req<ArenaFamily>(`/api/arena/family/${encodeURIComponent(family).replace(/%2F/g, "/")}` + q({ ctx })),
  arenaDetail: (repo: string, ctx = 8192) => req<{ hardware: ArenaHardware; fit: ArenaFit }>("/api/arena/detail" + q({ repo, ctx })),
  memory: (pid: number) => req<MemoryInfo>(`/api/projects/${pid}/memory`),
  putMemory: (pid: number, text: string) => req<MemoryInfo>(`/api/projects/${pid}/memory`, "PUT", { text }),
  addMemoryNote: (pid: number, note: string) => req<MemoryInfo & { line: string; added: boolean }>(`/api/projects/${pid}/memory/note`, "POST", { note }),
  context: (sid: number) => req<ContextInfo>(`/api/sessions/${sid}/context`),
  compact: (sid: number) => req<CompactResult>(`/api/sessions/${sid}/compact`, "POST"),
  resetSummary: (sid: number) => req<ContextInfo>(`/api/sessions/${sid}/summary`, "DELETE"),
  resetPlan: () => req<ResetPlan>("/api/reset"),
  reset: (items: string[], confirm: string) => req<ResetReport>("/api/reset", "POST", { items, confirm }),
  openSession: (id: number) => req<{ ok: boolean }>(`/api/sessions/${id}/open`, "POST"),
  savedState: () => req<SavedState>("/api/state"),
  projects: () => req<Project[]>("/api/projects"),
  addProject: (path: string) => req<Project>("/api/projects", "POST", { path }),
  createProject: (parent: string, name: string) => req<Project>("/api/projects/create", "POST", { parent, name }),
  removeProject: (id: number) => req<{ ok: boolean }>(`/api/projects/${id}`, "DELETE"),
  openProject: (id: number) => req<Project>(`/api/projects/${id}/open`, "POST"),
  pickFolder: () => req<{ path: string | null }>("/api/pick-folder", "POST"),
  saveFile: (pid: number, b: { path: string; content: string; session_id?: number | null; overwrite?: boolean }) => req<{ ok: boolean; path: string; bytes: number; overwritten: boolean }>(`/api/projects/${pid}/files`, "POST", b),
  tree: (id: number, rel = "") => req<TreeNode[]>(`/api/projects/${id}/tree` + q({ rel })),
  file: (id: number, path: string) => req<{ content: string }>(`/api/projects/${id}/file` + q({ path })),
  fileDiff: (id: number, path: string) => req<{ path: string; diff: string; source: "agent" | "git" | "new" | "none"; note: string }>(`/api/projects/${id}/file/diff` + q({ path })),
  changes: (id: number) => req<ChangeEntry[]>(`/api/projects/${id}/changes`),
  changeDiff: (id: number, path: string) => req<{ before: string; after: string; status: string }>(`/api/projects/${id}/changes/diff` + q({ path })),
  getPerms: (id: number) => req<PermInfo>(`/api/projects/${id}/permissions`),
  setPerms: (id: number, mode: Mode, custom?: Record<string, Policy>) => req<PermInfo>(`/api/projects/${id}/permissions`, "PUT", { mode, custom }),
  sessions: (project_id?: number) => req<Session[]>("/api/sessions" + q({ project_id })),
  createSession: (b: { project_id: number | null; agent?: string | null; model?: string | null; num_ctx?: number | null }) => req<Session>("/api/sessions", "POST", b),
  patchSession: (id: number, b: Partial<Pick<Session, "title" | "model" | "num_ctx">>) => req<Session>(`/api/sessions/${id}`, "PATCH", b),
  deleteSession: (id: number) => req<{ ok: boolean }>(`/api/sessions/${id}`, "DELETE"),
  missions: (id: number) => req<MissionRow[]>(`/api/sessions/${id}/missions`),
  messages: (id: number) => req<Array<{ role: string; agent: string; content: string; tool_calls: Array<{ function: { name: string; arguments: Record<string, unknown> } }> | null; tool_name: string | null }>>(`/api/sessions/${id}/messages`),
  executions: (project_id: number) => req<Execution[]>("/api/executions" + q({ project_id })),
};
