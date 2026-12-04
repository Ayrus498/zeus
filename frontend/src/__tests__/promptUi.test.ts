import { describe, expect, it } from "vitest";
import { looksLikeError, messageLabel, threadOf } from "../features/orchestrator/promptUi";
import type { ThreadMsg } from "../services/types";

const msg = (o: Partial<ThreadMsg>): ThreadMsg => ({ id: "a", role: "user", kind: "request", text: "x", at: 1, ...o });

describe("telling an error from a request", () => {
  it("recognises stack traces, error names and 'not working'", () => {
    expect(looksLikeError("Error: Cannot find module '/home/x/index.js'\n    at Module._resolveFilename (node:internal:1:1)")).toBe(true);
    expect(looksLikeError("Traceback (most recent call last):\n  File \"a.py\", line 1")).toBe(true);
    expect(looksLikeError("the page is not working after I click Launch")).toBe(true);
    expect(looksLikeError("listen EADDRINUSE: address already in use :::3000")).toBe(true);
  });
  it("leaves ordinary requests and short text alone", () => {
    expect(looksLikeError("A small calculator service with add and subtract")).toBe(false);
    expect(looksLikeError("failed")).toBe(false);
    expect(looksLikeError("Make the requirements shorter and add a glossary")).toBe(false);
  });
});

describe("the conversation", () => {
  it("labels each message by what it was and, for feedback and changes, the stage", () => {
    const name = (n: number) => ({ 2: "System design" } as Record<number, string>)[n];
    expect(messageLabel(msg({ kind: "feedback", stage: 2 }), name)).toBe("Feedback · System design");
    expect(messageLabel(msg({ kind: "change", stage: 5 }))).toBe("Change request · Implementation");
    expect(messageLabel(msg({ kind: "debug" }))).toBe("Debug");
    expect(messageLabel(msg({ kind: "request" }))).toBe("Request");
  });
  it("shows the saved messages, or the old request of a project made before they were kept", () => {
    expect(threadOf([msg({ id: "1" })], "r").map((m) => m.id)).toEqual(["1"]);
    expect(threadOf(undefined, "build a thing")[0]).toMatchObject({ kind: "request", text: "build a thing", role: "user" });
    expect(threadOf([], "")).toEqual([]);
  });
});
