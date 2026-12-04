import { describe, expect, it } from "vitest";
import { EVENT_FILTERS, summarize, tone } from "../features/orchestrator/eventsUi";
import type { LogEvent } from "../services/types";

const ev = (name: string, data: Record<string, unknown>): LogEvent => ({ v: 1, seq: 1, t: 0, session: "s", name, type: name, data });

describe("the event log's one-line summaries", () => {
  it("names the tool and its target, and says when a result failed", () => {
    expect(summarize(ev("tool.start", { name: "create_file", args: { path: "src/app.py" } }))).toBe("create_file src/app.py");
    expect(summarize(ev("tool.result", { ok: false, output: "Blocked: no" }))).toBe("failed: Blocked: no");
  });
  it("reads trimming, permissions and usage in words", () => {
    expect(summarize(ev("context.trimmed", { before: 9000, shortened: 3, dropped: 2 }))).toBe("9000 tokens cut down: 3 shortened, 2 dropped");
    expect(summarize(ev("permission.decided", { allowed: false, action: "run_command", target: "rm x" }))).toBe("denied run_command rm x");
    expect(summarize(ev("model.usage", { prompt_tokens: 100, output_tokens: 20 }))).toBe("100 tokens in, 20 out");
  });
  it("marks failures and warnings", () => {
    expect(tone(ev("error", {}))).toBe("bad");
    expect(tone(ev("tool.result", { ok: false }))).toBe("bad");
    expect(tone(ev("context.trimmed", {}))).toBe("warn");
    expect(tone(ev("tool.start", {}))).toBe("normal");
  });
  it("has a filter for everything and a name list for each other filter", () => {
    expect(EVENT_FILTERS[0]).toMatchObject({ id: "all", names: "" });
    expect(EVENT_FILTERS.slice(1).every((f) => f.names.length > 0)).toBe(true);
  });
});
