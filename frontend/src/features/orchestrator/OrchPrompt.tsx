import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";

export type Intent = "request" | "feedback" | "change" | "debug";

/** The one prompt box of the Orchestrator, styled like the chat's. What you type is a new request, feedback on a phase, a change request or an error to debug: Zeus-Agent works out which
 *  (a small model decides; start with /request, /feedback, /change or /debug to say it yourself) and the message appears in the conversation labelled with what it was taken as. */
export function OrchPrompt({ request, blocked, busy, onSubmit, prefill }: { request: string; blocked: string | null; busy: boolean; onSubmit(text: string, intent?: Intent): void | Promise<void>; prefill?: { text: string; n: number; intent?: Intent } }) {
  const [text, setText] = useState("");
  const [forced, setForced] = useState<Intent | undefined>(undefined);                           // the page knows what it is (a failed Launch is a debug report)
  useEffect(() => { if (prefill?.text) { setText(prefill.text); setForced(prefill.intent); } }, [prefill?.n]);                            // eslint-disable-line react-hooks/exhaustive-deps
  const [tried, setTried] = useState(false);                                                    // sent while blocked: the reason turns into a warning
  useEffect(() => { if (!blocked) setTried(false); }, [blocked]);
  const go = () => { const t = text.trim(); if (!t || busy) return; if (blocked) { setTried(true); return; } const how = forced; void Promise.resolve(onSubmit(t, how)).then(() => { setText(""); setForced(undefined); }); };
  const hint = request ? "Feedback on a phase, a change request, or an error to debug: Zeus-Agent works out which." : "Describe the software to build. Enter saves it and starts the requirements phase.";
  return (
    <div className="border-t border-border px-4 pb-3 pt-2" data-testid="orch-prompt">
      {blocked && <p className={`mb-1 text-[11px] ${tried ? "text-warn" : "text-muted"}`} role="status" data-testid="orch-blocked-reason">{blocked}</p>}
      <div className="flex items-end gap-2 rounded-xl border border-border bg-surface p-2 focus-within:border-accent">
        <textarea value={text} onChange={(e) => { setText(e.target.value); setForced(undefined); }} rows={2} data-testid="orch-input" aria-label="Message to the Orchestrator" placeholder={`${hint}  (Shift+Enter for a new line)`}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
          className="min-h-12 flex-1 resize-none bg-transparent text-sm outline-none placeholder:text-muted" />
        <button type="button" onClick={go} disabled={busy || !text.trim()} aria-label="Send" data-testid="orch-send"
          className="grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-lg bg-accent text-accent-foreground disabled:cursor-not-allowed disabled:opacity-40"><ArrowUp size={16} /></button>
      </div>
      {request && <p className="mt-1 text-[10px] text-muted" data-testid="orch-prompt-note">New request, feedback, change request or error: one box. Say it yourself with /request, /feedback, /change or /debug.</p>}
    </div>
  );
}
