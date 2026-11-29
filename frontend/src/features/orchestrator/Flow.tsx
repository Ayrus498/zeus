import { Fragment } from "react";
import { ChevronRight, RotateCcw } from "lucide-react";
import { cn } from "../../lib/utils";
import type { OrchStudioStage } from "../../services/types";
import { fmtDuration, STATUS_LABEL } from "./feed";
import { flowNodes, repairLoops } from "./studio";
import { ICON, TONE } from "./StageCard";

const BORDER: Record<string, string> = { pending: "border-border", running: "border-accent", review: "border-warn", approved: "border-ok", stale: "border-warn", failed: "border-danger" };

/** The flow of a pipeline: the seven stages in order, each with its status, time and tool calls, and the repair loop (verification back to the coder) when tests were repaired. */
export function Flow({ stages, compact = false }: { stages: OrchStudioStage[]; compact?: boolean }) {
  const nodes = flowNodes(stages);
  const loops = repairLoops(nodes);
  return (
    <div data-testid="orch-flow">
      <ol className="flex items-stretch gap-0.5" aria-label="Pipeline flow">
        {nodes.map((n, i) => {
          const Icon = ICON[n.status];
          return (
            <Fragment key={n.n}>
              <li data-testid={`flow-node-${n.n}`} data-status={n.status} title={`${n.n}. ${n.name}: ${STATUS_LABEL[n.status]}${n.toolCalls ? ` · ${n.toolCalls} tool calls` : ""}${n.seconds ? ` · ${fmtDuration(n.seconds)}` : ""}`}
                className={cn("flex min-w-0 flex-1 flex-col items-center rounded-md border bg-surface px-1 py-1 text-center", BORDER[n.status], n.status === "running" && "bg-accent/10")}>
                <Icon size={compact ? 11 : 14} className={cn(TONE[n.status], n.status === "running" && "animate-spin")} />
                <span className={cn("w-full truncate", compact ? "text-[9px]" : "text-[11px] font-medium")}>{compact ? n.n : `${n.n}. ${n.name.split(" ")[0]}`}</span>
                {!compact && <span className="text-[10px] text-muted">{n.seconds ? fmtDuration(n.seconds) : "–"}{n.toolCalls ? ` · ${n.toolCalls}` : ""}</span>}
              </li>
              {i < nodes.length - 1 && <li aria-hidden className="grid shrink-0 place-items-center text-muted"><ChevronRight size={compact ? 9 : 13} /></li>}
            </Fragment>);
        })}
      </ol>
      {loops > 0 && <div className="mt-1 flex items-center gap-1 text-[11px] text-warn" data-testid="flow-repairs"><RotateCcw size={12} />Verification sent {loops} failing run{loops === 1 ? "" : "s"} back to the coder and ran the tests again{nodes[6]?.failing ? ` (${nodes[6].failing} test(s) still failing)` : ""}</div>}
    </div>
  );
}
