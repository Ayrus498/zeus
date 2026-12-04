import { useEffect, useState } from "react";
import { ChevronDown, ChevronLeft, ClipboardList, Download, ScrollText, FileText, Gem, Maximize2, Minimize2, FolderTree, Gauge, ShieldCheck, ListTree, Settings2, Table2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { UsagePanel } from "../models/UsagePanel";
import { cn } from "../../lib/utils";
import type { ModelInfo, OrchDocFile, OrchEvent, OrchReport, OrchRunDetail, OrchStage, OrchView } from "../../services/types";
import { fmtDuration, STATUS_LABEL } from "./feed";
import { OrchFiles } from "./OrchFiles";
import { EventsTab } from "./EventsTab";
import { PlanTab } from "./PlanTab";
import { ProcessSection } from "./ProcessSection";
import { ICON, TONE } from "./StageCard";
import { stageTitle } from "./phaseUi";
import { api, orchApi } from "../../services/api";

export type PaneTab = "files" | "document" | "plan" | "run" | "usage" | "settings";
const TABS: [PaneTab, string, typeof FileText][] = [["files", "Files", FolderTree], ["document", "Document", FileText], ["plan", "Plan", ClipboardList], ["run", "Run", ListTree], ["usage", "Usage", Gauge], ["settings", "Settings", Settings2]];

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

const fmtSize = (n: number) => (n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`);
const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const KIND_LABEL = (f: OrchDocFile) => (f.kind === "stage" ? f.stage_name : f.kind === "changelog" ? "Changelog" : f.kind === "report" ? "Run report" : "Document");

/** The Document tab, in two sections: the documents created so far (top), and the one you picked (below). A stage's document can be edited; the others are shown as they are. */
function DocumentTab({ files, selected, onPick, stageStatus, view, draft, setDraft, running, dirty, onSave, text, loading, onObsidian }: {
  onObsidian(file: string | null): void;
  files: OrchDocFile[]; selected: string | null; onPick(name: string): void; stageStatus: Record<number, OrchStage["status"]>; view: OrchDocFile | null;
  draft: string; setDraft(v: string): void; running: boolean; dirty: boolean; onSave(): void; text: string; loading: boolean;
}) {
  const editable = view?.kind === "stage";
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="orch-document-tab">
      <section className="flex max-h-[40%] min-h-24 shrink-0 flex-col border-b border-border" aria-label="Documents created">
        <h4 className="flex items-center px-3 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted">Documents created <span data-testid="orch-doc-count" className="ml-1 font-normal normal-case">({files.length})</span>
          <button type="button" onClick={() => onObsidian(view ? (selected ?? null) : null)} data-testid="orch-obsidian" title="Open the documents in Obsidian: the docs folder as a vault, or the document you picked. Links, the graph view and the diagrams work there."
            className="ml-auto cursor-pointer rounded-md border border-border px-2 py-0.5 text-[11px] font-normal normal-case text-foreground hover:bg-surface-2"><Gem size={11} className="mr-1 inline text-accent" />Open in Obsidian</button></h4>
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

/** One stage of the timeline: a box whose header has an arrow. The left arrow means it is minimized; click it and the arrow turns down and the stage's steps drop open below. */
function TlStage({ n, status, Icon, evs }: { n: number; status: keyof typeof TONE; Icon: typeof ICON[keyof typeof ICON]; evs: OrchEvent[] }) {
  const [open, setOpen] = useState(true);
  const Arrow = open ? ChevronDown : ChevronLeft;
  return (
    <section className="rounded-lg border border-border" data-testid={`orch-tl-stage-${n}`} data-status={status} data-open={open}>
      <h4 className="text-[13px] font-medium"><button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} data-testid={`orch-tl-toggle-${n}`} title={open ? "Minimize this stage" : "Show this stage's steps"}
        className="flex w-full cursor-pointer items-center gap-1.5 rounded-lg p-2 text-left hover:bg-surface-2/60"><Icon size={13} className={TONE[status]} />{stageTitle(n)} <span className={cn("text-[11px] font-normal", TONE[status])}>{STATUS_LABEL[status]}</span>
        <span className="ml-auto text-[10px] font-normal text-muted">{evs.filter((e) => e.kind === "step").length} steps</span><Arrow size={14} className="shrink-0 text-muted" /></button></h4>
      {open && <ol className="space-y-0.5 px-2 pb-2" data-testid={`orch-tl-body-${n}`}>
        {evs.map((e, i) => e.kind === "step" ? <Step key={i} e={e} />
          : e.kind === "repair" ? <li key={i} className="rounded bg-warn/10 px-1.5 py-0.5 text-warn" data-testid="orch-repair">Repair round {e.round}: {e.tests?.length ? e.tests.join(", ") : "tests failed"}</li>
          : e.kind === "tests" ? <li key={i} className={cn("px-1.5", e.ok ? "text-ok" : "text-danger")} data-testid="orch-tests">{clock(e.t)} tests {e.ok ? "passed" : `failed (${e.failing?.length ?? 0} failing)`}{e.round ? ` after repair ${e.round}` : ""}</li>
          : e.kind === "stage_end" && e.reason ? <li key={i} className="px-1.5 text-danger">{e.reason}</li> : null)}
      </ol>}
    </section>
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
          <TlStage key={n} n={n} status={status} Icon={Icon} evs={evs} />);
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
            <td className="px-2 py-1">{s.name}</td><td className={cn("px-2 py-1", TONE[s.outcome as keyof typeof TONE])}>{s.outcome}</td><td className="px-2 py-1">{fmtDuration(s.seconds)}</td>
            <td className="px-2 py-1">{s.tool_calls}{s.tool_failures ? ` (${s.tool_failures} failed)` : ""}</td><td className="px-2 py-1">{s.repair_rounds}</td><td className="px-2 py-1">{s.failing_tests.length}</td></tr>))}</tbody></table>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted" data-testid="orch-report-totals">
        <span>Tool calls: {report.totals.tool_calls}</span><span>Repair rounds: {report.totals.repair_rounds}</span><span>Failing tests: {report.totals.failing_tests}</span><span>In stages: {fmtDuration(report.totals.stage_seconds)}</span></div>
      {report.stages.some((s) => s.failing_tests.length > 0) && (
        <div><div className="mb-1 font-medium">Failing tests</div>
          <ul className="space-y-0.5 font-mono text-[11px] text-danger">{report.stages.flatMap((s) => s.failing_tests.map((t) => <li key={`${s.n}${t}`}>{t}</li>))}</ul></div>)}
    </div>
  );
}

/** The Run tab: the report of the run on top (outcomes, time, tool calls, repairs, failing tests, the export) and its timeline below. The timeline can be maximized to read every step in a big view. */
function RunTab({ detail, report, onExport, exported, process }: { detail: OrchRunDetail | null; report: OrchReport | null; onExport(): void; exported: boolean; process: React.ReactNode }) {
  const [big, setBig] = useState(false);
  useEffect(() => {
    if (!big) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") setBig(false); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [big]);
  const maximize = (
    <button type="button" onClick={() => setBig((b) => !b)} data-testid="orch-timeline-maximize" aria-pressed={big} title={big ? "Back to the panel (Esc)" : "Show the timeline in a big window"}
      className="ml-auto flex cursor-pointer items-center gap-1 rounded-md border border-border px-2 py-0.5 text-[11px] hover:bg-surface-2">{big ? <><Minimize2 size={11} />Close</> : <><Maximize2 size={11} />Maximize</>}</button>);
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="orch-run-tab">
      <section className="max-h-[48%] shrink-0 overflow-auto border-b border-border" aria-label="Report" data-testid="orch-report-section">
        <h4 className="flex items-center gap-1.5 px-3 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted"><Table2 size={12} />Report</h4>
        <ReportTab report={report} onExport={onExport} exported={exported} />
      </section>
      <section className="max-h-[30%] shrink-0 overflow-auto border-b border-border" aria-label="Models and context" data-testid="orch-process-section">
        <h4 className="flex items-center gap-1.5 px-3 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted"><Gauge size={12} />Models and context</h4>
        {process}
      </section>
      <section className={big ? "fixed inset-4 z-50 flex flex-col overflow-hidden rounded-xl border border-border bg-background shadow-2xl" : "flex min-h-0 flex-1 flex-col"} aria-label="Timeline" data-testid="orch-timeline-section" data-maximized={big}>
        <h4 className="flex items-center gap-1.5 border-b border-border px-3 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted"><ListTree size={12} />Timeline{maximize}</h4>
        <div className="min-h-0 flex-1 overflow-auto"><TimelineTab detail={detail} /></div>
      </section>
      {big && <div className="fixed inset-0 z-40 bg-black/50" onClick={() => setBig(false)} data-testid="orch-timeline-backdrop" aria-hidden />}
    </div>
  );
}

/** The sandbox, explained, with the owner's switch. */
function SandboxSection({ sandbox, onChanged }: { sandbox: OrchView["sandbox"]; onChanged(): void }) {
  const [busy, setBusy] = useState(false);
  const flip = async () => { setBusy(true); try { await api.saveSettings({ sandbox: sandbox.mode === "off" ? "bwrap" : "off" }); onChanged(); } finally { setBusy(false); } };
  return (
    <div className="space-y-1.5 rounded-md border border-border p-2" data-testid="orch-sandbox">
      <div className="flex items-center gap-1.5 font-medium"><ShieldCheck size={13} className={sandbox.mode === "off" || !sandbox.ready ? "text-warn" : "text-ok"} />Sandbox
        <span className={cn("ml-auto font-normal", sandbox.mode === "off" || !sandbox.ready ? "text-warn" : "text-ok")} data-testid="orch-sandbox-state">{sandbox.mode === "off" ? "off" : sandbox.ready ? "on" : "cannot start"}</span></div>
      <p className="text-[11px] text-muted">The tests, builds, Launch and scripts of the phases run in an isolated sandbox for your safety: they see only the project folder and the system, not your home folder, SSH keys, other projects or secrets; they cannot write outside the project; and they have no network (a package install may reach the package registries only).</p>
      {sandbox.mode === "bwrap" && !sandbox.ready && <p className="text-[11px] text-warn" data-testid="orch-sandbox-why">{sandbox.why}</p>}
      {sandbox.mode === "off" && <p className="text-[11px] text-warn">{sandbox.why}</p>}
      <label className="flex cursor-pointer items-center gap-2 text-[11px]"><input type="checkbox" checked={sandbox.mode !== "off"} disabled={busy} onChange={() => void flip()} data-testid="orch-sandbox-switch" />Run commands in the sandbox (recommended)</label>
    </div>
  );
}

function SettingsTab({ view, models, onSetup }: { view: OrchView; models: ModelInfo[]; onSetup(b: { models?: Record<string, string>; test_command?: string }): void }) {
  const names = models.filter((m) => !m.embedding).map((m) => m.name);
  const ROLE: Record<string, string> = { planning: "Planning (requirements, design)", coding: "Coding (implementation, tests, repairs)", review: "Review (verification)" };
  const set = (r: string, model: string) => {                                               // choosing the recommended model hands the phase back to Zeus-Agent: nothing is stored for it
    const next = { ...view.models };
    if (!model || model === view.recommended[r]?.model) delete next[r]; else next[r] = model;
    onSetup({ models: next });
  };
  return (
    <div className="space-y-3 p-3 text-xs" data-testid="orch-settings">
      <p className="text-[11px] text-muted" data-testid="orch-models-note">Zeus-Agent chooses the best installed model for each phase, and keeps choosing as you install or remove models. Switch a phase only if you want a different one.</p>
      {view.roles.map((r) => {
        const rec = view.recommended[r];
        const mine = view.models[r] && names.includes(view.models[r]) ? view.models[r] : null;
        const current = mine ?? rec?.model ?? "";
        return (
          <div key={r} className="flex flex-col gap-0.5" data-testid={`orch-role-${r}`} data-chosen={mine ? "you" : "zeus"}>
            <span className="text-muted">{ROLE[r] ?? r}</span>
            <select value={current} onChange={(e) => set(r, e.target.value)} disabled={!names.length} data-testid={`orch-model-${r}`} aria-label={ROLE[r] ?? r} className="h-8 cursor-pointer rounded-md border border-border bg-surface px-1.5">
              {!names.length && <option value="">No model is installed</option>}
              {names.map((m) => <option key={m} value={m}>{m}{m === rec?.model ? " (recommended)" : ""}</option>)}</select>
            <span className="text-[11px] text-muted" data-testid={`orch-why-${r}`}>{mine && mine !== rec?.model
              ? <>You chose this one. <button type="button" className="cursor-pointer text-accent underline" onClick={() => set(r, "")} data-testid={`orch-recommended-${r}`}>Use the recommended {rec?.model ?? "model"}</button></>
              : rec?.model ? `Recommended: ${rec.why}.` : "Install a model in Settings > Models."}</span>
          </div>);
      })}
      <SandboxSection sandbox={view.sandbox} onChanged={() => onSetup({})} />
      <label className="flex flex-col gap-0.5"><span className="text-muted">Test command (blank: {view.detected_test_command ?? "none found yet"})</span>
        <input defaultValue={view.test_command} onBlur={(e) => e.target.value !== view.test_command && onSetup({ test_command: e.target.value })} data-testid="orch-test-command" className="h-8 rounded-md border border-border bg-surface px-2 font-mono" /></label>
    </div>
  );
}

export function RightPane({ tab, setTab, width, ...p }: { tab: PaneTab; setTab(t: PaneTab): void; width: number; pipeline: string; files: OrchDocFile[]; selectedDoc: string | null; onPickDoc(name: string): void; docView: OrchDocFile | null; docText: string; docLoading: boolean;
  stageStatus: Record<number, OrchStage["status"]>; draft: string; setDraft(v: string): void; running: boolean; dirty: boolean;
  filesVersion: number; filesReadOnly: boolean; onFilesChanged(): void; notify(text: string, level?: "info" | "error"): void;
  onSave(): void; detail: OrchRunDetail | null; report: OrchReport | null; onExport(): void; exported: boolean; view: OrchView; models: ModelInfo[]; onSetup(b: { models?: Record<string, string>; test_command?: string }): void }) {
  return (
    <section className="flex shrink-0 flex-col border-l border-border bg-background" style={{ width }} data-testid="orch-right">
      <nav className="flex overflow-x-auto border-b border-border" role="tablist">
        {TABS.map(([id, label, Icon]) => (
          <button key={id} role="tab" aria-selected={tab === id} data-testid={`orch-tab-${id}`} onClick={() => setTab(id)}
            className={cn("flex min-w-fit flex-1 cursor-pointer items-center justify-center gap-1.5 px-2 py-2 text-xs", tab === id ? "border-b-2 border-accent text-foreground" : "text-muted hover:text-foreground")}><Icon size={13} />{label}</button>))}
      </nav>
      <div className="min-h-0 flex-1 overflow-auto">
        {tab === "files" && <OrchFiles project={p.view.project} pipeline={p.pipeline} running={p.running} version={p.filesVersion} readOnly={p.filesReadOnly} onChanged={p.onFilesChanged} notify={p.notify} />}
        {tab === "document" && <DocumentTab files={p.files} selected={p.selectedDoc} onPick={p.onPickDoc} stageStatus={p.stageStatus} view={p.docView} draft={p.draft} setDraft={p.setDraft} running={p.running} dirty={p.dirty} onSave={p.onSave} text={p.docText} loading={p.docLoading} onObsidian={(f) => void orchApi(p.pipeline).obsidian(p.view.project.id, f ? (p.pipeline === "main" ? f : `${p.pipeline}/${f}`) : null).then(() => p.notify("Opening in Obsidian…")).catch((e) => p.notify(String(e instanceof Error ? e.message : e), "error"))} />}
        {tab === "plan" && p.view.project && (
          <div className="flex h-full min-h-0 flex-col" data-testid="orch-plan-events">
            <section className="max-h-[55%] min-h-24 shrink-0 overflow-auto border-b border-border" aria-label="Plan" data-testid="orch-plan-section">
              <h4 className="flex items-center gap-1.5 px-3 pt-2 text-[11px] font-medium uppercase tracking-wide text-muted"><ClipboardList size={12} />Plan</h4>
              <PlanTab pid={p.view.project.id} pipeline={p.pipeline} refresh={p.files.map((f) => f.name + f.modified).join()} />
            </section>
            <section className="flex min-h-0 flex-1 flex-col" aria-label="Events" data-testid="orch-events-section">
              <h4 className="flex items-center gap-1.5 border-b border-border px-3 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted"><ScrollText size={12} />Events</h4>
              <div className="min-h-0 flex-1"><EventsTab pid={p.view.project.id} pipeline={p.pipeline} refresh={p.filesVersion + ":" + p.files.map((f) => f.modified).join()} running={p.running} /></div>
            </section>
          </div>)}
        {tab === "run" && <RunTab detail={p.detail} report={p.report} onExport={p.onExport} exported={p.exported} process={p.view.project ? <ProcessSection pid={p.view.project.id} pipeline={p.pipeline} refresh={p.detail?.events?.length + ":" + p.files.map((f) => f.modified).join()} running={p.running} /> : null} />}
        {tab === "usage" && <UsagePanel />}
        {tab === "settings" && <SettingsTab view={p.view} models={p.models} onSetup={p.onSetup} />}
      </div>
    </section>
  );
}
