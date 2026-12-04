import type { OrchStatus, PermissionRequest } from "../../services/types";

/** One line of what a stage is doing, for the pipeline view. */
export interface FeedLine { id: number; kind: "tool" | "text" | "notice" | "error" | "end"; text: string }

export const STATUS_LABEL: Record<OrchStatus, string> = { pending: "Not started", running: "Running", review: "Waiting for your approval", approved: "Approved", stale: "Needs redoing", failed: "Failed" };

/** Short description of an agent event (null: not worth a line). Streaming text is merged into the last text line by `addToFeed`. */
export function describe(ev: Record<string, any>): Omit<FeedLine, "id"> | null {      // eslint-disable-line @typescript-eslint/no-explicit-any
  switch (ev.type) {
    case "run_start": return { kind: "notice", text: `${String(ev.agent ?? "agent").replace(/-/g, " ")} started` };
    case "tool_call": {
      const a = ev.args ?? {};
      return { kind: "tool", text: `${ev.name} ${a.path ?? a.command ?? ""}`.trim() };
    }
    case "tool_result": return ev.ok === false ? { kind: "error", text: `${ev.name} failed: ${String(ev.output ?? "").split("\n")[0].slice(0, 160)}` } : null;
    case "notice": return { kind: ev.level === "error" ? "error" : "notice", text: String(ev.text ?? "") };
    case "error": return { kind: "error", text: String(ev.message ?? "error") };
    case "skills_used": return { kind: "notice", text: `skills: ${(ev.skills ?? []).map((s: { name: string }) => s.name).join(", ")}` };
    case "run_end": return { kind: "end", text: ev.status === "completed" ? "finished" : `ended: ${ev.status}` };
    default: return null;
  }
}

/** Append an event to the feed (keeps the last 60 lines; streaming tokens extend one text line). */
export function addToFeed(feed: FeedLine[], ev: Record<string, any>, nextId: () => number): FeedLine[] {   // eslint-disable-line @typescript-eslint/no-explicit-any
  if (ev.type === "token" && typeof ev.text === "string") {
    const last = feed[feed.length - 1];
    if (last?.kind === "text") return [...feed.slice(0, -1), { ...last, text: (last.text + ev.text).slice(-300) }];
    return [...feed, { id: nextId(), kind: "text" as const, text: ev.text.slice(-300) }].slice(-60);
  }
  const d = describe(ev);
  return d ? [...feed, { id: nextId(), ...d } as FeedLine].slice(-60) : feed;
}

/** The permission requests among the events: add on `permission_request`, drop on a response. */
export const pendingOf = (list: PermissionRequest[], ev: Record<string, any>): PermissionRequest[] =>   // eslint-disable-line @typescript-eslint/no-explicit-any
  ev.type === "permission_request" ? [...list, ev as PermissionRequest] : ev.type === "run_end" ? [] : list;

/** "12 s", "3 min 4 s": a duration the way the pages show it. */
export function fmtDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds * 10) / 10} s`;
  const m = Math.floor(seconds / 60);
  return `${m} min ${Math.round(seconds - m * 60)} s`;
}

/** The pipeline's name in the window heading and the page header. */
export const ORCHESTRATOR_TITLE = "Zeus-Agentic Orchestrator";
