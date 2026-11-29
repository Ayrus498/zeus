import { useEffect, useState } from "react";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/dialog";
import { ExternalLink } from "../../components/ui/external-link";
import { Select } from "../../components/ui/select";
import { useApp } from "../../stores/app";
import { api } from "../../services/api";
import { fmtBytes, fmtCtx } from "../../lib/utils";
import { nounFor } from "../../lib/words";
import type { KitItem, ModelInfo, OllamaStatus } from "../../services/types";

const PRESETS = [8192, 16384, 32768, 65536];
export const SETUP_URL = "https://zeus-agent.web.app/";

/** True once Ollama's status has been read and it is not reachable (nothing is claimed while the status is still loading). */
export const ollamaUnavailable = (ollama: OllamaStatus | null) => !!ollama && !ollama.connected;

/** Asked before a conversation starts (from + New chat, and right after a new project is created): which model and context window it uses.
 *  Both can still be changed later from the dropdowns above the chat. */
export function NewChatDialog() {
  const { chatSetup, setChatSetup, startChat, projects, settings, ollama, refreshOllama } = useApp();
  const [models, setModels] = useState<ModelInfo[] | null>(null);
  const [model, setModel] = useState("");
  const [ctx, setCtx] = useState(16384);
  const [max, setMax] = useState<number | null>(null);
  const [agents, setAgents] = useState<KitItem[]>([]);
  const [agent, setAgent] = useState("");
  const [busy, setBusy] = useState(false);
  const open = !!chatSetup;
  const project = projects.find((p) => p.id === chatSetup?.projectId);
  const noun = nounFor(chatSetup?.projectId == null ? null : project ?? {});           // no folder: a chat; in a folder: a session

  useEffect(() => { if (open) { void refreshOllama(); setCtx(settings?.default_num_ctx ?? 16384); setBusy(false); setAgent(""); setAgents([]);
    api.kit(chatSetup?.projectId ?? null).then((k) => setAgents(k.agents)).catch(() => setAgents([])); } }, [open]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                                              // the installed models
    if (!open) return;
    let live = true; setModels(null);
    api.models().then((m) => {
      if (!live) return;
      const usable = m.filter((x) => !x.embedding); setModels(usable);
      const want = settings?.default_model;
      setModel(usable.some((x) => x.name === want) ? want! : (usable[0]?.name ?? ""));
    }).catch(() => live && setModels([]));
    return () => { live = false; };
  }, [open]);                                                                    // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                                              // what the model supports bounds the context choices
    setMax(null);
    if (!open || !model || model === "auto") return;
    let live = true;
    api.modelInfo(model).then((m) => live && setMax(m.context_length ?? null)).catch(() => undefined);
    return () => { live = false; };
  }, [open, model]);

  const pickAgent = (slug: string) => {
    setAgent(slug);
    const a = agents.find((x) => x.slug === slug);
    if (a?.model && models?.some((m) => m.name === a.model)) setModel(a.model);          // an agent can carry its model
  };
  const chosenAgent = agents.find((x) => x.slug === agent);
  const options = PRESETS.filter((p) => !max || p <= max);
  const ctxValue = max && ctx === max ? "max" : String(ctx);
  const available = ollama ? ollama.connected : undefined;
  const go = async () => {
    if (!chatSetup) return;
    setBusy(true);
    try { await startChat({ projectId: chatSetup.projectId, model: model || null, num_ctx: ctx, agent: agent || null }); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && setChatSetup(null)} title={`New ${noun}`} className="w-[min(440px,94vw)]"
      description={`${project ? `In ${project.name}. ` : chatSetup?.projectId == null ? "No folder needed: files are saved in a folder of the chat's own unless you choose one under the prompt box. " : ""}Choose how this ${noun} runs. You can change any of it later from the dropdowns above the ${noun}.`}>
      <div className="space-y-3 text-sm" data-testid="chat-setup">
        {ollamaUnavailable(ollama) && (
          <div className="rounded-md border border-warn/50 bg-warn/10 px-3 py-2 text-xs" data-testid="no-ollama-notice">
            <div className="font-medium text-warn">Ollama is not available on this computer.</div>
            <p className="mt-1 text-muted">Zeus-Agent runs its models with Ollama. Install it and start it (<span className="font-mono">ollama serve</span>), then come back. Step-by-step setup:</p>
            <div className="mt-1"><ExternalLink href={SETUP_URL}>zeus-agent.web.app</ExternalLink></div>
          </div>)}
        {agents.length > 0 && (
          <div><div className="mb-1 text-xs text-muted">Agent</div>
            <Select aria-label="Chat agent" value={agent} onChange={(e) => pickAgent(e.target.value)}>
              <option value="">Default Zeus-Agent</option>
              {agents.map((a) => <option key={a.slug} value={a.slug}>{a.name}{a.scope === "project" ? " (this project)" : ""}</option>)}</Select>
            {chosenAgent?.description && <p className="mt-1 text-xs text-muted">{chosenAgent.description}</p>}</div>)}
        <div><div className="mb-1 text-xs text-muted">Model</div>
          <Select aria-label="Chat model" value={model} disabled={!models?.length} onChange={(e) => setModel(e.target.value)}>
            {!models?.length && <option value="">{models === null ? "Loading models…" : "No models found"}</option>}
            {!!models?.length && <option value="auto">✨ Auto: picks a model per prompt</option>}
            {models?.map((m) => <option key={m.name} value={m.name}>{m.name} · {fmtBytes(m.size)}</option>)}
          </Select></div>
        <div><div className="mb-1 text-xs text-muted">Context window</div>
          <Select aria-label="Chat context" value={ctxValue} onChange={(e) => setCtx(e.target.value === "max" ? (max ?? ctx) : Number(e.target.value))}>
            {options.map((p) => <option key={p} value={p}>{fmtCtx(p)} ctx</option>)}
            {!options.includes(ctx) && !(max && ctx === max) && <option value={ctx}>{ctx.toLocaleString()} ctx</option>}
            {max && <option value="max">Max supported ({fmtCtx(max)})</option>}
          </Select></div>
        {available === false && <p className="text-xs text-warn">Ollama is not reachable: start it, or pick the model later.</p>}
        {models !== null && !models.length && available !== false && <p className="text-xs text-muted">No models yet. You can start the chat and choose one from the chat window.</p>}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={() => setChatSetup(null)}>Cancel</Button>
          <Button onClick={() => void go()} disabled={busy} data-testid="chat-setup-start">Start {noun}</Button>
        </div>
      </div>
    </Dialog>
  );
}
