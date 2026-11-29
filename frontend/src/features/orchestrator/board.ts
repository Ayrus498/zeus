import type { OrchStage, OrchStatus } from "../../services/types";

/** The Kanban columns, left to right: where a stage is on its way to done. */
export type Column = "todo" | "progress" | "approval" | "failed" | "done";
export const COLUMNS: { id: Column; title: string; hint: string }[] = [
  { id: "todo", title: "To do", hint: "Not started, or needs doing again after a change" },
  { id: "progress", title: "In progress", hint: "An agent is working on it" },
  { id: "approval", title: "Needs approval", hint: "The document is written and waits for you" },
  { id: "failed", title: "Failed", hint: "It stopped: the reason is on the card" },
  { id: "done", title: "Done", hint: "Approved" },
];

const OF: Record<OrchStatus, Column> = { pending: "todo", stale: "todo", running: "progress", review: "approval", failed: "failed", approved: "done" };
export const columnOf = (status: OrchStatus): Column => OF[status];

/** The stages in each column, in pipeline order. */
export function byColumn(stages: OrchStage[]): Record<Column, OrchStage[]> {
  const out: Record<Column, OrchStage[]> = { todo: [], progress: [], approval: [], failed: [], done: [] };
  for (const s of stages) out[columnOf(s.status)].push(s);
  return out;
}

/** What dropping a card on a column does: starting a stage (drop on In progress), approving it (drop on Done). Anything else is not a move. */
export type Move = { kind: "run" } | { kind: "approve" } | { kind: "none"; why: string };
export function moveFor(stage: OrchStage, to: Column): Move {
  const from = columnOf(stage.status);
  if (from === to) return { kind: "none", why: "" };
  if (to === "progress") {
    if (from === "todo" || from === "failed") return stage.blocked ? { kind: "none", why: stage.blocked } : { kind: "run" };
    if (from === "approval") return { kind: "none", why: "The document is written. Approve it, or use \"Redo with feedback\" in the Pipeline view to have it rewritten." };
    return { kind: "none", why: from === "done" ? "An approved stage is redone with a change request." : "" };
  }
  if (to === "done") return from === "approval" ? { kind: "approve" } : { kind: "none", why: from === "todo" || from === "failed" ? "Run the stage first: a document has to be written and reviewed." : "" };
  return { kind: "none", why: to === "failed" ? "A stage fails by itself; you cannot move it there." : to === "approval" ? "A stage reaches approval when its agent has written the document." : "Stages are moved forward: run them, then approve them." };
}

/** How many documents wait for approval in this project (the yellow exclamation mark). */
export const waiting = (stages: OrchStage[]): number => stages.filter((s) => s.status === "review").length;
