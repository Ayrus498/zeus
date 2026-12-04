import { stageTitle } from "./phaseUi";
import type { ThreadMsg } from "../../services/types";

/** Does a message read like an error or a problem report (a stack trace, "Error:", "cannot find", "not working")? Then the Debug prompt is probably what was meant. */
export function looksLikeError(text: string): boolean {
  const t = text.trim();
  if (t.length < 12) return false;
  return /(\bTraceback \(most recent call last\)|\bat .+\(.+:\d+:\d+\)|\b(Type|Reference|Syntax|Module|Import|Key|Value|Name)Error\b|\bError:|\bException\b|MODULE_NOT_FOUND|ENOENT|EADDRINUSE|\bcannot find\b|\bcan't find\b|\bnot working\b|\bdoesn'?t work\b|\bfailed\b|\bcrash(es|ed)?\b|\bundefined\b|\b404\b|\b500\b)/i.test(t);
}

export const KIND_LABEL: Record<ThreadMsg["kind"], string> = { request: "Request", feedback: "Feedback", change: "Change request", debug: "Debug", stage: "Pipeline", approved: "Approved", note: "Note" };

/** The heading of a message in the conversation: what it was and, for feedback and a change request, the stage it was about. */
export function messageLabel(m: ThreadMsg, stageName?: (n: number) => string): string {
  const base = KIND_LABEL[m.kind];
  if ((m.kind === "feedback" || m.kind === "change") && m.stage) return `${base} · ${stageName ? stageName(m.stage) : stageTitle(m.stage)}`;
  return base;
}

/** A conversation to show: the saved messages, or (a project made before the conversation was kept) its request as the first message. */
export function threadOf(thread: ThreadMsg[] | undefined, request: string): ThreadMsg[] {
  if (thread?.length) return thread;
  return request ? [{ id: "request", role: "user", kind: "request", text: request, at: 0 }] : [];
}
