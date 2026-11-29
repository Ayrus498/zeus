import type { ChangeEntry, Execution, ModelInfo, ModelMeta, OllamaStatus, Project, Session, TreeNode, Mode, Policy, Metrics, Catalog, DownloadRow, Overview, AutoPlan, AutoPreview, MissionRow, ConvertFormats, ConvertResult, Kit, KitItem, LibraryInfo, LibraryList, LibrarySearch, AboutInfo, ResetPlan, ResetReport, MemoryInfo, ContextInfo, CompactResult, ArenaOverview, ArenaFamily, ArenaHardware, ArenaFit, SavedState, ModelLoadResult, ModelLoadState, MemoryModel, OrchActivity, OrchDocFile, OrchListing, OrchDocument, OrchPending, OrchPipeline, OrchRunDetail, OrchRunSummary, OrchStudio, OrchView, SessionWorkspace, WebProbe, UsageSessions, UsageSessionData, Unchanged } from "./types";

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
    run: (pid: number, n: number, feedback = "") => req<{ session_id: number; stage: number }>(`/api/orchestrator/${pid}/stages/${n}/run` + pq(), "POST", { feedback }),
    approve: (pid: number, n: number) => req<OrchView>(`/api/orchestrator/${pid}/stages/${n}/approve` + pq(), "POST", {}),
    reset: (pid: number, n: number) => req<OrchView>(`/api/orchestrator/${pid}/stages/${n}/reset` + pq(), "POST", {}),
    change: (pid: number, text: string, from_stage?: number) => req<OrchView>(`/api/orchestrator/${pid}/change` + pq(), "POST", { text, from_stage }),
    runs: (pid: number) => req<{ current: string | null; runs: OrchRunSummary[] }>(`/api/orchestrator/${pid}/runs` + pq()),
    runDetail: (pid: number, rid: string) => req<OrchRunDetail>(`/api/orchestrator/${pid}/runs/${rid}` + pq()),
    exportReport: (pid: number, rid: string) => req<{ ok: boolean; path: string }>(`/api/orchestrator/${pid}/runs/${rid}/report/export` + pq(), "POST", {}),
  };
}

export interface Settings { home: string; ollama_url: string; default_model: string | null; default_num_ctx: number }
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
  saveKit: (kind: "agent" | "skill", b: { scope: "project" | "user"; project_id: number | null; name: string; description: string; instructions: string; model?: string | null; tools?: string[] }) =>
    req<KitItem>(kind === "agent" ? "/api/agents" : "/api/skills", "POST", b),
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
  orchWorkspace: () => req<OrchListing>("/api/orchestrator/workspace"),
  orchAddWorkspace: (path: string) => req<OrchListing>("/api/orchestrator/workspace", "PUT", { path }),
  orchRemoveWorkspace: (path: string) => req<OrchListing>("/api/orchestrator/workspace" + q({ path }), "DELETE"),
  orchAddProject: (b: { name?: string; path?: string; workspace?: string }) => req<OrchListing & { project: Project }>("/api/orchestrator/projects", "POST", b),
  orchAdopt: (pid: number) => req<OrchListing>(`/api/orchestrator/projects/${pid}/adopt`, "POST", {}),
  orchRelease: (pid: number) => req<OrchListing>(`/api/orchestrator/projects/${pid}/release`, "POST", {}),
  orchPending: () => req<OrchPending>("/api/orchestrator/pending"),
  orchCreatePipeline: (pid: number, name: string) => req<{ pipeline: OrchPipeline; pipelines: OrchPipeline[] }>(`/api/orchestrator/${pid}/pipelines`, "POST", { name }),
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
