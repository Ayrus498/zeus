import { modelsOf } from "./format";
import type { UsageSessionData, UsageSessions, UsageStat, UsageSummary, UsageTurn } from "../../services/types";

/** The usage export: one JSON document with every model call of the chosen conversations (backend/app/agents/usagelog.py `export`). The window's Import loads it again to
 *  draw the same charts, on this or another computer. Nothing is written to the database: an imported file is only looked at. */
export const FORMAT = "zeus-usage";
export const VERSION = 1;
export const MAX_BYTES = 60 * 1024 * 1024;
export const MAX_SESSIONS = 1000;
export const MAX_TURNS = 50_000;

export type FileTurn = Omit<UsageTurn, "id">;
export interface FileSession { id: number; title: string; model: string | null; num_ctx: number | null; created: number; updated: number; input_tokens: number; output_tokens: number;
  project: string | null; has_folder: boolean; turns: FileTurn[] }
export interface UsageFile { format: typeof FORMAT; version: number; exported: number; app_version: string | null; scope: "session" | "all"; sessions: FileSession[] }
export type Parsed = { ok: true; file: UsageFile } | { ok: false; error: string };

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
const int = (v: unknown): number => Math.round(num(v) ?? 0);
const str = (v: unknown, max = 300): string | null => (typeof v === "string" ? v.slice(0, max) : null);

function turn(v: unknown): FileTurn | null {
  if (!isObj(v)) return null;
  return { created: num(v.created) ?? 0, model: str(v.model, 200), ctx: num(v.ctx), prompt_tokens: int(v.prompt_tokens), completion_tokens: int(v.completion_tokens),
    first_token_ms: num(v.first_token_ms), total_ms: int(v.total_ms), load_ms: num(v.load_ms), prompt_eval_ms: num(v.prompt_eval_ms), eval_ms: num(v.eval_ms),
    tokens_per_sec: num(v.tokens_per_sec), tool_calls: int(v.tool_calls) };
}

/** Read and check an exported file. Everything is coerced to the shapes the charts expect (numbers, short strings), so a hand-edited or damaged file cannot break the window. */
export function parseUsageFile(text: string): Parsed {
  if (text.length > MAX_BYTES) return { ok: false, error: `The file is larger than ${MAX_BYTES / 1024 / 1024} MB.` };
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { return { ok: false, error: "This is not a JSON file." }; }
  if (!isObj(raw) || raw.format !== FORMAT) return { ok: false, error: "This is not a Zeus-Agent token usage export (the file does not say format \"zeus-usage\")." };
  const version = num(raw.version) ?? 0;
  if (version < 1) return { ok: false, error: "The file has no usable version number." };
  if (version > VERSION) return { ok: false, error: `The file is version ${version}, made by a newer Zeus-Agent. Update Zeus-Agent to open it.` };
  if (!Array.isArray(raw.sessions)) return { ok: false, error: "The file has no list of conversations." };
  if (raw.sessions.length > MAX_SESSIONS) return { ok: false, error: `The file has more than ${MAX_SESSIONS} conversations.` };
  const sessions: FileSession[] = [];
  for (const [i, s] of raw.sessions.entries()) {
    if (!isObj(s) || !Array.isArray(s.turns)) return { ok: false, error: `Conversation ${i + 1} of the file is damaged.` };
    if (s.turns.length > MAX_TURNS) return { ok: false, error: `Conversation ${i + 1} has more than ${MAX_TURNS} model calls.` };
    const turns = s.turns.map(turn).filter((t): t is FileTurn => t !== null);
    sessions.push({ id: Math.round(num(s.id) ?? i + 1), title: str(s.title) ?? "Conversation", model: str(s.model, 200), num_ctx: num(s.num_ctx), created: num(s.created) ?? 0, updated: num(s.updated) ?? 0,
      input_tokens: int(s.input_tokens), output_tokens: int(s.output_tokens), project: str(s.project, 200), has_folder: s.has_folder !== false && !!s.project, turns });
  }
  return { ok: true, file: { format: FORMAT, version, exported: num(raw.exported) ?? 0, app_version: str(raw.app_version, 40), scope: raw.scope === "session" ? "session" : "all", sessions } };
}

const avg = (v: number[]) => (v.length ? Math.round((v.reduce((a, b) => a + b, 0) / v.length) * 10) / 10 : null);
const pct = (v: number[], p: number) => { if (!v.length) return null; const s = [...v].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.round(p * (s.length - 1)))]; };
const median = (v: number[]) => { if (!v.length) return null; const s = [...v].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const stat = (v: number[]): UsageStat => ({ avg: avg(v), median: median(v), p95: pct(v, 0.95), max: v.length ? Math.max(...v) : null });

/** The same summary the backend computes for a live conversation (backend/app/agents/usagelog.py `session`). */
export function summarize(turns: FileTurn[], s: Pick<FileSession, "input_tokens" | "output_tokens">): UsageSummary {
  const i = turns.reduce((a, t) => a + t.prompt_tokens, 0), o = turns.reduce((a, t) => a + t.completion_tokens, 0);
  const speeds = turns.map((t) => t.tokens_per_sec).filter((x): x is number => x != null);
  return { turns: turns.length, recorded_input: i, recorded_output: o, busy_ms: turns.reduce((a, t) => a + t.total_ms, 0),
    first_token_ms: stat(turns.map((t) => t.first_token_ms).filter((x): x is number => x != null)), total_ms: stat(turns.map((t) => t.total_ms)),
    tokens_per_sec: { avg: avg(speeds), max: speeds.length ? Math.max(...speeds) : null }, partial: s.input_tokens + s.output_tokens > i + o };
}

/** The picker and the "all conversations" page, drawn from the file. */
export function toList(file: UsageFile): UsageSessions {
  const sessions = [...file.sessions].sort((a, b) => b.updated - a.updated).map((s) => ({ id: s.id, title: s.title, model: s.model, created: s.created, updated: s.updated,
    input_tokens: s.input_tokens, output_tokens: s.output_tokens, project: s.project, has_folder: s.has_folder, turns: s.turns.length, models: modelsOf(s.turns) }));
  return { version: `file:${file.exported}`, sessions, totals: { input_tokens: sessions.reduce((a, s) => a + s.input_tokens, 0), output_tokens: sessions.reduce((a, s) => a + s.output_tokens, 0), sessions: sessions.length } };
}

/** One conversation of the file, in the shape the live window gets from the backend. */
export function toDetail(file: UsageFile, id: number): UsageSessionData | null {
  const s = file.sessions.find((x) => x.id === id);
  if (!s) return null;
  return { version: `file:${file.exported}:${id}`, truncated: false, summary: summarize(s.turns, s), models: modelsOf(s.turns), turns: s.turns.map((t, i) => ({ ...t, id: i + 1 })),
    session: { id: s.id, title: s.title, model: s.model, num_ctx: s.num_ctx, created: s.created, updated: s.updated, input_tokens: s.input_tokens, output_tokens: s.output_tokens } };
}

/** Save text as a file through the browser's download (what the Export button does). */
export function downloadText(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
