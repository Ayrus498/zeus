import { useEffect, useState } from "react";
import { ArrowRight, Eye, Scissors, Wrench } from "lucide-react";
import { cn } from "../../lib/utils";
import { orchApi } from "../../services/api";
import type { OrchProcess } from "../../services/types";
import { stageTitle } from "./phaseUi";

const k = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}K` : String(n));

/** Per phase of the latest run: which models answered, the largest prompt against the model's window, what the token trimmer cut, and every switch to a stronger model with its reason. */
export function ProcessSection({ pid, pipeline, refresh, running }: { pid: number; pipeline: string; refresh: string; running: boolean }) {
  const [p, setP] = useState<OrchProcess | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { if (!running) return; const id = setInterval(() => setTick((n) => n + 1), 4000); return () => clearInterval(id); }, [running]);
  useEffect(() => {
    let live = true;
    orchApi(pipeline).process(pid).then((x) => live && setP(x)).catch(() => live && setP(null));
    return () => { live = false; };
  }, [pid, pipeline, refresh, tick]);
  if (!p || !p.stages.length) return <p className="px-3 py-2 text-[11px] text-muted" data-testid="orch-process-empty">The models and the context of each phase appear here once a phase has run.</p>;
  return (
    <ul className="space-y-1 px-3 py-2 text-xs" data-testid="orch-process">
      {p.stages.map((s) => {
        const use = s.window ? Math.min(100, Math.round((s.peak_tokens / s.window) * 100)) : 0;
        return (
          <li key={s.n} className="rounded-md border border-border p-2" data-testid={`orch-process-${s.n}`} data-escalated={s.escalations.length > 0} data-trimmed={s.trims > 0}>
            <div className="flex items-center gap-2"><span className="font-medium">{stageTitle(s.n)}</span>
              <span className="ml-auto truncate font-mono text-[11px] text-muted" data-testid={`orch-process-models-${s.n}`}>{s.models.join(" → ") || "no model"}</span></div>
            <div className="mt-1 flex items-center gap-2 text-[11px] text-muted">
              <span>{s.requests} {s.requests === 1 ? "request" : "requests"}</span>
              {s.window > 0 && <span className="flex flex-1 items-center gap-1.5" title={`The largest prompt was about ${s.peak_tokens.toLocaleString()} tokens of a ${s.window.toLocaleString()} window`}>
                <span className="h-1.5 w-24 overflow-hidden rounded-full bg-surface-2"><span className={cn("block h-full", use > 85 ? "bg-warn" : "bg-accent")} style={{ width: `${use}%` }} /></span>{k(s.peak_tokens)} of {k(s.window)}</span>}
              {s.trims > 0 && <span className="flex items-center gap-1 text-warn" data-testid={`orch-process-trim-${s.n}`} title="The run grew past the model's window: old steps were shortened or summarised"><Scissors size={11} />trimmed {s.trims}× (~{k(s.tokens_cut)} tokens cut)</span>}
            </div>
            {s.fix_rounds > 0 && (
              <div className="mt-1 flex items-start gap-1 text-[11px]" data-testid={`orch-process-fixes-${s.n}`} data-rounds={s.fix_rounds}>
                <Wrench size={11} className="mt-0.5 shrink-0 text-warn" /><span><span className="font-medium">Fix round {s.fix_rounds} of {s.fix_max}</span>{s.fix_reason && <span className="text-muted">: {s.fix_reason}</span>}</span></div>)}
            {s.review && (
              <div className={cn("mt-1 flex items-start gap-1 text-[11px]", s.review.applied === false ? "text-warn" : "text-muted")} data-testid={`orch-process-review-${s.n}`} data-applied={String(s.review.applied)}>
                <Eye size={11} className="mt-0.5 shrink-0" /><span><span className="font-medium">Second opinion ({s.review.model || "model"}): {s.review.applied === false ? "sent the change back" : s.review.applied ? "the change does what was asked" : "no clear verdict"}</span>
                  {s.review.applied === false && s.review.reason && <span className="text-muted">: {s.review.reason}</span>}</span></div>)}
            {s.escalations.map((e, i) => (
              <div key={i} className="mt-1 flex items-start gap-1 text-[11px] text-accent" data-testid={`orch-process-escalation-${s.n}`}>
                <ArrowRight size={11} className="mt-0.5 shrink-0" /><span>Switched from <span className="font-mono">{e.from}</span> to the stronger <span className="font-mono">{e.to}</span>: <span className="text-muted">{e.reason}</span></span></div>))}
          </li>);
      })}
    </ul>
  );
}
