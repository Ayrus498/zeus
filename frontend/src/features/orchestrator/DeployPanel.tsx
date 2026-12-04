import { useCallback, useEffect, useState } from "react";
import { Container, Loader2, PackageCheck, Rocket, Sparkles } from "lucide-react";
import { Button } from "../../components/ui/button";
import { orchApi } from "../../services/api";
import type { DeployView } from "../../services/types";

/** Deployment, after the last stage: an agent with the deployment skill prepares it (Dockerfile, compose file, environment example, docs/deployment.md, and the command that deploys), you look at what it
 *  made, and Deploy runs that command in a terminal window. The command can be changed before. */
export function DeployPanel({ pid, pipeline, toast }: { pid: number; pipeline: string; toast(text: string, level?: "info" | "error" | "success"): void }) {
  const oa = orchApi(pipeline);
  const [v, setV] = useState<DeployView | null>(null);
  const [cmd, setCmd] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => orchApi(pipeline).deployView(pid).then((d) => { setV(d); setCmd((c) => (c && d.status === "review" && c !== d.command && document.activeElement?.getAttribute("data-testid") === "orch-deploy-command" ? c : d.command)); }).catch(() => setV(null)), [pid, pipeline]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!v || (v.status !== "running" && !v.running)) return; const t = setInterval(() => void load(), 2000); return () => clearInterval(t); }, [v?.status, v?.running, load]);        // eslint-disable-line react-hooks/exhaustive-deps
  if (!v) return null;
  const working = v.status === "running" || v.running;
  const err = (e: unknown) => toast(String(e instanceof Error ? e.message : e), "error");
  const prepare = async () => { setBusy(true); try { await oa.deployPrepare(pid); } catch (e) { err(e); } finally { setBusy(false); void load(); } };
  const deploy = async () => { setBusy(true); try { const r = await oa.deployRun(pid); toast(`Deploying in ${r.terminal}: ${r.command}`, "success"); } catch (e) { err(e); } finally { setBusy(false); } };
  const saveCmd = async () => { if (cmd.trim() && cmd.trim() !== v.command) { try { setV(await oa.deploySet(pid, cmd.trim())); } catch (e) { err(e); setCmd(v.command); } } };
  return (
    <div className="mt-3 space-y-2 border-t border-ok/30 pt-3" data-testid="orch-deploy">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-sm font-medium"><Container size={15} className="text-accent" />Deployment</span>
        {working && <span className="flex items-center gap-1 text-xs text-accent" data-testid="orch-deploy-status"><Loader2 size={12} className="animate-spin" />An agent is preparing it…</span>}
        {v.status === "review" && !working && <span className="flex items-center gap-1 text-xs text-ok" data-testid="orch-deploy-status"><PackageCheck size={13} />Ready to deploy</span>}
        {v.status === "pending" && !working && <span className="text-xs text-muted" data-testid="orch-deploy-status">Not prepared yet</span>}
        {v.status === "failed" && !working && <span className="text-xs text-danger" data-testid="orch-deploy-status">Could not be prepared</span>}
        {(v.skills?.length ?? 0) > 0 && <span className="flex items-center gap-1 rounded bg-accent/10 px-1.5 text-[11px] text-accent" title="The skills used to prepare it"><Sparkles size={11} />{v.skills.join(", ")}</span>}
        <Button size="sm" variant={v.status === "review" ? "outline" : "default"} className="ml-auto" onClick={() => void prepare()} disabled={busy || working || !v.ready} title={v.blocked ?? "An agent writes a Dockerfile, a compose file, an environment example and docs/deployment.md"} data-testid="orch-deploy-prepare">
          <Sparkles size={13} />{v.status === "pending" ? "Prepare deployment" : "Prepare again"}</Button>
      </div>
      {v.status === "failed" && v.reason && <p className="rounded-md bg-danger/15 px-3 py-2 text-xs text-danger" role="alert" data-testid="orch-deploy-reason">{v.reason}</p>}
      {v.status === "pending" && !working && <p className="text-xs text-muted">An agent with the deployment skill writes the Dockerfile, a compose file, an environment example and <span className="font-mono">docs/deployment.md</span>, and says which command deploys it. You look at them, then deploy.</p>}
      {v.status === "review" && !working && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1.5 text-[11px]" data-testid="orch-deploy-files">{v.files.map((f) => <span key={f} className="rounded bg-surface-2 px-1.5 py-0.5 font-mono">{f}</span>)}{v.doc && <span className="rounded bg-surface-2 px-1.5 py-0.5 font-mono">{v.doc}</span>}</div>
          <div className="flex flex-wrap items-center gap-2">
            <input value={cmd} onChange={(e) => setCmd(e.target.value)} onBlur={() => void saveCmd()} aria-label="Deploy command" data-testid="orch-deploy-command" spellCheck={false}
              className="h-8 min-w-48 flex-1 rounded-md border border-border bg-surface-2 px-2 font-mono text-xs outline-none focus:border-accent" />
            <Button size="sm" onClick={() => void deploy()} disabled={busy || !cmd.trim()} title="Runs the command in a terminal window, from the project folder" data-testid="orch-deploy-run"><Rocket size={13} />Deploy</Button>
          </div>
        </div>)}
    </div>
  );
}
