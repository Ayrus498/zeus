import type { LaunchKind, LaunchPlan, LaunchResult } from "../../services/types";

/** What the Launch button promises, by the kind of project. */
export const LAUNCH_VERB: Record<LaunchKind, string> = { web: "Start and open in the browser", static: "Open in the browser", terminal: "Run in a terminal", desktop: "Run", unknown: "Launch" };
export const KIND_LABEL: Record<LaunchKind, string> = { web: "Web server", static: "Web page", terminal: "Terminal program", desktop: "Window program", unknown: "Not known yet" };

/** The message after a successful launch. */
export function launched(r: LaunchResult): string {
  if (r.note) return r.note;
  if (r.kind === "web") return r.already ? `Opened ${r.url} in your browser (the server was already running).` : `Started the server and opened ${r.url} in your browser.`;
  if (r.kind === "static") return "Opened the page in your browser.";
  if (r.kind === "terminal") return `Running in ${r.terminal ?? "a terminal"}: ${r.command ?? ""}`;
  return `Started: ${r.command ?? ""}`;
}

/** Whether Launch can do anything: every stage approved and something to run. */
export const canLaunch = (plan: LaunchPlan, ready: boolean): boolean => ready && plan.kind !== "unknown";

/** A port field's text as a number the backend accepts (blank or nonsense: none). */
export function toPort(text: string): number | null {
  const n = Number(text.trim());
  return Number.isInteger(n) && n >= 1 && n <= 65535 ? n : null;
}
