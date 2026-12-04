import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { Button } from "../../components/ui/button";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";
import type { MemoryTarget } from "../../services/types";

const HELP = {
  user: "Who you are: your preferences, how you like answers, the tools and languages you use. Zeus-Agent reads it at the start of every conversation in every project; it can also add to it when you ask it to remember something about you.",
  notes: "Zeus-Agent's own notes that apply everywhere: facts about this computer, conventions that hold in all your projects, lessons it learned. Keep them short; the store is small on purpose.",
} as const;

/** One of the two memories that follow you across projects. Entries are separated by a line with §; each store has a small limit, shown as it fills. */
export function GlobalMemory({ target }: { target: "user" | "notes" }) {
  const { toast } = useApp();
  const [info, setInfo] = useState<MemoryTarget | null>(null);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setError(null); setNote(""); api.memoryTargets().then((m) => { setInfo(m[target]); setText(m[target].text); }).catch((e) => setError(String(e instanceof Error ? e.message : e))); }, [target]);
  const apply = async (body: { text?: string; note?: string }, done: string) => {
    setBusy(true); setError(null);
    try { const m = await api.putMemoryTarget(target, body); setInfo(m); setText(m.text); setNote(""); toast(done, "success"); }
    catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); }
  };
  const used = text.length, limit = info?.limit ?? 1;
  return (
    <div className="space-y-3 text-sm" data-testid={`memory-${target}`}>
      <p className="text-xs text-muted">{HELP[target]}</p>
      <div className="flex gap-2">
        <input aria-label="Add an entry" value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && note.trim()) void apply({ note }, "Saved."); }} placeholder={target === "user" ? "e.g. Prefers short answers and metric units" : "e.g. This laptop has 16 GB of RAM"}
          className="h-9 min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 text-xs outline-none focus:border-accent" data-testid="memory-global-note" />
        <Button size="sm" variant="secondary" disabled={busy || !note.trim()} onClick={() => void apply({ note }, "Saved.")}>Add</Button>
      </div>
      <textarea aria-label={info?.label ?? "Memory"} value={text} onChange={(e) => setText(e.target.value)} rows={10} spellCheck={false} data-testid="memory-global-text"
        placeholder={"One entry per paragraph; a line with § between entries.\n\nPrefers short answers\n§\nUses Linux and Python"}
        className="w-full resize-y rounded-md border border-border bg-surface-2 p-2 font-mono text-xs outline-none focus:border-accent" />
      {error && <div className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger" role="alert" data-testid="memory-global-error">{error}</div>}
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1"><div className="h-1.5 overflow-hidden rounded bg-surface-2"><div className={used > limit ? "h-full bg-danger" : used > limit * 0.8 ? "h-full bg-warn" : "h-full bg-accent"} style={{ width: `${Math.min(100, (used / limit) * 100)}%` }} /></div>
          <div className={used > limit ? "mt-0.5 text-xs text-danger" : "mt-0.5 text-xs text-muted"} data-testid="memory-global-usage">{used.toLocaleString()} / {limit.toLocaleString()} characters{info ? ` · ${info.path}` : ""}</div></div>
        <Button disabled={busy || !info || text === info.text || used > limit} onClick={() => void apply({ text }, "Memory saved.")} data-testid="memory-global-save"><Save size={13} /> Save</Button>
      </div>
    </div>
  );
}
