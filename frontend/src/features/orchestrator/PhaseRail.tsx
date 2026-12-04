import { Check } from "lucide-react";
import { cn } from "../../lib/utils";
import type { OrchStage } from "../../services/types";
import { LOOK, PHASES, pipelinePercent } from "./phaseUi";
import { ICON } from "./StageCard";

/** The pipeline at a glance: the seven phases as a row of steps joined by a line that fills as phases are approved. Click one to select it and bring its card into view. */
export function PhaseRail({ stages, selected, onSelect }: { stages: OrchStage[]; selected: number; onSelect(n: number): void }) {
  const pct = pipelinePercent(stages.map((s) => s.status));
  return (
    <nav className="sticky top-0 z-10 -mx-4 border-b border-border bg-background/95 px-4 pb-2 pt-1 backdrop-blur" aria-label="Pipeline phases" data-testid="orch-rail">
      <div className="mb-1 flex items-center justify-between text-[11px] text-muted"><span>{pct === 100 ? "Every phase is approved" : `${stages.filter((s) => s.status === "approved").length} of ${stages.length} phases approved`}</span><span className="font-mono">{pct}%</span></div>
      <ol className="flex items-start">
        {stages.map((s, i) => {
          const P = PHASES[s.n].icon, Status = ICON[s.status];
          return (
            <li key={s.n} className="flex min-w-0 flex-1 items-start">
              <button type="button" onClick={() => { onSelect(s.n); document.querySelector(`[data-testid=orch-stage-${s.n}]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }}
                data-testid={`orch-rail-${s.n}`} data-status={s.status} aria-current={selected === s.n} title={s.name}
                className="group flex w-full min-w-0 cursor-pointer flex-col items-center gap-1 outline-none">
                <span className={cn("relative grid h-9 w-9 place-items-center rounded-full border-2 bg-surface transition-all group-hover:scale-105 group-focus-visible:ring-2 group-focus-visible:ring-accent", LOOK[s.status].ring, selected === s.n && "ring-2 ring-accent/50", s.status === "running" && "shadow-[0_0_0_4px_color-mix(in_oklab,var(--color-accent)_20%,transparent)]")}>
                  {s.status === "approved" ? <Check size={16} strokeWidth={3} /> : <P size={16} />}
                  {s.status !== "approved" && s.status !== "pending" && <span className="absolute -right-1 -top-1 grid h-4 w-4 place-items-center rounded-full border border-border bg-surface"><Status size={10} className={cn(s.status === "running" && "animate-spin")} /></span>}
                </span>
                <span className={cn("w-full truncate text-center text-[10px]", selected === s.n ? "font-semibold text-foreground" : "text-muted")}>{PHASES[s.n].short}</span>
              </button>
              {i < stages.length - 1 && <span aria-hidden className={cn("mt-[17px] h-0.5 w-3 shrink-0 rounded sm:w-5", s.status === "approved" ? "bg-ok" : "bg-border")} />}
            </li>);
        })}
      </ol>
    </nav>
  );
}
