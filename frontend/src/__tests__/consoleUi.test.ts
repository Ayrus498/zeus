import { describe, expect, it } from "vitest";
import { appendLines, asText, MAX_IN_MEMORY, nearBottom, prependLines } from "../features/orchestrator/consoleUi";
import type { ConsoleLine } from "../services/types";

const line = (n: number, text = `l${n}`): ConsoleLine => ({ n, t: 1_700_000_000 + n, stage: 1, kind: "text", text });
const range = (a: number, b: number) => Array.from({ length: b - a + 1 }, (_, i) => line(a + i));

describe("a console that grows at the bottom", () => {
  it("adds only the lines that are newer than the last one shown", () => {
    expect(appendLines(range(1, 3), range(2, 5)).map((l) => l.n)).toEqual([1, 2, 3, 4, 5]);
    expect(appendLines(range(1, 3), range(1, 3))).toEqual(range(1, 3));
    expect(appendLines([], range(7, 8)).map((l) => l.n)).toEqual([7, 8]);
  });
  it("keeps a bounded number of lines in memory (the rest is on disk)", () => {
    const big = appendLines(range(1, MAX_IN_MEMORY), range(MAX_IN_MEMORY + 1, MAX_IN_MEMORY + 10));
    expect(big.length).toBe(MAX_IN_MEMORY) ;
    expect(big[0].n).toBe(11);
    expect(big.at(-1)?.n).toBe(MAX_IN_MEMORY + 10);
  });
  it("puts older lines in front without duplicating", () => {
    expect(prependLines(range(5, 8), range(2, 6)).map((l) => l.n)).toEqual([2, 3, 4, 5, 6, 7, 8]);
    expect(prependLines(range(5, 8), [])).toEqual(range(5, 8));
  });
  it("knows whether the reader is at the bottom", () => {
    expect(nearBottom({ scrollHeight: 1000, scrollTop: 760, clientHeight: 220 })).toBe(true);
    expect(nearBottom({ scrollHeight: 1000, scrollTop: 100, clientHeight: 220 })).toBe(false);
  });
  it("copies the lines as text", () => expect(asText([line(1, "a"), line(2, "b")]).split("\n").map((s) => s.replace(/^\S+( [AP]M)? /, ""))).toEqual(["a", "b"]));
});
