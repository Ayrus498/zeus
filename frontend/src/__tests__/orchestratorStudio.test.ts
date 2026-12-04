import { describe, expect, it } from "vitest";
import { flowNodes, groupByProject, isCreation, needsYou, progressPct, repairLoops, statusLine } from "../features/orchestrator/studio";
import type { OrchStatus, OrchStudioCard, OrchStudioStage } from "../services/types";

const stage = (n: number, status: OrchStatus, o: Partial<OrchStudioStage> = {}): OrchStudioStage => ({ n, name: `Stage ${n}`, agent: "a", status, reason: "", attempts: 0, seconds: 0, tool_calls: 0, repair_rounds: 0, failing_tests: 0, ...o });
const card = (statuses: OrchStatus[], o: Partial<OrchStudioCard> = {}): OrchStudioCard => ({
  permissions: [], project: { id: 1, name: "p", path: "/w/p" }, pipeline: { id: "main", name: "Main pipeline" }, request: "build it", auto_proceed: false, current_run: null,
  stages: statuses.map((s, i) => stage(i + 1, s)), approved: statuses.filter((s) => s === "approved").length, total: statuses.length, review: statuses.flatMap((s, i) => (s === "review" ? [i + 1] : [])),
  failed: statuses.flatMap((s, i) => (s === "failed" ? [i + 1] : [])), updated: 0, repair_rounds: 0, tool_calls: 0, running: null, ...o });
const seven = (...first: OrchStatus[]): OrchStatus[] => [...first, ...Array(7 - first.length).fill("pending")];

describe("statusLine", () => {
  it("names the agent that is working and for how long", () => {
    const c = card(seven("approved", "running"), { running: { stage: 2, agent: "system-designer", model: "m", since: 1000, tool: "create_file", args: "docs/02.md", last_t: 1010 } });
    expect(statusLine(c, 1042)).toEqual({ tone: "running", text: "system designer is working on Stage 2 · 42 s" });
  });
  it("says what waits for approval, what failed, and when everything is done", () => {
    expect(statusLine(card(seven("approved", "review")))).toEqual({ tone: "waiting", text: "Waiting for your approval: Stage 2" });
    const f = card(seven("approved", "approved", "failed"));
    f.stages[2].reason = "The tests still fail after 2 repair round(s)";
    expect(statusLine(f)).toMatchObject({ tone: "failed" });
    expect(statusLine(f).text).toContain("Failed at Stage 3: The tests still fail");
    expect(statusLine(card(Array(7).fill("approved")))).toEqual({ tone: "done", text: "Every stage is approved" });
  });
  it("says what is next for a pipeline that is idle, or that it has no request", () => {
    expect(statusLine(card(seven("approved")))).toEqual({ tone: "idle", text: "Next: Stage 2" });
    expect(statusLine(card(seven(), { request: "" }))).toEqual({ tone: "idle", text: "No request yet" });
  });
});

describe("permission questions", () => {
  it("count as waiting for you and are named in the status line, before anything else", () => {
    const c = card(seven("approved", "running"), { running: { stage: 2, agent: "tester", model: "m", since: 1000, tool: null, args: null, last_t: null }, permissions: [{ id: "a", action: "run_command", target: "npm test" }] });
    expect(statusLine(c)).toEqual({ tone: "waiting", text: "Waiting for your permission: run_command npm test" });
    expect(needsYou(c)).toBe(1);
    expect(needsYou(card(seven("approved", "review"), { permissions: [{ id: "a", action: "x", target: "y" }] }))).toBe(2);
    expect(needsYou(card(seven("approved")))).toBe(0);
  });
});

describe("studio helpers", () => {
  it("computes progress", () => {
    expect(progressPct(card(seven("approved", "approved", "approved")))).toBe(43);
    expect(progressPct(card([]))).toBe(0);
  });
  it("groups pipelines by project, in the order they came", () => {
    const pr = (id: number) => ({ project: { id, name: `p${id}`, path: `/x/p${id}` } });
    const a = card(seven(), pr(1)), b = card(seven(), pr(2)), c = card(seven(), pr(1));
    const g = groupByProject([a, b, c]);
    expect(g.map((x) => x.project.id)).toEqual([1, 2]);
    expect(g[0].cards).toEqual([a, c]);
  });
  it("makes the flow nodes and counts the repair loops", () => {
    const stages = [stage(5, "approved", { seconds: 12, tool_calls: 4 }), stage(7, "review", { repair_rounds: 2, failing_tests: 1 })];
    const nodes = flowNodes(stages);
    expect(nodes[0]).toMatchObject({ n: 5, seconds: 12, toolCalls: 4, repairs: 0 });
    expect(repairLoops(nodes)).toBe(2);
  });
  it("tells file creations from the rest of the log", () => {
    expect(isCreation({ kind: "step", tool: "create_file" })).toBe(true);
    expect(isCreation({ kind: "step", tool: "edit_file" })).toBe(true);
    expect(isCreation({ kind: "step", tool: "run_command" })).toBe(false);
    expect(isCreation({ kind: "stage_start", tool: null })).toBe(false);
  });
});
