import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, Copy } from "lucide-react";
import { copyText } from "../file-explorer/fileMenu";
import { cn } from "../../lib/utils";
import { orchApi } from "../../services/api";
import type { ConsoleLine } from "../../services/types";
import { appendLines, asText, clock, KIND_CLASS, KIND_MARK, nearBottom, prependLines } from "./consoleUi";

/** The console of one phase: lines are added at the bottom as the agent works and the view follows them while you are at the bottom; scroll up to read earlier lines (older ones load from the
 *  project's .zeus folder when you reach the top). Nothing is lost when the page is reloaded: the lines are read back from disk. */
export function OrchConsole({ pid, pipeline, stage, running, notify }: { pid: number; pipeline: string; stage: number; running: boolean; notify?(text: string): void }) {
  const [lines, setLines] = useState<ConsoleLine[]>([]);
  const [more, setMore] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [away, setAway] = useState(false);                                  // scrolled up: new lines do not pull the view down
  const box = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const olderBusy = useRef(false);
  const keep = useRef<number | null>(null);                                  // the height before older lines were added: the view stays where it was
  const lastN = useRef(0);
  lastN.current = lines.at(-1)?.n ?? 0;

  useEffect(() => {
    let live = true;
    setLines([]); setLoaded(false); follow.current = true; setAway(false);
    orchApi(pipeline).console(pid, { stage, limit: 200 }).then((p) => { if (live) { setLines(p.lines); setMore(p.more); setLoaded(true); } }).catch(() => live && setLoaded(true));
    return () => { live = false; };
  }, [pid, pipeline, stage]);

  const fetchNew = useCallback(() => orchApi(pipeline).console(pid, { stage, after: lastN.current, limit: 500 }).then((p) => setLines((l) => appendLines(l, p.lines))).catch(() => undefined), [pid, pipeline, stage]);
  useEffect(() => { if (!running) { void fetchNew(); return; } const t = setInterval(() => void fetchNew(), 1000); return () => clearInterval(t); }, [running, fetchNew]);       // (once more when it ends: the last lines)

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    if (keep.current !== null) { el.scrollTop += el.scrollHeight - keep.current; keep.current = null; return; }
    if (follow.current) el.scrollTop = el.scrollHeight;
  }, [lines]);

  const older = useCallback(async () => {
    if (olderBusy.current || !more || !lines.length) return;
    olderBusy.current = true;
    try {
      const p = await orchApi(pipeline).console(pid, { stage, before: lines[0].n, limit: 200 });
      keep.current = box.current?.scrollHeight ?? null;
      setLines((l) => prependLines(l, p.lines)); setMore(p.more);
    } catch { /* the next scroll tries again */ } finally { olderBusy.current = false; }
  }, [more, lines, pid, pipeline, stage]);

  const onScroll = () => {
    const el = box.current;
    if (!el) return;
    follow.current = nearBottom(el);
    setAway(!follow.current);
    if (el.scrollTop < 16) void older();
  };
  const jump = () => { const el = box.current; if (el) { el.scrollTop = el.scrollHeight; follow.current = true; setAway(false); } };
  if (loaded && !lines.length && !running) return null;
  return (
    <div className="relative overflow-hidden rounded-lg border border-border bg-background" data-testid={`orch-console-${stage}`} data-lines={lines.length}>
      <div className="flex items-center gap-2 border-b border-border px-2 py-1 text-[10px] uppercase tracking-wide text-muted">Console <span className="font-mono normal-case" data-testid={`orch-console-count-${stage}`}>{lines.length}{more ? "+" : ""} lines</span>
        {running && <span className="text-accent normal-case">live</span>}
        <button type="button" className="ml-auto cursor-pointer rounded p-0.5 hover:text-foreground" aria-label="Copy the console" title="Copy the lines shown"
          onClick={() => void copyText(asText(lines)).then((ok) => notify?.(ok ? "Console copied." : "Could not copy to the clipboard."))}><Copy size={11} /></button></div>
      <div ref={box} onScroll={onScroll} className="max-h-56 min-h-16 overflow-y-auto overflow-x-hidden px-2 py-1 font-mono text-[11px] leading-[1.45]" role="log" aria-live="off" aria-label={`Console of phase ${stage}`} data-testid={`orch-console-box-${stage}`}>
        {more && <button type="button" onClick={() => void older()} className="mb-1 block w-full cursor-pointer text-center text-[10px] text-muted hover:text-foreground" data-testid={`orch-console-older-${stage}`}>Earlier lines… (scroll up or click)</button>}
        {!loaded && <div className="text-muted">Loading…</div>}
        {loaded && !lines.length && <div className="text-muted">Waiting for the first line…</div>}
        {lines.map((l) => (
          <div key={l.n} className={cn("flex gap-1.5 whitespace-pre-wrap break-words", KIND_CLASS[l.kind])} data-testid="orch-console-line" data-kind={l.kind}>
            <span className="shrink-0 select-none text-muted/60" title={clock(l.t)}>{KIND_MARK[l.kind]}</span><span className="min-w-0 flex-1">{l.text}</span></div>))}
      </div>
      {away && <button type="button" onClick={jump} className="absolute bottom-2 right-3 flex cursor-pointer items-center gap-1 rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] shadow" data-testid={`orch-console-jump-${stage}`}><ArrowDown size={10} />Latest</button>}
    </div>
  );
}
