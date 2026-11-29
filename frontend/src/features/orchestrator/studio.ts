import type { OrchStatus, OrchStudioCard, OrchStudioStage } from "../../services/types";

/** What one pipeline is doing, in a line: who is working, what waits for you, what failed, or how far it got. */
export function statusLine(c: OrchStudioCard, now = Date.now() / 1000): { tone: "running" | "waiting" | "failed" | "done" | "idle"; text: string } {
  if (c.running) {
    const st = c.stages.find((s) => s.n === c.running!.stage);
    const secs = c.running.since ? Math.max(0, Math.round(now - c.running.since)) : null;
    return { tone: "running", text: `${c.running.agent.replace(/-/g, " ")} is working on stage ${c.running.stage}${st ? ` (${st.name})` : ""}${secs !== null ? ` · ${secs} s` : ""}` };
  }
  if (c.review.length) return { tone: "waiting", text: `Waiting for your approval: stage ${c.review.join(", ")}` };
  if (c.failed.length) { const s = c.stages.find((x) => x.n === c.failed[0]); return { tone: "failed", text: `Failed at stage ${c.failed[0]}${s ? ` (${s.name})` : ""}${s?.reason ? `: ${s.reason.slice(0, 110)}` : ""}` }; }
  if (c.approved === c.total) return { tone: "done", text: "Every stage is approved" };
  if (!c.request) return { tone: "idle", text: "No request yet" };
  const next = c.stages.find((s) => s.status !== "approved");
  return { tone: "idle", text: next ? `Next: stage ${next.n} (${next.name})` : "Idle" };
}

export const progressPct = (c: OrchStudioCard): number => Math.round((c.approved / Math.max(1, c.total)) * 100);

/** The pipelines grouped by workspace folder (those outside every workspace last), keeping the order they came in. */
export function groupByWorkspace(cards: OrchStudioCard[]): { workspace: string | null; cards: OrchStudioCard[] }[] {
  const order: (string | null)[] = [];
  for (const c of cards) if (!order.includes(c.workspace)) order.push(c.workspace);
  order.sort((a, b) => (a === null ? 1 : b === null ? -1 : 0));
  return order.map((w) => ({ workspace: w, cards: cards.filter((c) => c.workspace === w) }));
}

/** The nodes of the flow diagram: each stage with its status, and the loop back that a repair makes (verification sends the failure to the coder, stage 5, then tests again). */
export interface FlowNode { n: number; name: string; status: OrchStatus; seconds: number; toolCalls: number; repairs: number; failing: number }
export function flowNodes(stages: OrchStudioStage[]): FlowNode[] {
  return stages.map((s) => ({ n: s.n, name: s.name, status: s.status, seconds: s.seconds, toolCalls: s.tool_calls, repairs: s.repair_rounds, failing: s.failing_tests }));
}
export const repairLoops = (nodes: FlowNode[]): number => nodes.reduce((a, n) => a + n.repairs, 0);

/** Which entry of the activity log is a file being made (the creation log). */
export const isCreation = (e: { kind: string; tool: string | null }): boolean => e.kind === "step" && (e.tool === "create_file" || e.tool === "edit_file" || e.tool === "delete_file");
