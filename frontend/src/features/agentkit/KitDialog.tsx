import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { ConfirmDialog, type ConfirmRequest } from "../../components/ui/confirm";
import { Dialog } from "../../components/ui/dialog";
import { Select } from "../../components/ui/select";
import { useApp } from "../../stores/app";
import { api } from "../../services/api";
import { cn } from "../../lib/utils";
import type { Kit, KitItem, ModelInfo } from "../../services/types";
import { tidyPath } from "../welcome/WelcomeScreen";

const TOOLS = ["list_files", "read_file", "search_files", "create_file", "edit_file", "delete_file", "run_command", "remember", "git_status", "git_diff"];

/** Where a new entry is saved, written out so the user sees the folder that will hold it. */
export const kitPath = (kind: "agent" | "skill", scope: "project" | "user", projectPath: string | undefined, home: string | undefined) =>
  `${scope === "project" && projectPath ? tidyPath(projectPath, home) : "~"}/.zeus/${kind}s/${kind === "agent" ? "<name>.md" : "<name>/SKILL.md"}`;

/** The "New agent" and "Skills" windows: what exists, and a form to add one. An agent is a persona a chat can start with; a skill is instructions the agent loads when a task matches. */
export function KitDialog() {
  const { kitOpen, setKitOpen, project, settings, refreshSkills, notify } = useApp();
  const kind = kitOpen;
  const real = project && !project.scratch ? project : null;
  const [kit, setKit] = useState<Kit | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [name, setName] = useState(""); const [description, setDescription] = useState(""); const [instructions, setInstructions] = useState("");
  const [model, setModel] = useState(""); const [limit, setLimit] = useState(false); const [tools, setTools] = useState<string[]>(["list_files", "read_file", "search_files"]);
  const [scope, setScope] = useState<"project" | "user">("user");
  const [err, setErr] = useState<string | null>(null);
  const [confirmReq, setConfirmReq] = useState<ConfirmRequest | null>(null);
  const reload = () => api.kit(project?.id ?? null).then(setKit).catch(() => setKit(null));
  useEffect(() => {
    if (!kind) return;
    setErr(null); setName(""); setDescription(""); setInstructions(""); setModel(""); setLimit(false); setScope(real ? "project" : "user");
    void reload();
    if (kind === "agent") api.models().then((m) => setModels(m.filter((x) => !x.embedding))).catch(() => setModels([]));
  }, [kind]);                                                                    // eslint-disable-line react-hooks/exhaustive-deps
  const items: KitItem[] = kind === "agent" ? kit?.agents ?? [] : kit?.skills ?? [];
  const label = kind === "agent" ? "agent" : "skill";
  const save = async () => {
    if (!kind) return;
    try {
      const it = await api.saveKit(kind, { scope, project_id: real?.id ?? null, name: name.trim(), description: description.trim(), instructions, model: kind === "agent" ? model || null : null, tools: kind === "agent" && limit ? tools : [] });
      setName(""); setDescription(""); setInstructions(""); setErr(null);
      notify(`Saved ${label} "${it.name}" in ${tidyPath(it.path, settings?.home)}`);
      await reload(); void refreshSkills();
    } catch (e) { setErr(String(e instanceof Error ? e.message : e)); }
  };
  const remove = (it: KitItem) => setConfirmReq({
    title: `Delete the ${label} "${it.name}"?`, description: `Its file ${tidyPath(it.path, settings?.home)} is removed. Chats that started with it keep working without it.`, confirmLabel: "Delete",
    onConfirm: async () => { try { await api.deleteKit(kind!, it.scope, it.slug, real?.id ?? null); await reload(); void refreshSkills(); } catch (e) { setErr(String(e instanceof Error ? e.message : e)); } },
  });
  const field = "w-full rounded-md border border-border bg-surface-2 px-2 text-sm outline-none focus:border-accent";
  return (
    <Dialog open={!!kind} onOpenChange={(o) => !o && setKitOpen(null)} className="w-[min(720px,94vw)]" title={kind === "agent" ? "Agents" : "Skills"}
      description={kind === "agent" ? "An agent is a persona a chat can start with: its own instructions, and optionally a model and the tools it may use."
        : "A skill is a pack of instructions. The agent loads one when a task matches it, or you apply it by typing /<name> in the prompt box."}>
      <div className="space-y-4 text-sm" data-testid="kit-dialog">
        <div>
          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted">Saved {label}s</div>
          {!items.length && <p className="text-xs text-muted" data-testid="kit-empty">None yet. Add one below.</p>}
          <ul className="max-h-44 space-y-1 overflow-auto">
            {items.map((it) => (
              <li key={`${it.scope}/${it.slug}`} className="group flex items-start gap-2 rounded-md bg-surface-2/60 px-2 py-1.5" data-testid="kit-item">
                <div className="min-w-0 flex-1"><div className="flex items-baseline gap-2"><span className="font-medium">{it.name}</span>
                  <span className="rounded bg-surface px-1.5 text-[10px] text-muted" title={it.path}>{it.scope === "project" ? "this project" : "all projects"}</span>
                  {it.model && <span className="font-mono text-[10px] text-muted">{it.model}</span>}</div>
                  {it.description && <div className="truncate text-xs text-muted">{it.description}</div>}</div>
                <button aria-label={`Delete ${it.name}`} className="cursor-pointer rounded p-1 text-muted hover:text-danger" onClick={() => remove(it)} data-testid="kit-delete"><Trash2 size={13} /></button>
              </li>))}
          </ul>
        </div>
        <div className="space-y-2 border-t border-border pt-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">New {label}</div>
          <input className={cn(field, "h-9")} value={name} onChange={(e) => setName(e.target.value)} placeholder={kind === "agent" ? "Name, e.g. Code reviewer" : "Name, e.g. Release notes"} aria-label="Name" data-testid="kit-name" />
          <input className={cn(field, "h-9")} value={description} onChange={(e) => setDescription(e.target.value)} placeholder={kind === "agent" ? "What it is for (one line)" : "When to use it (one line: the agent reads this to decide)"} aria-label="Description" data-testid="kit-description" />
          <textarea className={cn(field, "min-h-28 py-2 font-mono text-xs")} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Instructions" aria-label="Instructions" data-testid="kit-instructions" />
          {kind === "agent" && (
            <div className="flex flex-wrap items-center gap-3">
              <Select aria-label="Agent model" value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="">Any model (chosen when the chat starts)</option>
                {models.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}</Select>
              <label className="flex cursor-pointer items-center gap-1.5 text-xs"><input type="checkbox" checked={limit} onChange={(e) => setLimit(e.target.checked)} data-testid="kit-limit" />Limit the tools it may use</label>
            </div>)}
          {kind === "agent" && limit && (
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">{TOOLS.map((t) => (
              <label key={t} className="flex cursor-pointer items-center gap-1"><input type="checkbox" checked={tools.includes(t)} onChange={(e) => setTools(e.target.checked ? [...tools, t] : tools.filter((x) => x !== t))} /><span className="font-mono">{t}</span></label>))}</div>)}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted">Save for</span>
            <Select aria-label="Save for" value={scope} onChange={(e) => setScope(e.target.value as "project" | "user")}>
              {real && <option value="project">This project ({real.name})</option>}
              <option value="user">All projects</option></Select>
            <span className="min-w-0 truncate font-mono text-[11px] text-muted" data-testid="kit-where">{kitPath(kind ?? "agent", scope, real?.path, settings?.home)}</span>
          </div>
          {!real && <p className="text-xs text-muted">This chat has no folder yet, so it can only be saved for all projects.</p>}
          {err && <p className="text-xs text-danger" data-testid="kit-error">{err}</p>}
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setKitOpen(null)}>Close</Button><Button onClick={() => void save()} disabled={!name.trim() || !instructions.trim()} data-testid="kit-save">Save {label}</Button></div>
        </div>
      </div>
      <ConfirmDialog request={confirmReq} onClose={() => setConfirmReq(null)} />
    </Dialog>
  );
}
