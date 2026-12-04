import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Bug, CheckCircle2, CircleAlert, FileCode2, Loader2, Sparkles, Workflow } from "lucide-react";
import { cn } from "../../lib/utils";
import { orchApi } from "../../services/api";
import type { DebugEntry, DebugView, OrchView, ThreadMsg } from "../../services/types";
import { OrchIntro } from "./OrchIntro";
import { outcomeLine, STATUS_TEXT } from "./debugUi";
import { messageLabel, threadOf } from "./promptUi";
import { stageTitle } from "./phaseUi";

/** What the debugger did for one report: its report, the files it changed and the tests, or (while it works) its latest steps. */
function DebugResult({ entry, steps }: { entry: DebugEntry; steps: DebugView["steps"] }) {
  return (
    <div className="space-y-1.5" data-testid="orch-debug-entry" data-status={entry.status}>
      <div className="flex items-center gap-1.5 font-medium">
        {entry.status === "running" ? <Loader2 size={13} className="animate-spin text-accent" /> : entry.status === "done" ? <CheckCircle2 size={13} className="text-ok" /> : <CircleAlert size={13} className="text-danger" />}
        <span>{STATUS_TEXT[entry.status]}</span>{entry.status !== "running" && <span className="font-normal text-muted" data-testid="orch-debug-outcome">· {outcomeLine(entry)}</span>}
        {entry.skills.length > 0 && <span className="ml-auto flex items-center gap-1 text-accent" title="Skills used"><Sparkles size={11} />{entry.skills.join(", ")}</span>}</div>
      {entry.status === "running" && <ol className="space-y-0.5 font-mono text-[11px] text-muted" data-testid="orch-debug-steps">{steps.map((s, i) => <li key={i} className={s.ok ? "" : "text-danger"}><span className="text-accent">{s.tool}</span> {s.args}</li>)}</ol>}
      {entry.summary && <div className="whitespace-pre-wrap" data-testid="orch-debug-summary">{entry.summary}</div>}
      {entry.files.length > 0 && <div className="flex flex-wrap gap-1">{entry.files.map((f) => <span key={f} className="flex items-center gap-1 rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[10px]"><FileCode2 size={10} />{f}</span>)}</div>}
      {entry.tests.startsWith("failed") && <div className="text-danger">{entry.tests}</div>}
      {entry.launch && <div className={entry.launch.startsWith("ok") ? "text-ok" : "text-danger"} data-testid="orch-debug-launch">Launch check · {entry.launch}</div>}
    </div>
  );
}

/** The conversation beside the pipeline: what you sent (the request, feedback for a stage, a change request, a debug report) and what came back (a stage is ready, an approval, what the debugger
 *  found and changed). The pipeline itself is monitored on the right. */
export function Conversation({ view, pid, pipeline, onExample }: { view: OrchView; pid: number; pipeline: string; onExample(text: string): void }) {
  const msgs = threadOf(view.thread, view.request);
  const [dbg, setDbg] = useState<DebugView | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const wantsDebug = msgs.some((m) => m.kind === "debug");
  const load = useCallback(() => orchApi(pipeline).debugView(pid).then(setDbg).catch(() => setDbg(null)), [pid, pipeline]);
  const lastId = msgs.at(-1)?.id;
  useEffect(() => { if (wantsDebug) void load(); }, [wantsDebug, lastId, load]);
  useEffect(() => { if (!dbg?.running) return; const t = setInterval(() => void load(), 1500); return () => clearInterval(t); }, [dbg?.running, load]);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [lastId, dbg?.steps.length, dbg?.running]);
  const entry = (ref?: string) => dbg?.entries.find((e) => e.id === ref);
  const stageName = (n: number) => view.stages.find((s) => s.n === n)?.name ?? stageTitle(n);
  const answered = new Set(msgs.filter((m) => m.role === "system" && m.kind === "debug").map((m) => m.ref));
  const live = dbg?.entries.find((e) => e.status === "running" && !answered.has(e.id));
  if (!msgs.length) return <OrchIntro project={view.project.name} onExample={onExample} />;
  return (
    <div className="space-y-3" data-testid="orch-conversation">
      {msgs.map((m: ThreadMsg) => m.role === "user" ? (
        <div key={m.id} className="ml-auto max-w-[88%]" data-testid={m.kind === "request" ? "orch-request-bubble" : "orch-user-message"} data-kind={m.kind}>
          <div className="mb-0.5 flex items-center justify-end gap-1 text-[10px] font-medium uppercase tracking-wide text-muted">{m.kind === "debug" && <Bug size={10} />}{messageLabel(m, stageName)}</div>
          <div className="whitespace-pre-wrap rounded-2xl rounded-br-sm bg-surface-2 px-4 py-2 text-sm">{m.text}</div>
        </div>
      ) : m.kind === "debug" ? (
        <div key={m.id} className="max-w-[92%] rounded-xl border border-border bg-surface px-3 py-2 text-xs" data-testid="orch-system-message" data-kind="debug">
          <div className="mb-1 flex items-center gap-1 text-[10px] font-medium uppercase tracking-wide text-accent"><Bug size={10} />Debugger</div>
          {entry(m.ref) ? <DebugResult entry={entry(m.ref)!} steps={dbg?.steps ?? []} /> : <div className="whitespace-pre-wrap">{m.text}</div>}
        </div>
      ) : (
        <div key={m.id} className={cn("flex max-w-[92%] items-start gap-1.5 text-xs", m.status === "failed" ? "text-danger" : "text-muted")} data-testid="orch-system-message" data-kind={m.kind}>
          {m.status === "failed" ? <AlertTriangle size={12} className="mt-0.5 shrink-0" /> : m.kind === "approved" ? <CheckCircle2 size={12} className="mt-0.5 shrink-0 text-ok" /> : <Workflow size={12} className="mt-0.5 shrink-0 text-accent" />}
          <span className="whitespace-pre-wrap">{m.text}</span>
        </div>))}
      {live && <div className="max-w-[92%] rounded-xl border border-accent/40 bg-surface px-3 py-2 text-xs" data-testid="orch-system-message" data-kind="debug-live">
        <div className="mb-1 flex items-center gap-1 text-[10px] font-medium uppercase tracking-wide text-accent"><Bug size={10} />Debugger</div><DebugResult entry={live} steps={dbg?.steps ?? []} /></div>}
      <div ref={bottom} />
    </div>
  );
}
