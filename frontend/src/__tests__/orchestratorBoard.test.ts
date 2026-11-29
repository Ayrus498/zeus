import { describe, expect, it } from "vitest";
import { byColumn, columnOf, COLUMNS, moveFor, waiting } from "../features/orchestrator/board";
import type { OrchStage, OrchStatus } from "../services/types";

const stage = (n: number, status: OrchStatus, blocked: string | null = null): OrchStage => ({ n, key: `k${n}`, name: `Stage ${n}`, agent: "a", role: "coding", doc: `${n}.md`, exists: false, chars: 0, model: "m", blocked, status, attempts: 0, reason: "", change: "", updated: 0 });

describe("kanban columns", () => {
  it("runs from To do through In progress and Needs approval to Done, with Failed on the side", () => {
    expect(COLUMNS.map((c) => c.id)).toEqual(["todo", "progress", "approval", "failed", "done"]);
    expect(COLUMNS.map((c) => c.title)).toEqual(["To do", "In progress", "Needs approval", "Failed", "Done"]);
  });
  it("puts every status in its column", () => {
    const m: Record<OrchStatus, string> = { pending: "todo", stale: "todo", running: "progress", review: "approval", failed: "failed", approved: "done" };
    for (const [s, c] of Object.entries(m)) expect(columnOf(s as OrchStatus)).toBe(c);
  });
  it("groups the stages in pipeline order", () => {
    const g = byColumn([stage(1, "approved"), stage(2, "approved"), stage(3, "review"), stage(4, "pending"), stage(5, "stale"), stage(6, "failed"), stage(7, "running")]);
    expect(g.done.map((s) => s.n)).toEqual([1, 2]);
    expect(g.approval.map((s) => s.n)).toEqual([3]);
    expect(g.todo.map((s) => s.n)).toEqual([4, 5]);
    expect(g.failed.map((s) => s.n)).toEqual([6]);
    expect(g.progress.map((s) => s.n)).toEqual([7]);
  });
  it("counts the documents waiting for approval", () => {
    expect(waiting([stage(1, "approved"), stage(2, "review"), stage(3, "review"), stage(4, "pending")])).toBe(2);
    expect(waiting([])).toBe(0);
  });
});

describe("dropping a card", () => {
  it("runs a stage dropped on In progress, unless it is blocked", () => {
    expect(moveFor(stage(2, "pending"), "progress")).toEqual({ kind: "run" });
    expect(moveFor(stage(6, "failed"), "progress")).toEqual({ kind: "run" });
    expect(moveFor(stage(3, "pending", "Approve stage 2 (System design) first."), "progress")).toEqual({ kind: "none", why: "Approve stage 2 (System design) first." });
  });
  it("approves a stage waiting for approval when it is dropped on Done", () => {
    expect(moveFor(stage(2, "review"), "done")).toEqual({ kind: "approve" });
    expect((moveFor(stage(2, "pending"), "done") as { why: string }).why).toMatch(/Run the stage first/);
  });
  it("refuses the other moves and says why", () => {
    expect((moveFor(stage(2, "pending"), "failed") as { why: string }).why).toMatch(/fails by itself/);
    expect((moveFor(stage(2, "pending"), "approval") as { why: string }).why).toMatch(/written the document/);
    expect((moveFor(stage(2, "approved"), "progress") as { why: string }).why).toMatch(/change request/);
    expect((moveFor(stage(2, "review"), "progress") as { why: string }).why).toMatch(/Redo with feedback/);              // a written document is never rewritten by a drop
    expect(moveFor(stage(2, "approved"), "done")).toEqual({ kind: "none", why: "" });             // same column: nothing happens, nothing is said
  });
});
