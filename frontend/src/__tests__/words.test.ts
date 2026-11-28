import { describe, expect, it } from "vitest";
import { displayTitle, nounFor, pickResume } from "../lib/words";
import type { Project, SavedState, Session } from "../services/types";

const sess = (id: number, project_id: number, title = "t"): Session => ({ id, project_id, title, model: "m", num_ctx: 8192, created: 1, updated: 1, input_tokens: 0, output_tokens: 0 });
const proj = (id: number, name: string, exists = true) => ({ id, name, path: `/p/${name}`, exists } as unknown as Project);
const saved = (s: Session | null) => ({ path: "", state: {}, resolved: s ? { project: null, session: s } : null } as SavedState);

describe("nounFor: a chat without a folder, a session inside one", () => {
  it("says chat when no folder is open or the open project is the no-folder one", () => {
    expect(nounFor(null)).toBe("chat");
    expect(nounFor(undefined)).toBe("chat");
    expect(nounFor({ scratch: true })).toBe("chat");
  });
  it("says session once the conversation belongs to a folder", () => {
    expect(nounFor({ scratch: false })).toBe("session");
    expect(nounFor({})).toBe("session");
  });
});

describe("displayTitle", () => {
  it("shows an unnamed conversation with the noun that fits where it lives", () => {
    expect(displayTitle("New session", "chat")).toBe("New chat");
    expect(displayTitle("New chat", "session")).toBe("New session");
    expect(displayTitle("New session", "session")).toBe("New session");
  });
  it("never touches a name somebody gave it", () => {
    expect(displayTitle("Fix the New session bug", "chat")).toBe("Fix the New session bug");
    expect(displayTitle("add a README", "chat")).toBe("add a README");
  });
});

describe("pickResume (what the first start-page tile opens)", () => {
  const folders = [proj(1, "app"), proj(2, "gone", false)];
  it("prefers the conversation that was open when Zeus-Agent was closed", () => {
    const last = sess(5, 1, "last");
    expect(pickResume(saved(last), [sess(9, 1), sess(8, 1)], folders)?.session.id).toBe(5);
  });
  it("falls back to the most recently used one in the history", () => {
    expect(pickResume(saved(null), [sess(9, 1), sess(8, 1)], folders)?.session.id).toBe(9);
    expect(pickResume(null, [sess(7, 1)], folders)?.session.id).toBe(7);
  });
  it("knows a conversation in a folder from a chat with none", () => {
    expect(pickResume(null, [sess(3, 1)], folders)?.folder?.name).toBe("app");
    expect(pickResume(null, [sess(4, 99)], folders)?.folder).toBeNull();                     // its project is the hidden no-folder one
  });
  it("skips a conversation whose folder no longer exists", () => {
    expect(pickResume(saved(sess(6, 2)), [sess(9, 1)], folders)?.session.id).toBe(9);
  });
  it("offers nothing when there is no history", () => {
    expect(pickResume(null, [], folders)).toBeNull();
    expect(pickResume(saved(null), [], [])).toBeNull();
  });
});
