import { Download, FileText, Gauge, ListTree, Settings2, Table2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { UsagePanel } from "../models/UsagePanel";
import { cn } from "../../lib/utils";
import type { ModelInfo, OrchDocFile, OrchEvent, OrchReport, OrchRunDetail, OrchStage, OrchView } from "../../services/types";
import { fmtDuration, STATUS_LABEL } from "./feed";
import { ICON, TONE } from "./StageCard";

export type PaneTab = "document" | "timeline" | "report" | "usage" | "settings";
const TABS: [PaneTab, string, typeof FileText][] = [["document", "Document", FileText], ["timeline", "Timeline", ListTree], ["report", "Report", Table2], ["usage", "Usage", Gauge], ["settings", "Settings", Settings2]];

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

const fmtSize = (n: number) => (n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`);
const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const KIND_LABEL = (f: OrchDocFile) => (f.kind === "stage" ? `Stage ${f.stage} · ${f.stage_name}` : f.kind === "changelog" ? "Changelog" : f.kind === "report" ? "Run report" : "Document");

/** The Document tab, in two sections: the documents created so far (top), and the one you picked (below). A stage's document can be edited; the others are shown as they are. */
function DocumentTab({ files, selected, onPick, stageStatus, view, draft, setDraft, running, dirty, onSave, text, loading }: {
  files: OrchDocFile[]; selected: string | null; onPick(name: string): void; stageStatus: Record<number, OrchStage["status"]>; view: OrchDocFile | null;
  draft: string; setDraft(v: string): void; running: boolean; dirty: boolean; onSave(): void; text: string; loading: boolean;
}) {
  const editable = view?.kind === "stage";
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="orch-document-tab">
      <section className="flex max-h-[40%] min-h-24 shrink-0 flex-col border-b border-border" aria-label="Documents created">
        <h4 className="px-3 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Documents created <span data-testid="orch-doc-count" className="font-normal normal-case">({files.length})</span></h4>
        <ul className="min-h-0 flex-1 overflow-auto px-2 pb-2" data-testid="orch-doc-list">
          {!files.length && <li className="px-2 py-3 text-xs text-muted" data-testid="orch-doc-none">No documents yet. Each stage writes its document in <span className="font-mono">docs/</span>.</li>}
          {files.map((f) => {
            const st = f.stage ? stageStatus[f.stage] : undefined;
            return (
              <li key={f.name}>
                <button type="button" onClick={() => onPick(f.name)} aria-current={selected === f.name} data-testid="orch-doc-item" data-name={f.name}
                  className={cn("flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs", selected === f.name ? "bg-accent/15" : "hover:bg-surface-2")}>
                  <FileText size={13} className={cn("shrink-0", st ? TONE[st] : "text-muted")} />
                  <span className="min-w-0 flex-1"><span className="block truncate font-medium">{f.name}</span><span className="block truncate text-[10px] text-muted">{KIND_LABEL(f)}{st ? ` · ${STATUS_LABEL[st]}` : ""}</span></span>
                  <span className="shrink-0 text-right text-[10px] text-muted">{fmtSize(f.size)}<br />{when(f.modified)}</span>
                </button>
              </li>);
          })}
        </ul>
      </section>
      <section className="flex min-h-0 flex-1 flex-col gap-1 p-3" aria-label="Selected document">
        {!selected ? <p className="m-auto text-center text-xs text-muted" data-testid="orch-doc-pick">Choose a document above to read it here.</p> : <>
          <div className="flex items-center gap-2 text-xs text-muted"><FileText size={13} />docs/{selected}{!view && " (not written yet)"}{view && !editable && " · read only"}
            {dirty && <Button size="sm" className="ml-auto" onClick={onSave} data-testid="orch-save">Save your edit</Button>}</div>
          <textarea value={editable ? draft : text} onChange={(e) => editable && setDraft(e.target.value)} readOnly={!editable || running} spellCheck={false} data-testid="orch-doc" aria-label={`Document ${selected}`}
            placeholder={loading ? "Loading…" : !view ? "The document appears here when the stage has run. You can also write it yourself and save." : ""}
            className="min-h-0 flex-1 resize-none rounded-md border border-border bg-surface p-3 font-mono text-xs" />
        </>}
      </section>
    </div>
  );
}

function Step({ e }: { e: OrchEvent }) {
  return (
    <li className={cn("flex gap-2 font-mono text-[11px]", e.ok === false ? "text-danger" : "text-muted")} data-testid="orch-step">
      <span className="shrink-0">{clock(e.t)}</span><span className="shrink-0 text-accent">{e.tool}</span><span className="min-w-0 flex-1 truncate" title={e.result}>{e.args}</span><span className="shrink-0">{e.ms} ms</span>
    </li>
  );
}

/** The stage timeline of a run, read from its log: when each stage started and ended, and every step in between, with repair rounds called out. */
function TimelineTab({ detail }: { detail: OrchRunDetail | null }) {
  if (!detail) return <p className="p-4 text-xs text-muted" data-testid="orch-timeline-empty">No run yet. Run a stage and its steps appear here.</p>;
  const stages = [...new Set(detail.events.filter((e) => e.stage).map((e) => e.stage as number))].sort((a, b) => a - b);
  return (
    <div className="space-y-3 p-3 text-xs" data-testid="orch-timeline">
      <div className="text-muted">{detail.label || "Run"} · {detail.run}</div>
      {stages.map((n) => {
        const evs = detail.events.filter((e) => e.stage === n);
        const status = (detail.timeline.filter((x) => x.stage === n).at(-1)?.status ?? "pending") as keyof typeof TONE;
        const Icon = ICON[status] ?? ICON.pending;
        return (
          <section key={n} className="rounded-lg border border-border p-2" data-testid={`orch-tl-stage-${n}`} data-status={status}>
            <h4 className="mb-1 flex items-center gap-1.5 text-[13px] font-medium"><Icon size={13} className={TONE[status]} />Stage {n} <span className={cn("text-[11px] font-normal", TONE[status])}>{STATUS_LABEL[status]}</span></h4>
            <ol className="space-y-0.5">
              {evs.map((e, i) => e.kind === "step" ? <Step key={i} e={e} />
                : e.kind === "repair" ? <li key={i} className="rounded bg-warn/10 px-1.5 py-0.5 text-warn" data-testid="orch-repair">Repair round {e.round}: {e.tests?.length ? e.tests.join(", ") : "tests failed"}</li>
                : e.kind === "tests" ? <li key={i} className={cn("px-1.5", e.ok ? "text-ok" : "text-danger")} data-testid="orch-tests">{clock(e.t)} tests {e.ok ? "passed" : `failed (${e.failing?.length ?? 0} failing)`}{e.round ? ` after repair ${e.round}` : ""}</li>
                : e.kind === "stage_end" && e.reason ? <li key={i} className="px-1.5 text-danger">{e.reason}</li> : null)}
            </ol>
          </section>);
      })}
    </div>
  );
}

/** The analyzer (read-only): outcomes, time, tool calls, repair rounds and failing tests for one run, with the export to docs/08-run-report.md. */
function ReportTab({ report, onExport, exported }: { report: OrchReport | null; onExport(): void; exported: boolean }) {
  if (!report) return <p className="p-4 text-xs text-muted">No run yet.</p>;
  const th = "px-2 py-1 text-left font-medium text-muted";
  return (
    <div className="space-y-3 p-3 text-xs" data-testid="orch-report">
      <div className="flex items-center gap-2"><span className="text-muted">{report.label || "Run"} · {fmtDuration(report.seconds)}</span>
        <Button size="sm" variant="secondary" className="ml-auto" onClick={onExport} data-testid="orch-export"><Download size={13} />{exported ? "Written: docs/08-run-report.md" : "Export docs/08-run-report.md"}</Button></div>
      <table className="w-full border-collapse"><thead><tr className="border-b border-border"><th className={th}>Stage</th><th className={th}>Outcome</th><th className={th}>Time</th><th className={th}>Tools</th><th className={th}>Repairs</th><th className={th}>Failing</th></tr></thead>
        <tbody>{report.stages.map((s) => (
          <tr key={s.n} className="border-b border-border/60" data-testid={`orch-report-row-${s.n}`}>
            <td className="px-2 py-1">{s.n}. {s.name}</td><td className={cn("px-2 py-1", TONE[s.outcome as keyof typeof TONE])}>{s.outcome}</td><td className="px-2 py-1">{fmtDuration(s.seconds)}</td>
            <td className="px-2 py-1">{s.tool_calls}{s.tool_failures ? ` (${s.tool_failures} failed)` : ""}</td><td className="px-2 py-1">{s.repair_rounds}</td><td className="px-2 py-1">{s.failing_tests.length}</td></tr>))}</tbody></table>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted" data-testid="orch-report-totals">
        <span>Tool calls: {report.totals.tool_calls}</span><span>Repair rounds: {report.totals.repair_rounds}</span><span>Failing tests: {report.totals.failing_tests}</span><span>In stages: {fmtDuration(report.totals.stage_seconds)}</span></div>
      {report.stages.some((s) => s.failing_tests.length > 0) && (
        <div><div className="mb-1 font-medium">Failing tests</div>
          <ul className="space-y-0.5 font-mono text-[11px] text-danger">{report.stages.flatMap((s) => s.failing_tests.map((t) => <li key={`${s.n}${t}`}>{t}</li>))}</ul></div>)}
    </div>
  );
}

function SettingsTab({ view, models, onSetup }: { view: OrchView; models: ModelInfo[]; onSetup(b: { models?: Record<string, string>; test_command?: string }): void }) {
  const names = models.filter((m) => !m.embedding).map((m) => m.name);
  const ROLE: Record<string, string> = { planning: "Planning (requirements, design)", coding: "Coding (implementation, tests, repairs)", review: "Review (verification)" };
  return (
    <div className="space-y-3 p-3 text-xs" data-testid="orch-settings">
      {view.roles.map((r) => (
        <label key={r} className="flex flex-col gap-0.5"><span className="text-muted">{ROLE[r] ?? r}</span>
          <select value={view.models[r] ?? ""} onChange={(e) => onSetup({ models: { ...view.models, [r]: e.target.value } })} data-testid={`orch-model-${r}`} className="h-8 cursor-pointer rounded-md border border-border bg-surface px-1.5">
            <option value="">{r === "planning" ? "default model" : `${view.default_coder_installed ? view.default_coder : "default model"} (default)`}</option>
            {names.map((m) => <option key={m} value={m}>{m}</option>)}</select></label>))}
      <p className="text-[11px] text-muted">Coding and review use {view.default_coder} when it is installed{view.default_coder_installed ? "" : " (it is not installed here, so the default model of Settings is used)"}.</p>
      <label className="flex flex-col gap-0.5"><span className="text-muted">Test command (blank: {view.detected_test_command ?? "none found yet"})</span>
        <input defaultValue={view.test_command} onBlur={(e) => e.target.value !== view.test_command && onSetup({ test_command: e.target.value })} data-testid="orch-test-command" className="h-8 rounded-md border border-border bg-surface px-2 font-mono" /></label>
    </div>
  );
}

export function RightPane({ tab, setTab, width, ...p }: { tab: PaneTab; setTab(t: PaneTab): void; width: number; files: OrchDocFile[]; selectedDoc: string | null; onPickDoc(name: string): void; docView: OrchDocFile | null; docText: string; docLoading: boolean;
  stageStatus: Record<number, OrchStage["status"]>; draft: string; setDraft(v: string): void; running: boolean; dirty: boolean;
  onSave(): void; detail: OrchRunDetail | null; report: OrchReport | null; onExport(): void; exported: boolean; view: OrchView; models: ModelInfo[]; onSetup(b: { models?: Record<string, string>; test_command?: string }): void }) {
  return (
    <section className="flex shrink-0 flex-col border-l border-border bg-background" style={{ width }} data-testid="orch-right">
      <nav className="flex border-b border-border" role="tablist">
        {TABS.map(([id, label, Icon]) => (
          <button key={id} role="tab" aria-selected={tab === id} data-testid={`orch-tab-${id}`} onClick={() => setTab(id)}
            className={cn("flex flex-1 cursor-pointer items-center justify-center gap-1.5 py-2 text-xs", tab === id ? "border-b-2 border-accent text-foreground" : "text-muted hover:text-foreground")}><Icon size={13} />{label}</button>))}
      </nav>
      <div className="min-h-0 flex-1 overflow-auto">
        {tab === "document" && <DocumentTab files={p.files} selected={p.selectedDoc} onPick={p.onPickDoc} stageStatus={p.stageStatus} view={p.docView} draft={p.draft} setDraft={p.setDraft} running={p.running} dirty={p.dirty} onSave={p.onSave} text={p.docText} loading={p.docLoading} />}
        {tab === "timeline" && <TimelineTab detail={p.detail} />}
        {tab === "report" && <ReportTab report={p.report} onExport={p.onExport} exported={p.exported} />}
        {tab === "usage" && <UsagePanel />}
        {tab === "settings" && <SettingsTab view={p.view} models={p.models} onSetup={p.onSetup} />}
      </div>
    </section>
  );
}
