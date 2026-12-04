import type { LogEvent } from "../../services/types";

/** The filters of the Events tab: a label and the canonical names (a `*` suffix is a family) the server is asked for; an empty list is everything. */
export const EVENT_FILTERS: { id: string; label: string; names: string }[] = [
  { id: "all", label: "All", names: "" },
  { id: "steps", label: "Steps", names: "tool.*,command.end,file.changed" },
  { id: "model", label: "Model", names: "model.text,model.usage,model.request,context.*" },
  { id: "permissions", label: "Permissions", names: "permission.*,policy.*,sandbox.*" },
  { id: "problems", label: "Problems", names: "error,notice,policy.*,sandbox.denied" },
];

const str = (v: unknown, n = 120) => { const s = typeof v === "string" ? v : v == null ? "" : JSON.stringify(v); return s.length > n ? s.slice(0, n) + "…" : s; };

/** One line for an event: what happened, in the words a person reads (the raw record opens below it). */
export function summarize(e: LogEvent): string {
  const d = e.data;
  switch (e.name) {
    case "tool.start": return `${str(d.name, 40)} ${str((d.args as Record<string, unknown> | undefined)?.path ?? (d.args as Record<string, unknown> | undefined)?.command ?? "", 80)}`.trim();
    case "tool.result": return `${d.ok === false ? "failed: " : ""}${str(d.output, 100)}`;
    case "model.text": return d.has_tool_calls && !d.text ? "(works with tools)" : str(d.text, 120);
    case "model.usage": return `${d.prompt_tokens ?? "?"} tokens in, ${d.output_tokens ?? "?"} out`;
    case "model.request": return `${str(d.model, 30)}, ${d.messages ?? "?"} messages, about ${d.tokens_estimate ?? "?"} tokens`;
    case "context.trimmed": return `${d.before ?? "?"} tokens cut down: ${d.shortened ?? 0} shortened, ${d.dropped ?? 0} dropped`;
    case "context.compacted": return "the conversation was summarised to fit";
    case "permission.asked": return `${str(d.action, 30)} ${str(d.target, 80)}`.trim();
    case "permission.decided": return `${d.allowed ? "allowed" : "denied"} ${str(d.action, 24)} ${str(d.target, 80)}`.trim();
    case "file.changed": return `${str(d.op, 12)} ${str(d.path, 100)}`.trim();
    case "command.start": return str(d.command, 120);
    case "command.end": return `exit ${d.exit_code ?? "?"}`;
    case "run.end": return str(d.status, 40);
    case "stage.start": return "phase started";
    case "orchestrator": return `${str(d.status, 20)} ${str(d.reason, 100)}`.trim();
    case "notice": case "error": return str(d.text ?? d.message, 140);
    default: return str(d.text ?? d.message ?? d.name ?? d.reason ?? "", 120);
  }
}

export const tone = (e: LogEvent): "bad" | "warn" | "normal" =>
  e.name === "error" || e.name === "sandbox.denied" || (e.name === "tool.result" && e.data.ok === false) ? "bad" : e.name === "policy.refused" || e.name === "context.trimmed" || (e.name === "notice" && e.data.level === "error") ? "warn" : "normal";
