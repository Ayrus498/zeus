import type { DebugEntry } from "../../services/types";

export const STATUS_TEXT: Record<DebugEntry["status"], string> = { running: "Investigating…", done: "Done", failed: "Stopped" };

/** A report is worth sending when it says something; Ctrl/Cmd+Enter sends. */
export const canSend = (text: string, busy: boolean): boolean => !busy && text.trim().length > 0;

/** What the debugger changed and whether the tests still pass, in one line for the entry's header. */
export function outcomeLine(e: DebugEntry): string {
  const files = e.files.length ? `${e.files.length} file${e.files.length === 1 ? "" : "s"} changed` : "nothing changed";
  const tests = e.tests === "passed" ? "tests pass" : e.tests.startsWith("failed") ? "tests fail" : e.tests === "denied" ? "tests not allowed to run" : "tests not run";
  const run = e.launch?.startsWith("ok") ? " · it starts" : e.launch?.startsWith("failed") ? " · it does not start" : "";   // the debugger started the project to confirm the fix
  return `${files} · ${tests}${run}`;
}

/** The text put in the Debug box when a Launch fails: the error as it was, ready to send or to add a concern to. */
export function launchReport(error: string): string {
  return `Launch failed with this error:\n\n${error.trim()}\n\nWhat I expected: `;
}
