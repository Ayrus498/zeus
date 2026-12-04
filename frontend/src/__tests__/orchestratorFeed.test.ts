import { describe, expect, it } from "vitest";
import { addToFeed, describe as describeEvent, pendingOf, STATUS_LABEL } from "../features/orchestrator/feed";
import type { PermissionRequest } from "../services/types";

let n = 0;
const id = () => ++n;

describe("orchestrator feed", () => {
  it("says what the agent is doing, one line per step", () => {
    expect(describeEvent({ type: "run_start", agent: "requirements-analyst" })).toEqual({ kind: "notice", text: "requirements analyst started" });
    expect(describeEvent({ type: "tool_call", name: "create_file", args: { path: "docs/01-srs.md" } })).toEqual({ kind: "tool", text: "create_file docs/01-srs.md" });
    expect(describeEvent({ type: "tool_call", name: "run_command", args: { command: "pytest -q" } })?.text).toBe("run_command pytest -q");
    expect(describeEvent({ type: "tool_result", name: "run_command", ok: false, output: "exit code: 1\nboom" })).toEqual({ kind: "error", text: "run_command failed: exit code: 1" });
    expect(describeEvent({ type: "tool_result", name: "create_file", ok: true })).toBeNull();
    expect(describeEvent({ type: "run_end", status: "completed" })?.text).toBe("finished");
    expect(describeEvent({ type: "run_end", status: "step_limit" })?.text).toBe("ended: step_limit");
    expect(describeEvent({ type: "notice", level: "error", text: "x" })?.kind).toBe("error");
  });

  it("shows the skills the engine chose for a phase", () => {
    expect(describeEvent({ type: "skills_used", skills: [{ name: "Writing tests" }, { name: "Python project" }] })).toEqual({ kind: "notice", text: "skills: Writing tests, Python project" });
  });
  it("merges streaming text into one line and keeps only the last 60 lines", () => {
    let feed = addToFeed([], { type: "token", text: "Hel" }, id);
    feed = addToFeed(feed, { type: "token", text: "lo" }, id);
    expect(feed).toHaveLength(1);
    expect(feed[0].text).toBe("Hello");
    for (let i = 0; i < 80; i++) feed = addToFeed(feed, { type: "tool_call", name: "read_file", args: { path: `f${i}` } }, id);
    expect(feed).toHaveLength(60);
    expect(feed[59].text).toBe("read_file f79");
  });

  it("tracks the permission questions of the run", () => {
    const ask = { type: "permission_request", id: "a1", action: "create_file", target: "docs/x.md" } as unknown as PermissionRequest;
    let list = pendingOf([], ask);
    expect(list.map((p) => p.id)).toEqual(["a1"]);
    expect(pendingOf(list, { type: "token", text: "x" })).toEqual(list);
    list = pendingOf(list, { type: "run_end", status: "completed" });
    expect(list).toEqual([]);
  });

  it("labels every status", () => {
    expect(Object.keys(STATUS_LABEL).sort()).toEqual(["approved", "failed", "pending", "review", "running", "stale"]);
    expect(STATUS_LABEL.review).toMatch(/approval/);
  });
});
