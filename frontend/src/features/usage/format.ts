import type { UsageModel, UsageSessionRow, UsageTurn } from "../../services/types";

/** 340 -> "340 ms", 2340 -> "2.34 s", 83000 -> "1m 23s". */
export function fmtMs(ms?: number | null): string {
  if (ms == null || !Number.isFinite(ms)) return "–";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
  const m = Math.floor(ms / 60_000);
  if (m < 60) return `${m}m ${Math.round((ms % 60_000) / 1000)}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}
export const fmtSpeed = (v?: number | null) => (v == null || !Number.isFinite(v) ? "–" : `${v.toFixed(v < 10 ? 1 : 0)} tok/s`);
export const fmtTok = (n?: number | null) => (n == null ? "–" : n >= 10_000_000 ? `${(n / 1e6).toFixed(0)}M` : n >= 1_000_000 ? `${(n / 1e6).toFixed(2)}M` : n.toLocaleString());
/** An axis label: 1500 -> "1.5k". */
export const fmtAxis = (n: number) => (n >= 1_000_000 ? `${+(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${+(n / 1000).toFixed(1)}k` : String(+n.toFixed(n < 10 ? 1 : 0)));
export const fmtClock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const fmtStamp = (t: number) => new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

/** Where one model call's time went: loading the model, reading the prompt, writing the answer, and the rest (waiting, tool-call parsing, transfer). Never negative. */
export function timeBreakdown(t: UsageTurn): { load: number; prompt: number; generation: number; other: number } {
  const load = t.load_ms ?? 0, prompt = t.prompt_eval_ms ?? 0, generation = t.eval_ms ?? 0;
  return { load, prompt, generation, other: Math.max(0, t.total_ms - load - prompt - generation) };
}

/** Running total of tokens (prompt + answer) after each call. */
export function cumulativeTokens(turns: UsageTurn[]): number[] {
  let sum = 0;
  return turns.map((t) => (sum += t.prompt_tokens + t.completion_tokens));
}

/** A y-axis ceiling that lands on a round number: 0.8 -> 1, 130 -> 150, 4210 -> 5000. */
export function niceMax(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v)), f = v / p;
  return (f <= 1 ? 1 : f <= 1.5 ? 1.5 : f <= 2 ? 2 : f <= 3 ? 3 : f <= 5 ? 5 : f <= 7.5 ? 7.5 : 10) * p;
}

/** The picker's label for a conversation: "title · folder · 1,234 tokens" (a conversation with no folder has no folder part). */
export function sessionLabel(s: UsageSessionRow): string {
  const t = s.title === "New session" ? (s.has_folder ? "New session" : "New chat") : s.title;
  return [t, s.project, `${fmtTok(s.input_tokens + s.output_tokens)} tokens`, modelsText(s.models)].filter(Boolean).join(" · ");
}

/** The models that generated a conversation, most used first ("qwen3:8b, llama3.2:3b"); "" when no call is recorded. */
export function modelsText(models: UsageModel[] | undefined): string {
  return (models ?? []).map((m) => m.model ?? "unknown model").join(", ");
}

/** The models of a list of calls (for a usage file that was exported by a version that did not list them): most calls first. */
export function modelsOf(turns: { model: string | null; prompt_tokens: number; completion_tokens: number }[]): UsageModel[] {
  const by = new Map<string | null, UsageModel>();
  for (const t of turns) {
    const m = by.get(t.model) ?? { model: t.model, calls: 0, input: 0, output: 0 };
    m.calls += 1; m.input += t.prompt_tokens; m.output += t.completion_tokens;
    by.set(t.model, m);
  }
  return [...by.values()].sort((a, b) => b.calls - a.calls);
}

/** The newest `n` items (the charts show the last 200 calls: more would be unreadable and slow). */
export const lastN = <T,>(items: T[], n: number): T[] => (items.length > n ? items.slice(items.length - n) : items);
