import type { ConsoleLine } from "../../services/types";

export const MAX_IN_MEMORY = 3000;                    // lines the page holds for one console (the rest is on disk and loads when you scroll up)

/** Add lines that arrived (newer than what is shown): duplicates are dropped, the order is by number, and the oldest go when there are too many. */
export function appendLines(have: ConsoleLine[], incoming: ConsoleLine[]): ConsoleLine[] {
  if (!incoming.length) return have;
  const last = have.at(-1)?.n ?? 0;
  const fresh = incoming.filter((l) => l.n > last);
  if (!fresh.length) return have;
  const all = [...have, ...fresh];
  return all.length > MAX_IN_MEMORY ? all.slice(all.length - MAX_IN_MEMORY) : all;
}

/** Add older lines in front (what loads when you scroll to the top). */
export function prependLines(have: ConsoleLine[], older: ConsoleLine[]): ConsoleLine[] {
  const first = have[0]?.n ?? Infinity;
  const fresh = older.filter((l) => l.n < first);
  return fresh.length ? [...fresh, ...have] : have;
}

/** Is the reader at the bottom (so new lines should keep it there) or have they scrolled up to read? */
export const nearBottom = (el: { scrollHeight: number; scrollTop: number; clientHeight: number }, slack = 24): boolean => el.scrollHeight - el.scrollTop - el.clientHeight <= slack;

export const KIND_CLASS: Record<ConsoleLine["kind"], string> = {
  tool: "text-accent", text: "text-foreground", notice: "text-muted", error: "text-danger", end: "text-ok", out: "text-muted", result: "text-ok", ask: "text-warn",
};
export const KIND_MARK: Record<ConsoleLine["kind"], string> = { tool: "▸", text: " ", notice: "·", error: "✗", end: "■", out: "│", result: "✓", ask: "?" };

export const clock = (t: number): string => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** The console as plain text (what Copy puts on the clipboard). */
export const asText = (lines: ConsoleLine[]): string => lines.map((l) => `${clock(l.t)} ${l.text}`).join("\n");
