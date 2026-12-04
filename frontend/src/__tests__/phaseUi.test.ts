import { describe, expect, it } from "vitest";
import { EXAMPLES, LOOK, PHASES, pipelinePercent, startsOpen } from "../features/orchestrator/phaseUi";
import type { OrchStatus } from "../services/types";

describe("phases", () => {
  it("has an icon and a line for each of the seven phases", () => {
    expect(Object.keys(PHASES)).toEqual(["1", "2", "3", "4", "5", "6", "7"]);
    for (const p of Object.values(PHASES)) expect(p.short && p.blurb.length > 20).toBeTruthy();
  });
  it("has a look for every status", () => {
    expect(Object.keys(LOOK).sort()).toEqual(["approved", "failed", "pending", "review", "running", "stale"]);
  });
  it("opens the phase that matters and folds the approved ones", () => {
    expect(startsOpen("approved", true)).toBe(false);
    expect(startsOpen("running", false)).toBe(true);
    expect(startsOpen("review", false)).toBe(true);
    expect(startsOpen("failed", false)).toBe(true);
    expect(startsOpen("stale", false)).toBe(true);
    expect(startsOpen("pending", true)).toBe(true);
    expect(startsOpen("pending", false)).toBe(false);
  });
  it("counts how far along the pipeline is", () => {
    const s = (n: number): OrchStatus[] => [...Array(n).fill("approved"), ...Array(7 - n).fill("pending")];
    expect(pipelinePercent(s(0))).toBe(0);
    expect(pipelinePercent(s(2))).toBe(29);
    expect(pipelinePercent(s(7))).toBe(100);
    expect(pipelinePercent([])).toBe(0);
  });
  it("offers a few ideas before the first request", () => {
    expect(EXAMPLES.length).toBeGreaterThanOrEqual(3);
    expect(new Set(EXAMPLES).size).toBe(EXAMPLES.length);
  });
});
