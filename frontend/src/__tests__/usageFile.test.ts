import { describe, expect, it } from "vitest";
import { MAX_SESSIONS, parseUsageFile, summarize, toDetail, toList } from "../features/usage/usageFile";

const turn = (o: Record<string, unknown> = {}) => ({ created: 1000, model: "m", ctx: 4096, prompt_tokens: 50, completion_tokens: 5, first_token_ms: 300, total_ms: 1100, load_ms: null, prompt_eval_ms: null, eval_ms: 500, tokens_per_sec: 10, tool_calls: 2, ...o });
const sess = (o: Record<string, unknown> = {}) => ({ id: 3, title: "T", model: "m", num_ctx: 4096, created: 1, updated: 5, input_tokens: 50, output_tokens: 5, project: "proj", has_folder: true, turns: [turn()], ...o });
const doc = (o: Record<string, unknown> = {}) => JSON.stringify({ format: "zeus-usage", version: 1, exported: 99, app_version: "0.2.1", scope: "all", sessions: [sess()], ...o });

describe("parseUsageFile", () => {
  it("reads an export", () => {
    const r = parseUsageFile(doc());
    expect(r.ok).toBe(true);
    if (r.ok) { expect(r.file.sessions[0].turns[0]).toMatchObject({ prompt_tokens: 50, first_token_ms: 300, tool_calls: 2 }); expect(r.file.app_version).toBe("0.2.1"); }
  });
  it("says why a file is refused", () => {
    expect(parseUsageFile("nope")).toEqual({ ok: false, error: "This is not a JSON file." });
    expect((parseUsageFile('{"a":1}') as { error: string }).error).toMatch(/not a Zeus-Agent token usage export/);
    expect((parseUsageFile(doc({ version: 2 })) as { error: string }).error).toMatch(/newer Zeus-Agent/);
    expect((parseUsageFile(doc({ version: 0 })) as { error: string }).error).toMatch(/version/);
    expect((parseUsageFile(doc({ sessions: "x" })) as { error: string }).error).toMatch(/no list of conversations/);
    expect((parseUsageFile(doc({ sessions: [{ id: 1 }] })) as { error: string }).error).toMatch(/Conversation 1 .* damaged/);
    expect((parseUsageFile(doc({ sessions: Array.from({ length: MAX_SESSIONS + 1 }, (_, i) => sess({ id: i })) })) as { error: string }).error).toMatch(/more than 1000/);
  });
  it("coerces damaged values instead of trusting them", () => {
    const r = parseUsageFile(doc({ sessions: [sess({ title: 42, input_tokens: "lots", turns: [turn({ total_ms: "x", prompt_tokens: -5, first_token_ms: "slow", tokens_per_sec: NaN }), "junk", null] })] }));
    expect(r.ok).toBe(true);
    if (r.ok) {
      const s = r.file.sessions[0];
      expect(s.title).toBe("Conversation"); expect(s.input_tokens).toBe(0); expect(s.turns).toHaveLength(1);
      expect(s.turns[0]).toMatchObject({ total_ms: 0, prompt_tokens: 0, first_token_ms: null, tokens_per_sec: null });
    }
  });
  it("shortens very long text", () => {
    const r = parseUsageFile(doc({ sessions: [sess({ title: "x".repeat(5000) })] }));
    expect(r.ok && r.file.sessions[0].title.length).toBe(300);
  });
});

describe("what is drawn from a file", () => {
  const file = (() => { const r = parseUsageFile(doc({ sessions: [sess({ id: 1, updated: 5 }), sess({ id: 2, updated: 9, input_tokens: 100, output_tokens: 10, project: null, has_folder: false,
    turns: [turn({ total_ms: 1000, first_token_ms: 100, tokens_per_sec: 20 }), turn({ total_ms: 3000, first_token_ms: 300, tokens_per_sec: 10 }), turn({ total_ms: 2000, first_token_ms: 200, tokens_per_sec: 30 })] })] })); if (!r.ok) throw new Error(r.error); return r.file; })();
  it("lists conversations newest first with the totals", () => {
    const l = toList(file);
    expect(l.sessions.map((s) => s.id)).toEqual([2, 1]);
    expect(l.totals).toEqual({ input_tokens: 150, output_tokens: 15, sessions: 2 });
    expect(l.sessions[0]).toMatchObject({ turns: 3, has_folder: false, project: null });
  });
  it("summarises one conversation like the backend does", () => {
    const d = toDetail(file, 2)!;
    expect(d.turns.map((t) => t.id)).toEqual([1, 2, 3]);
    expect(d.summary).toMatchObject({ turns: 3, busy_ms: 6000, recorded_input: 150, recorded_output: 15, partial: false });
    expect(d.summary.total_ms).toEqual({ avg: 2000, median: 2000, p95: 3000, max: 3000 });
    expect(d.summary.first_token_ms.median).toBe(200);
    expect(d.summary.tokens_per_sec).toEqual({ avg: 20, max: 30 });
    expect(toDetail(file, 99)).toBeNull();
  });
  it("marks a conversation whose tokens were counted before per-call details were kept as partial", () => {
    expect(summarize([turn() as never], { input_tokens: 500, output_tokens: 5 }).partial).toBe(true);
    expect(summarize([], { input_tokens: 0, output_tokens: 0 })).toMatchObject({ turns: 0, partial: false, total_ms: { avg: null, max: null } });
  });
});
