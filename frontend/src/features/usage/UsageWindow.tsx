import { useEffect, useMemo, useRef, useState } from "react";
import { Activity, Copy, Download, FileUp, Pause, Play, RefreshCw, TriangleAlert, X, Zap } from "lucide-react";
import { Select } from "../../components/ui/select";
import { cn } from "../../lib/utils";
import { Chart, Legend, type Series } from "./charts";
import { cumulativeTokens, fmtAxis, fmtClock, fmtMs, fmtSpeed, fmtTok, lastN, modelsText, sessionLabel, timeBreakdown } from "./format";
import { USAGE_CHANNEL } from "./openUsageWindow";
import { useUsageData } from "./useUsageData";
import { downloadText, MAX_BYTES, parseUsageFile, toDetail, toList, type UsageFile } from "./usageFile";
import { api } from "../../services/api";
import type { UsageSessionData, UsageSessionRow, UsageSessions } from "../../services/types";

const SHOWN = 200;                                        // calls drawn in the charts
const C = { input: "var(--color-accent)", output: "var(--color-ok)", warn: "var(--color-warn)", muted: "var(--color-muted)" };

function Card({ title, value, sub, hint }: { title: string; value: string; sub?: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-3" title={hint} data-testid={`usage-card-${title.toLowerCase().replace(/[^a-z]+/g, "-")}`}>
      <div className="text-[11px] text-muted">{title}</div>
      <div className="mt-0.5 font-mono text-xl font-semibold tabular-nums leading-tight">{value}</div>
      {sub && <div className="mt-0.5 truncate font-mono text-[10px] text-muted">{sub}</div>}
    </div>
  );
}

function Panel({ title, note, legend, children }: { title: string; note?: string; legend?: Series[]; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-3">
      <div className="mb-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5"><h3 className="text-xs font-medium">{title}</h3>{note && <span className="text-[11px] text-muted">{note}</span>}<span className="ml-auto">{legend && <Legend series={legend} />}</span></div>
      {children}
    </section>
  );
}

/** Every conversation as a bar of its tokens (input + output); click one to open it. */
function AllConversations({ list, onPick }: { list: UsageSessions; onPick: (id: number) => void }) {
  const rows = useMemo(() => [...list.sessions].sort((a, b) => b.input_tokens + b.output_tokens - (a.input_tokens + a.output_tokens)).slice(0, 15), [list]);
  const max = Math.max(1, ...rows.map((r) => r.input_tokens + r.output_tokens));
  const t = list.totals;
  return (
    <div className="space-y-4" data-testid="usage-all">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Card title="Total tokens" value={fmtTok(t.input_tokens + t.output_tokens)} sub={`in ${fmtTok(t.input_tokens)} · out ${fmtTok(t.output_tokens)}`} />
        <Card title="Input tokens" value={fmtTok(t.input_tokens)} hint="Prompt tokens the models read" />
        <Card title="Output tokens" value={fmtTok(t.output_tokens)} hint="Tokens the models wrote" />
        <Card title="Conversations" value={fmtTok(t.sessions)} />
      </div>
      <Panel title="Tokens per conversation" note={rows.length < list.sessions.length ? `the ${rows.length} largest of ${list.sessions.length}` : undefined} legend={[{ key: "i", label: "Input", color: C.input, values: [] }, { key: "o", label: "Output", color: C.output, values: [] }]}>
        {!rows.length && <div className="py-6 text-center text-xs text-muted">No conversations yet.</div>}
        <ul className="space-y-1">
          {rows.map((r) => (
            <li key={r.id}>
              <button className="group flex w-full cursor-pointer items-center gap-3 rounded px-1 py-1 text-left hover:bg-surface-2" onClick={() => onPick(r.id)} data-testid="usage-all-row" title={sessionLabel(r)}>
                <span className="w-44 shrink-0 truncate text-xs">{r.title === "New session" && !r.has_folder ? "New chat" : r.title}<span className="block truncate text-[10px] text-muted">{r.project ?? "no folder"}</span>
                  <span className="block truncate font-mono text-[10px] text-accent" data-testid="usage-all-models" title={(r.models ?? []).map((m) => `${m.model ?? "unknown model"}: ${m.calls} responses, in ${fmtTok(m.input)}, out ${fmtTok(m.output)}`).join("\n")}>{modelsText(r.models) || "no responses yet"}</span></span>
                <span className="flex h-3 min-w-0 flex-1 overflow-hidden rounded bg-surface-2">
                  <span className="h-full" style={{ width: `${(r.input_tokens / max) * 100}%`, background: C.input }} />
                  <span className="h-full" style={{ width: `${(r.output_tokens / max) * 100}%`, background: C.output }} />
                </span>
                <span className="w-24 shrink-0 text-right font-mono text-[11px] tabular-nums">{fmtTok(r.input_tokens + r.output_tokens)}</span>
              </button>
            </li>))}
        </ul>
      </Panel>
    </div>
  );
}

function SessionView({ d }: { d: UsageSessionData }) {
  const { summary: sm, session: s } = d;
  const turns = useMemo(() => lastN(d.turns, SHOWN), [d.turns]);
  const first = sm.turns - d.turns.length;                                           // calls before the ones sent (a very long conversation)
  const labels = useMemo(() => turns.map((t, i) => `#${first + (d.turns.length - turns.length) + i + 1} · ${fmtClock(t.created)}`), [turns, first, d.turns.length]);
  const charts = useMemo(() => {
    const br = turns.map(timeBreakdown);
    return {
      tokens: [{ key: "in", label: "Input", color: C.input, values: turns.map((t) => t.prompt_tokens) }, { key: "out", label: "Output", color: C.output, values: turns.map((t) => t.completion_tokens) }] as Series[],
      latency: [{ key: "first", label: "First token", color: C.input, values: turns.map((t) => t.first_token_ms) }, { key: "total", label: "Whole answer", color: C.warn, values: turns.map((t) => t.total_ms) }] as Series[],
      speed: [{ key: "tps", label: "Speed", color: C.output, values: turns.map((t) => t.tokens_per_sec) }] as Series[],
      time: [{ key: "load", label: "Loading the model", color: C.warn, values: br.map((b) => b.load) }, { key: "prompt", label: "Reading the prompt", color: C.input, values: br.map((b) => b.prompt) },
             { key: "gen", label: "Writing the answer", color: C.output, values: br.map((b) => b.generation) }, { key: "other", label: "Other", color: C.muted, values: br.map((b) => b.other) }] as Series[],
      running: [{ key: "sum", label: "Tokens so far", color: C.input, values: cumulativeTokens(d.turns).slice(-turns.length) }] as Series[],
    };
  }, [turns, d.turns]);
  const last = d.turns[d.turns.length - 1];
  const ctx = last?.ctx ?? s.num_ctx;
  const used = last ? last.prompt_tokens + last.completion_tokens : 0;
  const note = turns.length < sm.turns ? `the last ${turns.length} of ${sm.turns} responses` : undefined;
  const rows = useMemo(() => [...lastN(d.turns, 200)].reverse(), [d.turns]);
  return (
    <div className="space-y-4" data-testid="usage-session">
      <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs" data-testid="usage-models">
        <span className="text-muted">{(d.models?.length ?? 0) > 1 ? "Generated by these models (the conversation changed model)" : "Generated by"}</span>
        {(d.models ?? []).length === 0 ? <span className="ml-2 text-muted">no responses yet</span> : (
          <ul className="mt-1 flex flex-wrap gap-x-5 gap-y-1">{d.models!.map((m) => (
            <li key={m.model ?? "unknown"} className="flex items-baseline gap-1.5" data-testid="usage-model"><span className="font-mono font-medium text-accent">{m.model ?? "unknown model"}</span>
              <span className="font-mono text-[11px] text-muted tabular-nums">{m.calls} {m.calls === 1 ? "response" : "responses"} · in {fmtTok(m.input)} · out {fmtTok(m.output)}</span></li>))}</ul>)}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Card title="Tokens" value={fmtTok(s.input_tokens + s.output_tokens)} sub={`in ${fmtTok(s.input_tokens)} · out ${fmtTok(s.output_tokens)}`} hint="Reported by Ollama for the whole conversation" />
        <Card title="Responses" value={fmtTok(sm.turns)} sub={`${d.turns.reduce((n, t) => n + t.tool_calls, 0)} tool calls`} hint="Model calls: one prompt can take several (each tool result goes back to the model)" />
        <Card title="Time to first token" value={fmtMs(sm.first_token_ms.avg)} sub={`median ${fmtMs(sm.first_token_ms.median)} · p95 ${fmtMs(sm.first_token_ms.p95)}`} hint="From sending the request until the model starts to answer (includes loading the model)" />
        <Card title="Response time" value={fmtMs(sm.total_ms.avg)} sub={`median ${fmtMs(sm.total_ms.median)} · max ${fmtMs(sm.total_ms.max)}`} hint="From sending the request until the answer is complete" />
        <Card title="Speed" value={fmtSpeed(sm.tokens_per_sec.avg)} sub={`best ${fmtSpeed(sm.tokens_per_sec.max)}`} hint="Tokens written per second while generating" />
        <Card title="Processing time" value={fmtMs(sm.busy_ms)} sub="all responses together" hint="Total time the model spent answering in this conversation" />
      </div>
      {sm.partial && <div className="rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-xs text-warn" data-testid="usage-partial">{sm.turns === 0 ? `The ${fmtTok(s.input_tokens + s.output_tokens)} tokens of this conversation were counted before per-response details were kept. The next prompt starts the charts.` : `This conversation counted ${fmtTok(s.input_tokens + s.output_tokens)} tokens before per-response details were kept; the charts show the ${fmtTok(sm.recorded_input + sm.recorded_output)} recorded since.`}</div>}
      {ctx && last ? (
        <div className="rounded-lg border border-border bg-surface p-3" title="Prompt + answer tokens of the last model call, against the context window of the conversation">
          <div className="mb-1 flex justify-between text-[11px] text-muted"><span>Context window in use (last response)</span><span className="font-mono">{fmtTok(used)} / {fmtTok(ctx)} · {Math.min(100, Math.round((used / ctx) * 100))}%</span></div>
          <div className="h-1.5 overflow-hidden rounded bg-surface-2"><div className="h-full bg-accent" style={{ width: `${Math.min(100, (used / ctx) * 100)}%` }} /></div>
        </div>) : null}
      {!d.turns.length ? <div className="rounded-lg border border-border bg-surface p-8 text-center text-xs text-muted" data-testid="usage-empty">No model calls recorded for this conversation yet. Send a prompt and the charts fill in.</div> : (
        <div className="grid gap-4 xl:grid-cols-2">
          <Panel title="Tokens per response" note={note} legend={charts.tokens}><Chart kind="bars" series={charts.tokens} xLabels={labels} format={fmtTok} label="Tokens per response" /></Panel>
          <Panel title="Response latency" note={note} legend={charts.latency}><Chart kind="line" series={charts.latency} xLabels={labels} format={fmtMs} axis={(v) => fmtMs(v)} label="Response latency" /></Panel>
          <Panel title="Where the time went" note={note} legend={charts.time}><Chart kind="bars" series={charts.time} xLabels={labels} format={fmtMs} axis={(v) => fmtMs(v)} label="Where the time went" /></Panel>
          <Panel title="Generation speed" note={note} legend={charts.speed}><Chart kind="line" series={charts.speed} xLabels={labels} format={fmtSpeed} axis={fmtAxis} label="Generation speed" /></Panel>
          <div className="xl:col-span-2"><Panel title="Running total of tokens" note={note} legend={charts.running}><Chart kind="line" series={charts.running} xLabels={labels} format={fmtTok} label="Running total of tokens" /></Panel></div>
        </div>)}
      {d.turns.length > 0 && (
        <Panel title="Every response" note={d.truncated || rows.length < sm.turns ? `the newest ${rows.length} of ${sm.turns}` : undefined}>
          <div className="max-h-72 overflow-auto" data-testid="usage-table">
            <table className="w-full border-collapse text-left font-mono text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-surface text-muted"><tr>{["#", "Time", "Model", "In", "Out", "First token", "Total", "Speed", "Load", "Prompt", "Write"].map((h, i) => <th key={h} className={cn("px-2 py-1 font-medium", i >= 3 && "text-right")}>{h}</th>)}</tr></thead>
              <tbody>
                {rows.map((t, i) => (
                  <tr key={t.id} className="border-t border-border/60 hover:bg-surface-2/60">
                    <td className="px-2 py-1 text-muted">{sm.turns - i}</td><td className="px-2 py-1">{fmtClock(t.created)}</td><td className="max-w-[10rem] truncate px-2 py-1" title={t.model ?? ""}>{t.model ?? "–"}</td>
                    <td className="px-2 py-1 text-right">{fmtTok(t.prompt_tokens)}</td><td className="px-2 py-1 text-right">{fmtTok(t.completion_tokens)}</td>
                    <td className="px-2 py-1 text-right">{fmtMs(t.first_token_ms)}</td><td className="px-2 py-1 text-right">{fmtMs(t.total_ms)}</td><td className="px-2 py-1 text-right">{fmtSpeed(t.tokens_per_sec)}</td>
                    <td className="px-2 py-1 text-right text-muted">{fmtMs(t.load_ms)}</td><td className="px-2 py-1 text-right text-muted">{fmtMs(t.prompt_eval_ms)}</td><td className="px-2 py-1 text-right text-muted">{fmtMs(t.eval_ms)}</td>
                  </tr>))}
              </tbody>
            </table>
          </div>
        </Panel>)}
    </div>
  );
}

/** The Token usage window (opened from the main window; its own page: `?window=usage&session=<id>`). Pick any conversation to see what it cost in tokens and time. */
export function UsageWindow() {
  const param = Number(new URLSearchParams(window.location.search).get("session")) || undefined;
  const [selected, setSelected] = useState<number | "all" | undefined>(param);
  const [live, setLive] = useState(true);
  const [imported, setImported] = useState<{ name: string; file: UsageFile } | null>(null);      // a file opened with Import: shown instead of the live data
  const [note, setNote] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const live_ = useUsageData(selected === "all" || selected === undefined ? null : selected, live, !imported);
  const importedList = useMemo(() => (imported ? toList(imported.file) : null), [imported]);
  const importedDetail = useMemo(() => (imported && typeof selected === "number" ? toDetail(imported.file, selected) : null), [imported, selected]);
  const list = imported ? importedList : live_.list;
  const detail = imported ? importedDetail : live_.detail;
  const { error, updatedAt, loading, refresh } = imported ? { error: null, updatedAt: null, loading: false, refresh: () => undefined } : live_;
  useEffect(() => { document.title = "Zeus-Agent · Token usage"; }, []);
  const stamp = () => new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const exportData = async (copy: boolean) => {                                             // the conversation on screen, or all of them
    const sid = typeof selected === "number" ? selected : undefined;
    try {
      const text = imported                                                                  // an imported file is saved again as it is (the conversation on screen, or all)
        ? JSON.stringify({ ...imported.file, scope: sid ? "session" : imported.file.scope, sessions: sid ? imported.file.sessions.filter((x) => x.id === sid) : imported.file.sessions })
        : await api.usageExportText(sid);
      if (copy) { await navigator.clipboard.writeText(text); setNote({ tone: "ok", text: "The usage data (JSON) is on the clipboard." }); }
      else { const name = `zeus-usage-${sid ? `session-${sid}` : "all"}-${stamp()}.json`; downloadText(name, text); setNote({ tone: "ok", text: `Saved ${name} (${(text.length / 1024).toFixed(0)} KB) to your downloads.` }); }
    } catch (e) { setNote({ tone: "error", text: `Could not export: ${e instanceof Error ? e.message : String(e)}` }); }
  };
  const importFile = async (f: File | undefined | null) => {
    if (!f) return;
    if (f.size > MAX_BYTES) { setNote({ tone: "error", text: `${f.name} is larger than ${MAX_BYTES / 1024 / 1024} MB.` }); return; }
    const r = parseUsageFile(await f.text());
    if (!r.ok) { setNote({ tone: "error", text: `Could not import ${f.name}: ${r.error}` }); return; }
    setImported({ name: f.name, file: r.file });
    setSelected(r.file.scope === "session" && r.file.sessions.length === 1 ? r.file.sessions[0].id : "all");
    setNote(null);
  };
  const backToLive = () => { setImported(null); setSelected(undefined); setNote(null); };
  useEffect(() => {                                                                       // the main window asks for another conversation
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel(USAGE_CHANNEL);
    ch.onmessage = (e) => { const id = (e.data as { session?: number | null })?.session; if (id) setSelected(id); window.focus(); };
    return () => ch.close();
  }, []);
  useEffect(() => { if (selected === undefined && list) setSelected(list.sessions[0]?.id ?? "all"); }, [selected, list]);       // nothing asked for: the most recent conversation
  const options = list?.sessions ?? [];
  const known = selected !== undefined && selected !== "all" && options.some((o: UsageSessionRow) => o.id === selected);
  return (
    <div className="flex h-full flex-col bg-background text-foreground" data-testid="usage-window">
      <header className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2.5">
        <Zap size={18} className="text-accent" fill="currentColor" />
        <h1 className="text-sm font-semibold">Token usage</h1>
        <div className="ml-2 min-w-[16rem] max-w-[34rem] flex-1">
          <Select aria-label="Conversation" value={selected === undefined ? "" : String(selected)} onChange={(e) => setSelected(e.target.value === "all" ? "all" : Number(e.target.value))} disabled={!list}>
            {selected === undefined && <option value="">Loading…</option>}
            <option value="all">All conversations</option>
            {selected !== undefined && selected !== "all" && !known && <option value={String(selected)}>Conversation {selected}</option>}
            {options.map((o) => <option key={o.id} value={String(o.id)}>{sessionLabel(o)}</option>)}
          </Select>
        </div>
        <div className="flex items-center gap-1" data-testid="usage-file-actions">
          <button type="button" onClick={() => void exportData(false)} data-testid="usage-export" title={typeof selected === "number" ? "Save this conversation's usage data as a JSON file" : "Save the usage data of all conversations as a JSON file"}
            className="flex h-7 cursor-pointer items-center gap-1.5 rounded-md border border-border px-2 text-xs hover:bg-surface-2"><Download size={13} />Export</button>
          <button type="button" onClick={() => void exportData(true)} data-testid="usage-copy" aria-label="Copy the usage data as JSON" title="Copy the usage data (JSON) to the clipboard"
            className="grid h-7 w-7 cursor-pointer place-items-center rounded-md border border-border hover:bg-surface-2"><Copy size={13} /></button>
          <button type="button" onClick={() => picker.current?.click()} data-testid="usage-import" title="Open an exported usage file (or drop it on this window)"
            className="flex h-7 cursor-pointer items-center gap-1.5 rounded-md border border-border px-2 text-xs hover:bg-surface-2"><FileUp size={13} />Import</button>
          <input ref={picker} type="file" accept=".json,application/json" className="hidden" data-testid="usage-import-input" onChange={(e) => { void importFile(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
        <div className="ml-auto flex items-center gap-2 text-[11px] text-muted" role="status" data-testid="usage-live" data-live={imported ? "file" : live ? "on" : "off"}>
          <Activity size={12} className={cn(live && !error ? "text-ok" : "text-muted")} />
          {imported ? "Imported file" : error ? "backend not reachable" : live ? "Live" : "Paused"}{updatedAt && !error ? ` · updated ${fmtClock(updatedAt / 1000)}` : ""}
          <button type="button" className="grid h-7 w-7 cursor-pointer place-items-center rounded-md hover:bg-surface-2 hover:text-foreground" aria-label={live ? "Pause live updates" : "Resume live updates"} title={live ? "Pause live updates" : "Resume live updates"} onClick={() => setLive(!live)}>{live ? <Pause size={13} /> : <Play size={13} />}</button>
          <button type="button" className="grid h-7 w-7 cursor-pointer place-items-center rounded-md hover:bg-surface-2 hover:text-foreground" aria-label="Refresh now" title="Refresh now" onClick={refresh}><RefreshCw size={13} /></button>
        </div>
      </header>
      {imported && (
        <div className="flex flex-wrap items-center gap-2 border-b border-accent/40 bg-accent/10 px-4 py-1.5 text-xs" role="status" data-testid="usage-imported-banner">
          <FileUp size={13} className="text-accent" /><span>Showing <b className="font-medium">{imported.name}</b> · {imported.file.sessions.length} conversation{imported.file.sessions.length === 1 ? "" : "s"}
            {imported.file.exported ? ` · exported ${new Date(imported.file.exported * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}` : ""}{imported.file.app_version ? ` · Zeus-Agent ${imported.file.app_version}` : ""}. Not live.</span>
          <button type="button" onClick={backToLive} data-testid="usage-back-live" className="ml-auto flex cursor-pointer items-center gap-1 rounded-md px-2 py-0.5 hover:bg-surface-2"><X size={12} />Back to live data</button>
        </div>)}
      {note && <div className={cn("flex items-center gap-2 px-4 py-1.5 text-xs", note.tone === "error" ? "bg-danger/15 text-danger" : "bg-ok/10 text-ok")} role={note.tone === "error" ? "alert" : "status"} data-testid="usage-note">{note.text}
        <button type="button" aria-label="Dismiss" className="ml-auto cursor-pointer" onClick={() => setNote(null)}><X size={12} /></button></div>}
      {error && <div className="flex items-center gap-2 bg-danger/15 px-4 py-1.5 text-xs text-danger" role="alert"><TriangleAlert size={13} />Cannot reach the Zeus-Agent backend ({error}). Retrying…</div>}
      <main className={cn("min-h-0 flex-1 overflow-auto p-4", dragging && "ring-2 ring-inset ring-accent")} data-testid="usage-main"
        onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragging(true); } }} onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); void importFile(e.dataTransfer.files[0]); }}>
        {loading && !list && <div className="p-8 text-center text-xs text-muted">Loading…</div>}
        {list && selected === "all" && <AllConversations list={list} onPick={setSelected} />}
        {selected !== undefined && selected !== "all" && (detail ? <SessionView d={detail} /> : !loading && !error && <div className="p-8 text-center text-xs text-muted">Loading the conversation…</div>)}
        {list && !list.sessions.length && selected !== "all" && <div className="p-8 text-center text-xs text-muted" data-testid="usage-no-sessions">No conversations yet. Start one in the main window and its tokens appear here.</div>}
      </main>
    </div>
  );
}
