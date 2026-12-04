import { describe, expect, it } from "vitest";
import { answersFor, canSend } from "../features/permissions/clarify";
import { planProgress, planRows } from "../features/chat/plan";
import type { TodoItem } from "../services/types";

describe("clarify answers", () => {
  it("prefers typed text over a chosen option and joins several choices", () => {
    expect(answersFor([["web"], ["a", "b"], []], ["", "", "my family"])).toEqual(["web", "a, b", "my family"]);
    expect(answersFor([["web"]], ["  typed  "])).toEqual(["typed"]);
  });
  it("needs at least one answer to be sent", () => {
    expect(canSend([[], []], ["", " "])).toBe(false);
    expect(canSend([[], ["x"]], ["", ""])).toBe(true);
    expect(canSend([[]], ["something"])).toBe(true);
  });
});

describe("the agent's plan", () => {
  const todos: TodoItem[] = [
    { id: "1", content: "look", status: "completed" }, { id: "2", content: "ask", status: "in_progress" },
    { id: "3", content: "build", status: "pending", parent: "2" }, { id: "4", content: "dropped", status: "cancelled" },
  ];
  it("counts finished and cancelled items as done", () => expect(planProgress(todos)).toEqual({ done: 2, total: 4 }));
  it("lists sub-items right after their parent, indented", () => {
    expect(planRows(todos).map((r) => [r.item.id, r.depth])).toEqual([["1", 0], ["2", 0], ["3", 1], ["4", 0]]);
  });
  it("still shows an item whose parent is missing", () => {
    expect(planRows([{ id: "9", content: "x", status: "pending", parent: "gone" }]).map((r) => r.item.id)).toEqual(["9"]);
  });
});
