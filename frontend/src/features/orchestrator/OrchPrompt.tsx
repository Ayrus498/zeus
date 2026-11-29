import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";
import { cn } from "../../lib/utils";

export type PromptMode = "request" | "feedback" | "change";
const MODES: { id: PromptMode; label: string; hint: string }[] = [
  { id: "request", label: "Request", hint: "Describe the software to build. Enter saves it and starts the requirements stage." },
  { id: "feedback", label: "Feedback", hint: "What to change in the stage you selected. Enter runs that stage again with it." },
  { id: "change", label: "Change request", hint: "A change to the finished project. Enter records it and marks the affected stages to be redone." },
];

/** The box under the pipeline, styled like the chat's prompt box: what you type here is the request, feedback for a stage, or a change request. */
export function OrchPrompt({ request, disabled, busy, onSubmit }: { request: string; disabled: boolean; busy: boolean; onSubmit(mode: PromptMode, text: string): void | Promise<void> }) {
  const [mode, setMode] = useState<PromptMode>(request ? "feedback" : "request");
  const [text, setText] = useState("");
  useEffect(() => { setMode((m) => (request ? (m === "request" ? "feedback" : m) : "request")); }, [!!request]);       // a pipeline with no request yet starts with the Request box (also when you switch to one)   // eslint-disable-line react-hooks/exhaustive-deps
  const cur = MODES.find((m) => m.id === mode)!;
  const go = () => { const t = text.trim(); if (!t || disabled || busy) return; void Promise.resolve(onSubmit(mode, t)).then(() => setText("")); };
  return (
    <div className="border-t border-border px-4 pb-3 pt-2" data-testid="orch-prompt">
      <div className="mb-1.5 flex gap-1" role="tablist" aria-label="What the box sends">
        {MODES.map((m) => (
          <button key={m.id} role="tab" aria-selected={mode === m.id} data-testid={`orch-mode-${m.id}`} onClick={() => setMode(m.id)}
            className={cn("cursor-pointer rounded-md px-2 py-0.5 text-[11px]", mode === m.id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}>{m.label}</button>))}
      </div>
      <div className="flex items-end gap-2 rounded-xl border border-border bg-surface p-2 focus-within:border-accent">
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} data-testid="orch-input" aria-label={cur.label} placeholder={`${cur.hint}  (Shift+Enter for a new line)`}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
          className="min-h-12 flex-1 resize-none bg-transparent text-sm outline-none placeholder:text-muted" />
        <button type="button" onClick={go} disabled={disabled || busy || !text.trim()} aria-label="Send" data-testid="orch-send"
          className="grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-lg bg-accent text-accent-foreground disabled:cursor-not-allowed disabled:opacity-40"><ArrowUp size={16} /></button>
      </div>
    </div>
  );
}
