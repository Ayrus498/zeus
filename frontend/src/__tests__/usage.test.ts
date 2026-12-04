import { describe, expect, it } from "vitest";
import { cumulativeTokens, fmtAxis, fmtMs, fmtSpeed, fmtTok, lastN, modelsOf, modelsText, niceMax, sessionLabel, timeBreakdown } from "../features/usage/format";
import { usageQuery } from "../features/usage/openUsageWindow";
import type { UsageSessionRow, UsageTurn } from "../services/types";

const turn = (over: Partial<UsageTurn> = {}): UsageTurn => ({ id: 1, created: 1, model: "m", ctx: 8192, prompt_tokens: 100, completion_tokens: 20, first_token_ms: 400, total_ms: 2000,
  load_ms: null, prompt_eval_ms: null, eval_ms: null, tokens_per_sec: null, tool_calls: 0, ...over });

describe("fmtMs", () => {
  it("reads in the unit that suits the size", () => {
    expect(fmtMs(0)).toBe("0 ms");
    expect(fmtMs(340)).toBe("340 ms");
    expect(fmtMs(999.6)).toBe("1000 ms");
    expect(fmtMs(2340)).toBe("2.34 s");
    expect(fmtMs(12_400)).toBe("12.4 s");
    expect(fmtMs(83_000)).toBe("1m 23s");
    expect(fmtMs(3_700_000)).toBe("1h 1m");
  });
  it("shows a dash for what is not known", () => {
    expect(fmtMs(null)).toBe("–");
    expect(fmtMs(undefined)).toBe("–");
    expect(fmtMs(Number.NaN)).toBe("–");
  });
});

describe("number formats", () => {
  it("fmtSpeed", () => { expect(fmtSpeed(7.25)).toBe("7.3 tok/s"); expect(fmtSpeed(63.4)).toBe("63 tok/s"); expect(fmtSpeed(null)).toBe("–"); });
  it("fmtTok groups digits and shortens millions", () => {
    expect(fmtTok(1234)).toBe((1234).toLocaleString());
    expect(fmtTok(2_500_000)).toBe("2.50M");
    expect(fmtTok(42_000_000)).toBe("42M");
    expect(fmtTok(null)).toBe("–");
  });
  it("fmtAxis", () => { expect(fmtAxis(0)).toBe("0"); expect(fmtAxis(7.5)).toBe("7.5"); expect(fmtAxis(1500)).toBe("1.5k"); expect(fmtAxis(2_000_000)).toBe("2M"); });
});

describe("niceMax (the top of a chart's y axis)", () => {
  it("lands on a round number at or above the value", () => {
    for (const [v, want] of [[0.8, 1], [1, 1], [1.2, 1.5], [130, 150], [4210, 5000], [7600, 10_000], [55, 70 + 5]] as Array<[number, number]>) {
      const m = niceMax(v);
      expect(m).toBeGreaterThanOrEqual(v);
      if (v !== 55) expect(m).toBe(want);
    }
  });
  it("never returns zero or a broken number", () => {
    for (const v of [0, -5, Number.NaN, Number.POSITIVE_INFINITY]) expect(niceMax(v)).toBe(1);
  });
});

describe("timeBreakdown (where one call's time went)", () => {
  it("splits the time into loading, reading, writing and the rest", () => {
    expect(timeBreakdown(turn({ total_ms: 3000, load_ms: 1000, prompt_eval_ms: 500, eval_ms: 1200 }))).toEqual({ load: 1000, prompt: 500, generation: 1200, other: 300 });
  });
  it("treats unreported phases as zero and all of it as 'other', and never goes negative", () => {
    expect(timeBreakdown(turn({ total_ms: 800 }))).toEqual({ load: 0, prompt: 0, generation: 0, other: 800 });
    expect(timeBreakdown(turn({ total_ms: 100, eval_ms: 500 })).other).toBe(0);
  });
});

describe("cumulativeTokens, lastN", () => {
  it("adds up prompt and answer tokens call by call", () => {
    expect(cumulativeTokens([turn({ prompt_tokens: 10, completion_tokens: 5 }), turn({ prompt_tokens: 20, completion_tokens: 1 }), turn({ prompt_tokens: 0, completion_tokens: 4 })])).toEqual([15, 36, 40]);
    expect(cumulativeTokens([])).toEqual([]);
  });
  it("keeps the newest items", () => {
    expect(lastN([1, 2, 3, 4, 5], 3)).toEqual([3, 4, 5]);
    expect(lastN([1, 2], 3)).toEqual([1, 2]);
  });
});

describe("sessionLabel (the picker)", () => {
  const row = (over: Partial<UsageSessionRow>): UsageSessionRow => ({ id: 1, title: "Fix parser", model: "m", created: 1, updated: 2, input_tokens: 1000, output_tokens: 234, project: "app", has_folder: true, turns: 3, ...over });
  it("names the conversation, its folder and its tokens", () => expect(sessionLabel(row({}))).toBe(`Fix parser · app · ${(1234).toLocaleString()} tokens`));
  it("calls an unnamed conversation a chat when it has no folder and a session when it has one", () => {
    expect(sessionLabel(row({ title: "New session", has_folder: false, project: null }))).toBe(`New chat · ${(1234).toLocaleString()} tokens`);
    expect(sessionLabel(row({ title: "New session" }))).toMatch(/^New session · app/);
  });
});

describe("usageQuery", () => {
  it("addresses the usage page, optionally on one conversation", () => {
    expect(usageQuery()).toBe("?window=usage");
    expect(usageQuery(null)).toBe("?window=usage");
    expect(usageQuery(42)).toBe("?window=usage&session=42");
  });
});

describe("the models that generated a conversation", () => {
  const t = (model: string | null, i: number, o: number) => ({ model, prompt_tokens: i, completion_tokens: o });
  it("counts each model's responses and tokens, most used first", () => {
    expect(modelsOf([t("a", 10, 1), t("b", 5, 2), t("a", 20, 3), t(null, 1, 1)])).toEqual([{ model: "a", calls: 2, input: 30, output: 4 }, { model: "b", calls: 1, input: 5, output: 2 }, { model: null, calls: 1, input: 1, output: 1 }]);
    expect(modelsOf([])).toEqual([]);
  });
  it("names them in the picker and the list", () => {
    expect(modelsText([{ model: "qwen3:8b", calls: 3, input: 1, output: 1 }, { model: null, calls: 1, input: 1, output: 1 }])).toBe("qwen3:8b, unknown model");
    expect(modelsText(undefined)).toBe("");
  });
});
