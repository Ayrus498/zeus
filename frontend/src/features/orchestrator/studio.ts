import { stageTitle } from "./phaseUi";
import type { OrchStatus, OrchStudioCard, OrchStudioStage } from "../../services/types";

/** What one pipeline is doing, in a line: who is working, what waits for you, what failed, or how far it got. */
export function statusLine(c: OrchStudioCard, now = Date.now() / 1000): { tone: "running" | "waiting" | "failed" | "done" | "idle"; text: string } {
  if (c.permissions?.length) { const q = c.permissions[0]; return { tone: "waiting", text: `Waiting for your permission: ${q.action} ${q.target}`.slice(0, 140) }; }       // the agent asked to run a command, write a file...
  if (c.running) {
    const st = c.stages.find((s) => s.n === c.running!.stage);
    const secs = c.running.since ? Math.max(0, Math.round(now - c.running.since)) : null;
    return { tone: "running", text: `${c.running.agent.replace(/-/g, " ")} is working on ${st ? st.name : stageTitle(c.running.stage)}${secs !== null ? ` · ${secs} s` : ""}` };
  }
  if (c.review.length) return { tone: "waiting", text: `Waiting for your approval: ${c.review.map((n) => c.stages.find((x) => x.n === n)?.name ?? stageTitle(n)).join(", ")}` };
  if (c.failed.length) { const s = c.stages.find((x) => x.n === c.failed[0]); return { tone: "failed", text: `Failed at ${s ? s.name : stageTitle(c.failed[0])}${s?.reason ? `: ${s.reason.slice(0, 110)}` : ""}` }; }
  if (c.approved === c.total) return { tone: "done", text: "Every stage is approved" };
  if (!c.request) return { tone: "idle", text: "No request yet" };
  const next = c.stages.find((s) => s.status !== "approved");
  return { tone: "idle", text: next ? `Next: ${next.name}` : "Idle" };
}

/** How many things wait for you in a pipeline: documents to approve and permission questions to answer. */
export const needsYou = (c: { review: number[]; permissions?: unknown[] }): number => c.review.length + (c.permissions?.length ?? 0);

export const progressPct = (c: OrchStudioCard): number => Math.round((c.approved / Math.max(1, c.total)) * 100);

/** The pipelines grouped by project (the order they came in), each group with the project's folder. */
export function groupByProject(cards: OrchStudioCard[]): { project: OrchStudioCard["project"]; cards: OrchStudioCard[] }[] {
  const order: OrchStudioCard["project"][] = [];
  for (const c of cards) if (!order.some((p) => p.id === c.project.id)) order.push(c.project);
  return order.map((p) => ({ project: p, cards: cards.filter((c) => c.project.id === p.id) }));
}

/** The nodes of the flow diagram: each stage with its status, and the loop back that a repair makes (verification sends the failure to the coder, stage 5, then tests again). */
export interface FlowNode { n: number; name: string; status: OrchStatus; seconds: number; toolCalls: number; repairs: number; failing: number }
export function flowNodes(stages: OrchStudioStage[]): FlowNode[] {
  return stages.map((s) => ({ n: s.n, name: s.name, status: s.status, seconds: s.seconds, toolCalls: s.tool_calls, repairs: s.repair_rounds, failing: s.failing_tests }));
}
export const repairLoops = (nodes: FlowNode[]): number => nodes.reduce((a, n) => a + n.repairs, 0);

/** Which entry of the activity log is a file being made (the creation log). */
export const isCreation = (e: { kind: string; tool: string | null }): boolean => e.kind === "step" && (e.tool === "create_file" || e.tool === "edit_file" || e.tool === "delete_file");
