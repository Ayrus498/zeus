import { useCallback, useEffect, useState } from "react";
import { Globe, Loader2, Play, Rocket, Settings2, Square, Terminal } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/dialog";
import { Select } from "../../components/ui/select";
import { orchApi } from "../../services/api";
import type { LaunchKind, LaunchView } from "../../services/types";
import { canLaunch, KIND_LABEL, launched, LAUNCH_VERB, toPort } from "./launchUi";

const ICON: Record<LaunchKind, typeof Rocket> = { web: Globe, static: Globe, terminal: Terminal, desktop: Play, unknown: Rocket };

/** Launch: once every stage is approved, run the finished project by what it is: a web server is started and opened in your browser, a page is opened, a terminal program runs in a terminal
 *  window, a window program is started. The gear changes the kind, the command or the port; a running server can be stopped here. */
export function LaunchButton({ pid, pipeline, toast, big = false, onError }: { onError?(message: string): void; pid: number; pipeline: string; toast(text: string, level?: "info" | "error" | "success"): void; big?: boolean }) {
  const oa = orchApi(pipeline);
  const [v, setV] = useState<LaunchView | null>(null);
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ kind: "web" as LaunchKind, command: "", port: "" });
  const load = useCallback(() => orchApi(pipeline).launchView(pid).then(setV).catch(() => setV(null)), [pid, pipeline]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!v?.running) return; const t = setInterval(() => void load(), 4000); return () => clearInterval(t); }, [v?.running, load]);           // a server that stops by itself shows as stopped
  if (!v) return null;
  const Icon = ICON[v.plan.kind];
  const ok = canLaunch(v.plan, v.ready);
  const run = async () => {
    setBusy(true);
    try { toast(launched(await oa.launch(pid)), "success"); } catch (e) { const m = String(e instanceof Error ? e.message : e); if (onError) onError(m); else toast(m, "error"); } finally { setBusy(false); void load(); }
  };
  const stop = async () => { try { await oa.launchStop(pid); toast("Stopped.", "info"); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } void load(); };
  const openEdit = () => { setF({ kind: v.plan.kind === "unknown" ? "terminal" : v.plan.kind, command: v.plan.command, port: v.plan.port ? String(v.plan.port) : "" }); setEdit(true); };
  const save = async (reset = false) => {
    try { setV(await oa.launchSet(pid, reset ? { reset: true } : { kind: f.kind, command: f.command.trim() || null, port: f.kind === "web" ? toPort(f.port) : null })); setEdit(false); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  };
  return (
    <>
      <div className={big ? "flex flex-wrap items-center gap-2" : "flex items-center gap-1"} data-testid={big ? "orch-launch-card" : "orch-launch-bar"}>
        <Button size={big ? "default" : "sm"} onClick={() => void run()} disabled={!ok || busy} title={v.blocked ?? v.describe} data-testid={big ? "orch-launch-big" : "orch-launch"}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Rocket size={14} />}Launch</Button>
        <span className="flex items-center gap-1 text-xs text-muted" data-testid="orch-launch-kind"><Icon size={13} />{KIND_LABEL[v.plan.kind]}{v.plan.port ? ` · port ${v.plan.port}` : ""}{big ? ` · ${LAUNCH_VERB[v.plan.kind].toLowerCase()}` : ""}</span>
        {v.running && <><span className="rounded bg-ok/15 px-1.5 text-xs text-ok" data-testid="orch-launch-running">Running{v.running.url ? ` at ${v.running.url}` : ""}</span>
          <Button size="sm" variant="outline" onClick={() => void stop()} data-testid="orch-launch-stop"><Square size={12} />Stop</Button></>}
        <button className="cursor-pointer rounded p-1 text-muted hover:text-accent" aria-label="Change how it is launched" title="Change the launch kind, command or port" data-testid="orch-launch-edit" onClick={openEdit}><Settings2 size={14} /></button>
      </div>
      <Dialog open={edit} onOpenChange={setEdit} title="How to launch this project" description={`Zeus-Agent found: ${v.describe}`}>
        <div className="space-y-3 text-sm" data-testid="orch-launch-dialog">
          <label className="block text-xs text-muted">Kind
            <Select aria-label="Launch kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as LaunchKind })} data-testid="orch-launch-kind-select">
              {(["web", "static", "terminal", "desktop"] as LaunchKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}: {LAUNCH_VERB[k].toLowerCase()}</option>)}</Select></label>
          {f.kind !== "static" && <label className="block text-xs text-muted">Command (run in the project folder)
            <input value={f.command} onChange={(e) => setF({ ...f, command: e.target.value })} data-testid="orch-launch-command" placeholder="npm start" className="mt-0.5 h-9 w-full rounded-md border border-border bg-surface-2 px-2 font-mono text-xs text-foreground outline-none focus:border-accent" /></label>}
          {f.kind === "web" && <label className="block text-xs text-muted">Port the server listens on
            <input value={f.port} onChange={(e) => setF({ ...f, port: e.target.value })} data-testid="orch-launch-port" placeholder="3000" className="mt-0.5 h-9 w-32 rounded-md border border-border bg-surface-2 px-2 font-mono text-xs text-foreground outline-none focus:border-accent" /></label>}
          {(v.plan.alternatives?.length ?? 0) > 0 && <div className="space-y-1 rounded-md border border-border p-2 text-xs" data-testid="orch-launch-alts"><div className="text-muted">Other ways to launch it</div>
            {v.plan.alternatives!.map((a, i) => <button key={i} type="button" className="block w-full cursor-pointer rounded px-2 py-1 text-left hover:bg-surface-2" data-testid="orch-launch-alt"
              onClick={() => setF({ kind: a.kind, command: a.command, port: a.port ? String(a.port) : "" })}><span className="font-medium">{KIND_LABEL[a.kind]}</span> <span className="text-muted">{a.why}</span></button>)}</div>}
          <div className="flex justify-between gap-2"><Button variant="ghost" onClick={() => void save(true)} data-testid="orch-launch-reset">Use what Zeus-Agent finds</Button>
            <Button onClick={() => void save()} data-testid="orch-launch-save">Save</Button></div>
        </div>
      </Dialog>
    </>
  );
}
