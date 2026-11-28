import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../services/api";
import { useApp } from "../stores/app";
import { loadText, statFields } from "../features/models/ModelLoadStatus";
import type { MemoryModel, ModelLoadResult, ModelLoadState, Session } from "../services/types";

const sess = (model: string | null, num_ctx = 16384) => ({ id: 1, project_id: 1, model, num_ctx } as unknown as Session);
const result = (over: Partial<ModelLoadResult> = {}): ModelLoadResult => ({ ok: true, model: "m", unloaded: [], seconds: 1.5, processor: "100% GPU", size: 1, kept_others: false, ...over });
const state = () => useApp.getState();

beforeEach(() => { vi.useFakeTimers(); useApp.setState({ session: sess("m"), modelLoad: null, settings: null }); });
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("warmModel (loading the chosen model before the first prompt)", () => {
  it("shows loading, then ready with where it runs, and asks for the conversation's context window", async () => {
    let finish!: (r: ModelLoadResult) => void;
    const load = vi.spyOn(api, "loadModel").mockReturnValue(new Promise((r) => { finish = r; }));
    vi.spyOn(api, "loadState").mockResolvedValue({ phase: "loading", model: "m" } as ModelLoadState);
    const done = state().warmModel();
    expect(state().modelLoad).toMatchObject({ phase: "loading", model: "m" });
    expect(load).toHaveBeenCalledWith({ model: "m", num_ctx: 16384 });
    finish(result({ unloaded: ["old"] }));
    expect(await done).toBe(true);
    expect(state().modelLoad).toMatchObject({ phase: "ready", processor: "100% GPU", seconds: 1.5, unloaded: ["old"] });
  });

  it("follows the backend from unloading the previous model to loading this one", async () => {
    let finish!: (r: ModelLoadResult) => void;
    vi.spyOn(api, "loadModel").mockReturnValue(new Promise((r) => { finish = r; }));
    const st = vi.spyOn(api, "loadState").mockResolvedValue({ phase: "unloading", model: "m", unloading: ["old"] } as ModelLoadState);
    const done = state().warmModel();
    await vi.advanceTimersByTimeAsync(450);
    expect(state().modelLoad).toMatchObject({ phase: "unloading", unloading: ["old"] });
    st.mockResolvedValue({ phase: "loading", model: "m" } as ModelLoadState);
    await vi.advanceTimersByTimeAsync(450);
    expect(state().modelLoad?.phase).toBe("loading");
    finish(result());
    await done;
  });

  it("ignores a state that belongs to another model (an earlier load still finishing on the backend)", async () => {
    vi.spyOn(api, "loadModel").mockReturnValue(new Promise(() => undefined));
    vi.spyOn(api, "loadState").mockResolvedValue({ phase: "unloading", model: "someone-else", unloading: ["x"] } as ModelLoadState);
    void state().warmModel();
    await vi.advanceTimersByTimeAsync(450);
    expect(state().modelLoad).toMatchObject({ phase: "loading", model: "m" });
  });

  it("reports a failure with Ollama's reason and resolves false", async () => {
    vi.spyOn(api, "loadModel").mockRejectedValue(new Error("model requires more system memory"));
    vi.spyOn(api, "loadState").mockResolvedValue({ phase: "idle" });
    expect(await state().warmModel()).toBe(false);
    expect(state().modelLoad).toMatchObject({ phase: "error", error: "model requires more system memory" });
  });

  it("lets the newest choice win: an older load that finishes late changes nothing", async () => {
    const finishers: Array<(r: ModelLoadResult) => void> = [];
    vi.spyOn(api, "loadModel").mockImplementation(() => new Promise((r) => { finishers.push(r); }));
    vi.spyOn(api, "loadState").mockResolvedValue({ phase: "idle" });
    const first = state().warmModel();
    useApp.setState({ session: sess("n") });
    const second = state().warmModel();
    finishers[0](result({ model: "m" }));
    expect(await first).toBe(false);
    expect(state().modelLoad).toMatchObject({ phase: "loading", model: "n" });
    finishers[1](result({ model: "n" }));
    expect(await second).toBe(true);
    expect(state().modelLoad).toMatchObject({ phase: "ready", model: "n" });
  });

  it("has nothing to load for Auto mode or without a model, and clears an old status", async () => {
    const load = vi.spyOn(api, "loadModel");
    useApp.setState({ modelLoad: { model: "m", phase: "ready" }, session: sess("auto") });
    expect(await state().warmModel()).toBe(true);
    expect(state().modelLoad).toBeNull();
    useApp.setState({ session: sess(null) });
    expect(await state().warmModel()).toBe(true);
    expect(load).not.toHaveBeenCalled();
  });
});

describe("loadText", () => {
  it("says what is happening in each phase", () => {
    expect(loadText({ model: "m", phase: "unloading", unloading: ["a", "b"] })).toBe("Unloading a, b from memory…");
    expect(loadText({ model: "m", phase: "unloading" })).toMatch(/Unloading the previous model/);
    expect(loadText({ model: "qwen3:8b", phase: "loading" })).toBe("Loading qwen3:8b into GPU/CPU memory… not ready for prompts yet");
    expect(loadText({ model: "m", phase: "ready", processor: "100% GPU", seconds: 3.2 })).toBe("m is ready · 100% GPU · loaded in 3.2s");
    expect(loadText({ model: "m", phase: "error", error: "out of memory" })).toBe("Could not load m: out of memory");
  });
});

const mem = (over: Partial<MemoryModel> = {}): MemoryModel => ({ name: "m", size: 2_500_000_000, size_vram: 2_500_000_000, gpu_pct: 100, processor: "100% GPU", context_length: 16384, expires_at: null, ...over });

describe("statFields (the stats that stay under the model dropdown)", () => {
  it("lists where it runs, its size, its context window and how long it took, in that order", () => {
    expect(statFields(mem(), 8192, 3.2)).toEqual([["Runs on", "100% GPU"], ["Size", "2.3 GB"], ["Context", "16K"], ["Loaded in", "3.2s"]]);
  });
  it("leaves out what Ollama does not report and uses the conversation's window when it gives none", () => {
    expect(statFields(mem({ processor: null, context_length: null }), 32768)).toEqual([["Size", "2.3 GB"], ["Context", "32K"]]);
  });
});

describe("refreshLoaded (what is in memory right now)", () => {
  it("keeps what Ollama reports as in memory", async () => {
    useApp.setState({ session: sess("m"), loaded: null });
    vi.spyOn(api, "loadedModels").mockResolvedValue({ models: [mem()] });
    await state().refreshLoaded();
    expect(state().loaded?.map((x) => x.name)).toEqual(["m"]);
  });
  it("keeps what it knew when the backend cannot be reached", async () => {
    useApp.setState({ loaded: [mem()] });
    vi.spyOn(api, "loadedModels").mockRejectedValue(new Error("down"));
    await state().refreshLoaded();
    expect(state().loaded).toHaveLength(1);
  });
});
