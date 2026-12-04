import { describe, expect, it } from "vitest";
import { canSend, launchReport, outcomeLine } from "../features/orchestrator/debugUi";
import type { DebugEntry } from "../services/types";

const entry = (o: Partial<DebugEntry>): DebugEntry => ({ id: "a", text: "x", status: "done", summary: "", files: [], tests: "", skills: [], at: 1, updated: 1, ...o });

describe("the Debug prompt", () => {
  it("sends only a report with words, and not while the debugger works", () => {
    expect(canSend("  ", false)).toBe(false);
    expect(canSend("it crashes", true)).toBe(false);
    expect(canSend("it crashes", false)).toBe(true);
  });
  it("sums up what the debugger did", () => {
    expect(outcomeLine(entry({ files: ["src/a.js"], tests: "passed" }))).toBe("1 file changed · tests pass");
    expect(outcomeLine(entry({ files: ["a", "b"], tests: "failed: x" }))).toBe("2 files changed · tests fail");
    expect(outcomeLine(entry({}))).toBe("nothing changed · tests not run");
  });
  it("turns a failed Launch into a report to complete", () => {
    const r = launchReport("Error: Cannot find module './index.js'\n");
    expect(r).toContain("Launch failed with this error:");
    expect(r).toContain("Cannot find module");
    expect(r.endsWith("What I expected: ")).toBe(true);
  });
});
