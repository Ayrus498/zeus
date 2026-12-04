import { useEffect, useState } from "react";
import { Loader2, Sparkles } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/dialog";
import { Select } from "../../components/ui/select";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";
import { cn } from "../../lib/utils";
import type { KitItem, ModelInfo } from "../../services/types";
import { tidyPath } from "../welcome/WelcomeScreen";
import { draftFields, skillPath, toList } from "./skillsUi";

const field = "w-full rounded-md border border-border bg-surface-2 px-2 text-sm outline-none focus:border-accent";

/** The skill creator: describe what the skill is for (or learn it from this conversation), let a local model write it, edit the draft, save it. The saved skill is used by the engine like any other:
 *  it is chosen for requests that match its triggers, tags and project kinds. Everything can also be typed by hand. */
export function SkillCreator({ open, onClose, edit, fromChat, onSaved, sessionId, projectOverride }: { open: boolean; onClose(): void; edit: KitItem | null; fromChat: boolean; onSaved(it: KitItem): void;
  sessionId?: number | null; projectOverride?: { id: number; path: string; name?: string } | null }) {
  const { project, session: chatSession, settings, models: installed, toast } = useApp();
  const session = sessionId ? { id: sessionId, model: chatSession?.model } : chatSession;                // (the Orchestrator learns from its own conversation)
  const real = projectOverride !== undefined ? projectOverride : project && !project.scratch ? project : null;
  const [models, setModels] = useState<ModelInfo[]>(installed);
  const [model, setModel] = useState("");
  const [about, setAbout] = useState("");
  const [learn, setLearn] = useState(false);
  const [f, setF] = useState(draftFields({ name: "", description: "", triggers: [], tags: [], applies_to: [], instructions: "" }));
  const [scope, setScope] = useState<"project" | "user">("user");
  const [busy, setBusy] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [wrote, setWrote] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setErr(null); setWarnings([]); setWrote(null); setAbout(""); setLearn((fromChat || !!sessionId) && !edit);
    setScope(edit && edit.scope !== "builtin" ? edit.scope : real ? "project" : "user");
    setF(edit ? draftFields({ name: edit.name, description: edit.description, triggers: edit.triggers ?? [], tags: edit.tags ?? [], applies_to: edit.applies_to ?? [], instructions: edit.instructions })
      : draftFields({ name: "", description: "", triggers: [], tags: [], applies_to: [], instructions: "" }));
    api.models().then((m) => { const l = m.filter((x) => !x.embedding); setModels(l); setModel((cur) => cur || (session?.model && session.model !== "auto" ? session.model : settings?.default_model ?? l[0]?.name ?? "")); }).catch(() => undefined);
  }, [open]);                                                                           // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const canWrite = (about.trim() || (learn && session)) && model && !busy;
  const draft = async () => {
    setBusy(true); setErr(null); setWarnings([]);
    try {
      const r = await api.generateSkill({ description: about.trim(), project_id: real?.id ?? null, session_id: learn && session ? session.id : null, model });
      setF(draftFields(r.draft)); setWarnings(r.warnings); setWrote(r.model);
    } catch (e) { setErr(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); }
  };
  const save = async () => {
    setErr(null);
    try {
      const it = await api.saveKit("skill", { scope, project_id: real?.id ?? null, name: f.name.trim(), description: f.description.trim(), instructions: f.instructions, triggers: toList(f.triggers), tags: toList(f.tags), applies_to: toList(f.applies),
        overwrite: !!edit && edit.scope === scope });
      toast(`Saved the skill "${it.name}" in ${tidyPath(it.path, settings?.home)}. It is used for requests that match it.`, "success");
      onSaved(it); onClose();
    } catch (e) { setErr(String(e instanceof Error ? e.message : e)); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} className="w-[min(760px,94vw)]" title={edit ? `Edit skill: ${edit.name}` : "New skill"}
      description="A skill is a procedure for one kind of task. Describe it and a local model writes it; check it, then save. Zeus-Agent then uses it by itself for requests that fit.">
      <div className="space-y-3 text-sm" data-testid="skill-creator">
        {!edit && (
          <div className="space-y-2 rounded-lg border border-border bg-surface-2/40 p-3">
            <div className="text-[11px] font-medium uppercase tracking-wide text-muted">Write it with a local model</div>
            <textarea className={cn(field, "min-h-16 py-2")} value={about} onChange={(e) => setAbout(e.target.value)} aria-label="What the skill is for" data-testid="skill-describe"
              placeholder="What is it for? For example: how we release this project: bump the version, update the changelog, tag, build the package" />
            <div className="flex flex-wrap items-center gap-2">
              <Select aria-label="Model that writes the skill" value={model} onChange={(e) => setModel(e.target.value)} data-testid="skill-model">
                {!models.length && <option value="">No model installed</option>}{models.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}</Select>
              {session && <label className="flex cursor-pointer items-center gap-1.5 text-xs"><input type="checkbox" checked={learn} onChange={(e) => setLearn(e.target.checked)} data-testid="skill-from-chat" />{sessionId ? "Learn from this pipeline run" : "Learn from this conversation"}</label>}
              <Button className="ml-auto" size="sm" onClick={() => void draft()} disabled={!canWrite} data-testid="skill-draft">{busy ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}{busy ? "Writing…" : "Write the skill"}</Button>
            </div>
            {wrote && <p className="text-[11px] text-muted" data-testid="skill-wrote">Written by {wrote}. Read it, change what is wrong, then save.</p>}
          </div>)}
        {warnings.length > 0 && <ul className="space-y-0.5 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-xs text-warn" data-testid="skill-warnings">{warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        <input className={cn(field, "h-9")} value={f.name} onChange={set("name")} placeholder="Name, e.g. Release notes" aria-label="Skill name" data-testid="skill-name" />
        <input className={cn(field, "h-9")} value={f.description} onChange={set("description")} placeholder="When to use it (one line)" aria-label="Skill description" data-testid="skill-description" />
        <div className="grid gap-2 md:grid-cols-3">
          <label className="text-[11px] text-muted">Triggers: words in a request that mean it applies<input className={cn(field, "mt-0.5 h-9 text-sm text-foreground")} value={f.triggers} onChange={set("triggers")} placeholder="release notes, changelog" data-testid="skill-triggers" /></label>
          <label className="text-[11px] text-muted">Tags: kinds of work<input className={cn(field, "mt-0.5 h-9 text-sm text-foreground")} value={f.tags} onChange={set("tags")} placeholder="docs, git" data-testid="skill-tags" /></label>
          <label className="text-[11px] text-muted">Only for projects of kind (optional)<input className={cn(field, "mt-0.5 h-9 text-sm text-foreground")} value={f.applies} onChange={set("applies")} placeholder="python, node, web" data-testid="skill-applies" /></label>
        </div>
        <textarea className={cn(field, "min-h-48 py-2 font-mono text-xs")} value={f.instructions} onChange={set("instructions")} aria-label="Skill instructions" data-testid="skill-instructions"
          placeholder={"## When to Use\n...\n\n## Procedure\n1. ...\n\n## Pitfalls\n- ...\n\n## Verification\n..."} />
        {err && <div className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger" role="alert" data-testid="skill-error">{err}</div>}
        <div className="flex flex-wrap items-center gap-3">
          <Select aria-label="Where to save" value={scope} onChange={(e) => setScope(e.target.value as "project" | "user")} data-testid="skill-scope">
            {real && <option value="project">Only this project</option>}<option value="user">All projects</option></Select>
          <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-muted" data-testid="skill-where">{tidyPath(skillPath(scope, real?.path), settings?.home)}</span>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={() => void save()} disabled={!f.name.trim() || !f.instructions.trim()} data-testid="skill-save">Save skill</Button>
        </div>
      </div>
    </Dialog>
  );
}
