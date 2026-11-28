import { useEffect } from "react";
import { CheckCircle2, Circle, Loader2, TriangleAlert } from "lucide-react";
import { useApp } from "../../stores/app";
import { fmtBytes, fmtCtx } from "../../lib/utils";
import type { MemoryModel, ModelLoadView } from "../../services/types";

const POLL_MS = 10_000;

/** The sentence for the unfinished phases of loading a model (exported for tests). */
export function loadText(m: ModelLoadView): string {
  if (m.phase === "unloading") return `Unloading ${m.unloading?.length ? m.unloading.join(", ") : "the previous model"} from memory…`;
  if (m.phase === "loading") return `Loading ${m.model} into GPU/CPU memory… not ready for prompts yet`;
  if (m.phase === "ready") return `${m.model} is ready${m.processor ? ` · ${m.processor}` : ""}${m.seconds != null ? ` · loaded in ${m.seconds.toFixed(1)}s` : ""}`;
  return `Could not load ${m.model}: ${m.error ?? "unknown error"}`;
}

/** The facts shown once a model is settled, one labelled field each, in a fixed order so the line reads the same every time. */
export function statFields(m: MemoryModel, ctx: number | null, seconds?: number | null): Array<[string, string]> {
  const out: Array<[string, string]> = [];
  if (m.processor) out.push(["Runs on", m.processor]);
  if (m.size) out.push(["Size", fmtBytes(m.size)]);
  const c = m.context_length ?? ctx;
  if (c) out.push(["Context", fmtCtx(c)]);
  if (seconds != null) out.push(["Loaded in", `${seconds.toFixed(1)}s`]);
  return out;
}

const Field = ({ k, v }: { k: string; v: string }) => <span className="whitespace-nowrap text-muted">{k} <span className="font-medium text-foreground">{v}</span></span>;

/** One status line under the model dropdown, always there: progress while a model unloads/loads, its stats once it is in memory, "not loaded" otherwise.
 *  You can keep typing while it loads; Enter waits for it (see PromptInput). */
export function ModelLoadStatus() {
  const { session, modelLoad: m, loaded, warmModel, refreshLoaded, modelState } = useApp();
  const phase = m?.phase;
  useEffect(() => {                                           // what is really in memory changes without us (Ollama frees an idle model after a few minutes)
    void refreshLoaded();
    const t = setInterval(() => { if (document.visibilityState === "visible") void refreshLoaded(); }, POLL_MS);
    return () => clearInterval(t);
  }, [session?.id, session?.model, phase, modelState]);          // eslint-disable-line react-hooks/exhaustive-deps
  const model = session?.model;
  const row = "mt-1.5 flex min-h-[18px] w-full flex-wrap items-center gap-x-3 gap-y-0.5 pl-5 text-xs";       // pl-5: starts under the model dropdown, past its icon
  if (!session || !model) return (
    <div className={row} data-testid="model-load-status" data-phase="none"><Circle size={12} className="shrink-0 text-muted" /><span className="text-muted">No model selected</span></div>);
  if (m && (m.phase === "loading" || m.phase === "unloading")) return (
    <div className={row} role="status" aria-live="polite" data-testid="model-load-status" data-phase={m.phase}>
      <Loader2 size={12} className="shrink-0 animate-spin text-accent" />
      <span className="text-muted">{loadText(m)}</span>
      <span className="relative h-1 w-28 shrink-0 overflow-hidden rounded bg-surface-2" aria-hidden><span className="zeus-indeterminate absolute inset-y-0 w-1/3 rounded bg-accent" /></span>
    </div>);
  if (m?.phase === "error") return (
    <div className={row} role="status" data-testid="model-load-status" data-phase="error">
      <TriangleAlert size={12} className="shrink-0 text-danger" />
      <span className="text-danger">{loadText(m)}</span>
      <button type="button" onClick={() => void warmModel()} className="cursor-pointer text-accent hover:underline" data-testid="model-load-retry">Retry</button>
    </div>);

  if (model === "auto") {
    const names = (loaded ?? []).map((x) => x.name);
    return (
      <div className={row} role="status" data-testid="model-load-status" data-phase="auto">
        <Circle size={12} className="shrink-0 text-accent" />
        <span className="font-medium">Auto mode</span>
        <span className="text-muted">{names.length ? `in memory now: ${names.join(", ")}` : "no model in memory yet: one loads for each prompt"}</span>
      </div>);
  }
  const cur = loaded?.find((x) => x.name === model);
  if (loaded === null) return <div className={row} data-testid="model-load-status" data-phase="unknown"><span className="text-muted">Checking what is in memory…</span></div>;
  if (!cur) return (
    <div className={row} role="status" data-testid="model-load-status" data-phase="idle">
      <Circle size={12} className="shrink-0 text-muted" />
      <span className="font-mono font-medium">{model}</span>
      <span className="text-muted">not loaded · loads with your first prompt</span>
      <button type="button" onClick={() => void warmModel()} className="cursor-pointer text-accent hover:underline" data-testid="model-load-now">Load now</button>
    </div>);
  const fields = statFields(cur, session.num_ctx, m?.phase === "ready" && m.model === model ? m.seconds : null);
  return (
    <div className={row} role="status" data-testid="model-load-status" data-phase="ready">
      <CheckCircle2 size={12} className="shrink-0 text-ok" />
      <span className="font-mono font-medium">{model}</span>
      <span className="text-ok">loaded</span>
      {fields.map(([k, v]) => <Field key={k} k={k} v={v} />)}
    </div>);
}
