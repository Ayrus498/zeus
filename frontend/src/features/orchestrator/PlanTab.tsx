import { useEffect, useState } from "react";
import { CheckCircle2, CircleAlert, CircleDashed } from "lucide-react";
import { cn } from "../../lib/utils";
import { orchApi } from "../../services/api";
import type { OrchPlan } from "../../services/types";

const Mark = ({ ok, label }: { ok: boolean; label: string }) => (ok
  ? <CheckCircle2 size={13} className="mx-auto text-ok" aria-label={`${label}: yes`} />
  : <CircleAlert size={13} className="mx-auto text-warn" aria-label={`${label}: missing`} />);

/** The plan the planning phases wrote, as the plan check reads it: each requirement with its acceptance criterion, where the system specification traces it, the test cases planned for it and
 *  whether the test plan writes it up; below, the gaps still open. `refresh` changes whenever a document does, so the table follows the work. */
export function PlanTab({ pid, pipeline, refresh }: { pid: number; pipeline: string; refresh: string }) {
  const [plan, setPlan] = useState<OrchPlan | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    orchApi(pipeline).plan(pid).then((p) => { if (live) { setPlan(p); setFailed(false); } }).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, [pid, pipeline, refresh]);
  if (failed) return <p className="p-4 text-xs text-danger" data-testid="orch-plan-error">The plan could not be read.</p>;
  if (!plan) return <p className="p-4 text-xs text-muted">Loading…</p>;
  const gaps = Object.entries(plan.gaps);
  if (!plan.has_ids) return (
    <div className="p-4 text-xs text-muted" data-testid="orch-plan-empty">
      <p>No plan yet. The requirements phase numbers each requirement (FR-1, NFR-1 …) with an acceptance criterion; the design phases then trace them to components and test cases.</p>
    </div>);
  const th = "px-2 py-1 text-center font-medium text-muted";
  return (
    <div className="space-y-3 p-3 text-xs" data-testid="orch-plan">
      <div className="flex items-center gap-2" data-testid="orch-plan-state" data-open={gaps.length}>
        {gaps.length ? <><CircleAlert size={13} className="text-warn" /><span>{gaps.length === 1 ? "One planning document has gaps" : "Some planning documents have gaps"}</span></>
          : <><CheckCircle2 size={13} className="text-ok" /><span>The plan is complete: every requirement is traced, has test cases and is written up.</span></>}
      </div>
      <table className="w-full border-collapse" data-testid="orch-plan-table">
        <thead><tr className="border-b border-border"><th className={cn(th, "text-left")}>Requirement</th><th className={th}>Criterion</th><th className={th}>Traced</th><th className={th}>Test cases</th><th className={th}>Test plan</th></tr></thead>
        <tbody>{plan.requirements.map((r) => (
          <tr key={r.id} className="border-b border-border/60 align-top" data-testid={`orch-plan-row-${r.id}`}>
            <td className="px-2 py-1"><span className="font-mono text-accent">{r.id}</span> <span className="text-muted">{r.text}</span></td>
            <td className="px-2 py-1"><Mark ok={r.criterion} label="criterion" /></td>
            <td className="px-2 py-1"><Mark ok={r.traced} label="traced" /></td>
            <td className="px-2 py-1 text-center font-mono text-[11px]" data-testid={`orch-plan-cases-${r.id}`}>{r.cases.length ? r.cases.join(", ") : <CircleDashed size={13} className="mx-auto text-warn" aria-label="no test case" />}</td>
            <td className="px-2 py-1"><Mark ok={r.written_up} label="test plan" /></td>
          </tr>))}</tbody>
      </table>
      {gaps.length > 0 && (
        <ul className="space-y-1 text-[11px] text-warn" data-testid="orch-plan-gaps">
          {gaps.map(([n, g]) => <li key={n} data-stage={n}>{g.replace("The plan is incomplete: ", "")}</li>)}</ul>)}
    </div>
  );
}
