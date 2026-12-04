import { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, Search, Sparkles, Trash2, Wand2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { ConfirmDialog, type ConfirmRequest } from "../../components/ui/confirm";
import { api } from "../../services/api";
import { useApp } from "../../stores/app";
import { cn } from "../../lib/utils";
import type { KitItem, SkillPreview } from "../../services/types";
import { SkillCreator } from "./SkillCreator";
import { filterSkills, SCOPE_LABEL } from "./skillsUi";

const BADGE = { builtin: "bg-surface-2 text-muted", user: "bg-accent/15 text-accent", project: "bg-ok/15 text-ok" } as const;

/** The Skills tab: the skills available (built in, yours, this project's), which ones were used in this conversation, a box to see which skills a request would get, and the creator.
 *  In the Orchestrator it is given the project (`project`), the phases each skill was used in (`usedBy`: skill name -> phases) and the pipeline's conversation (`sessionId`). */
export function SkillsPanel({ project: given, usedBy, sessionId }: { project?: { id: number; path: string; name: string } | null; usedBy?: Record<string, string[]>; sessionId?: number | null } = {}) {
  const store = useApp();
  const { project, session, usedSkills, toast } = store;
  const orch = given !== undefined;
  const [mine, setMine] = useState<KitItem[]>([]);
  const skills = orch ? mine : store.skills;
  const refreshSkills = orch ? () => api.kit(given?.id ?? null).then((k) => setMine(k.skills)).catch(() => setMine([])) : store.refreshSkills;
  const real = orch ? given : project && !project.scratch ? project : null;
  const [auto, setAuto] = useState(true);
  const [learning, setLearning] = useState(true);
  const [last, setLast] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [creator, setCreator] = useState<{ edit: KitItem | null; fromChat: boolean } | null>(null);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [prompt, setPrompt] = useState("");
  const [preview, setPreview] = useState<SkillPreview | null>(null);
  useEffect(() => { void refreshSkills(); api.kit((orch ? given?.id : project?.id) ?? null).then((k) => { setAuto(k.auto_skills !== false); setLearning(k.learning !== false); setLast(k.learning_last?.what ?? ""); }).catch(() => undefined); }, [orch ? given?.id : project?.id]);        // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => filterSkills(skills, query), [skills, query]);
  const used = new Set(usedSkills.map((u) => u.slug));
  const isUsed = (s: KitItem) => (orch ? !!usedBy?.[s.name] : used.has(s.slug));
  const usedNow = orch ? Object.entries(usedBy ?? {}).map(([name, phases]) => ({ slug: name, name, why: [phases.join(", ")] })) : usedSkills;
  const setLearn = async (on: boolean) => { setLearning(on); try { await api.learningSettings(on); } catch (e) { setLearning(!on); toast(String(e instanceof Error ? e.message : e), "error"); } };
  const setAutoSkills = async (on: boolean) => { setAuto(on); try { await api.skillSettings(on); } catch (e) { setAuto(!on); toast(String(e instanceof Error ? e.message : e), "error"); } };
  const tryPrompt = async () => { if (prompt.trim()) { try { setPreview(await api.skillPreview(prompt.trim(), real?.id ?? null)); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } } };
  const remove = (s: KitItem) => setConfirm({ title: `Delete the skill "${s.name}"?`, confirmLabel: "Delete", description: "Its file is removed. Requests no longer get it.",
    onConfirm: async () => { try { await api.deleteKit("skill", s.scope, s.slug, real?.id ?? null); await refreshSkills(); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } } });
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="skills-panel">
      <div className="space-y-2 border-b border-border p-3">
        <div className="flex items-center gap-2"><Sparkles size={15} className="text-accent" /><h2 className="text-sm font-semibold">Skills</h2><span className="text-xs text-muted" data-testid="skills-count">{skills.length} available</span>
          <Button size="sm" className="ml-auto" onClick={() => setCreator({ edit: null, fromChat: false })} data-testid="skill-new"><Plus size={13} />New skill</Button></div>
        <label className="flex cursor-pointer items-center gap-2 text-xs" title="On: Zeus-Agent looks at your request and the project and puts the best matching skills into the prompt. Off: a skill is used only when you type /name or the model asks for it.">
          <input type="checkbox" checked={auto} onChange={(e) => void setAutoSkills(e.target.checked)} data-testid="skills-auto" />Choose skills automatically for each request</label>
        <label className="flex cursor-pointer items-center gap-2 text-xs" title="After a request that took real work, an error that was solved or a correction from you, Zeus-Agent looks back at the conversation and keeps what is worth keeping: notes about you and the project, a new skill, a fix to a skill it used. It says what it kept in the chat.">
          <input type="checkbox" checked={learning} onChange={(e) => void setLearn(e.target.checked)} data-testid="skills-learning" />Learn from my work (memory and skills, kept in the background)</label>
        {learning && last && <div className="text-[11px] text-muted" data-testid="skills-learned-last">Last review: {last}</div>}
        <div className="relative"><Search size={13} className="absolute left-2 top-2.5 text-muted" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search skills" aria-label="Search skills" data-testid="skills-search"
          className="h-8 w-full rounded-md border border-border bg-surface-2 pl-7 pr-2 text-xs outline-none focus:border-accent" /></div>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3">
        {usedNow.length > 0 && (
          <div className="rounded-lg border border-accent/40 bg-accent/5 p-2.5 text-xs" data-testid="skills-used">
            <div className="mb-1 font-medium">{orch ? "Used by the Orchestrator's agents" : "Used for the last request"}</div>
            {usedNow.map((u) => <div key={u.slug} className="flex gap-1.5"><span className="font-medium text-accent">{u.name}</span><span className="min-w-0 truncate text-muted">{u.why.join(" · ")}</span></div>)}
          </div>)}
        <ul className="space-y-1.5" data-testid="skills-list">
          {!shown.length && <li className="text-xs text-muted" data-testid="skills-empty">{skills.length ? "No skill matches the search." : "No skills yet."}</li>}
          {shown.map((s) => (
            <li key={`${s.scope}/${s.slug}`} className={cn("rounded-lg border bg-surface p-2.5", isUsed(s) ? "border-accent" : "border-border")} data-testid="skill-item" data-slug={s.slug} data-scope={s.scope}>
              <div className="flex items-start gap-2">
                <button className="min-w-0 flex-1 cursor-pointer text-left" onClick={() => setOpen(open === s.slug ? null : s.slug)} aria-expanded={open === s.slug}>
                  <div className="flex flex-wrap items-center gap-1.5"><span className="text-sm font-medium">{s.name}</span>
                    <span className={cn("rounded px-1.5 text-[10px]", BADGE[s.scope])} title={s.path}>{SCOPE_LABEL[s.scope]}</span>
                    {isUsed(s) && <span className="rounded bg-accent px-1.5 text-[10px] text-accent-foreground" data-testid="skill-used" title={orch ? `Used in: ${(usedBy?.[s.name] ?? []).join(", ")}` : undefined}>used</span>}</div>
                  {s.description && <div className="mt-0.5 text-xs text-muted">{s.description}</div>}
                  <div className="mt-1 flex flex-wrap gap-1">{[...(s.applies_to ?? []).map((t) => `for ${t}`), ...(s.tags ?? [])].map((t) => <span key={t} className="rounded bg-surface-2 px-1.5 text-[10px] text-muted">{t}</span>)}</div>
                </button>
                <div className="flex shrink-0 gap-0.5">
                  <button className="cursor-pointer rounded p-1 text-muted hover:text-accent" title={s.readonly ? "Copy it to change it" : "Edit"} aria-label={`${s.readonly ? "Copy" : "Edit"} ${s.name}`} data-testid="skill-edit" onClick={() => setCreator({ edit: s, fromChat: false })}><Pencil size={13} /></button>
                  {!s.readonly && <button className="cursor-pointer rounded p-1 text-muted hover:text-danger" title="Delete" aria-label={`Delete ${s.name}`} data-testid="skill-delete" onClick={() => remove(s)}><Trash2 size={13} /></button>}
                </div>
              </div>
              {open === s.slug && <div className="mt-2 space-y-1.5 border-t border-border pt-2 text-xs">
                {s.triggers?.length ? <div><span className="text-muted">Triggers: </span>{s.triggers.join(", ")}</div> : null}
                <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-background p-2 font-mono text-[11px]" data-testid="skill-body">{s.instructions}</pre></div>}
            </li>))}
        </ul>
        <div className="space-y-2 rounded-lg border border-border p-2.5" data-testid="skills-try">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">Try a request</div>
          <div className="flex gap-2"><input value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void tryPrompt(); }} aria-label="A request to try" data-testid="skills-try-input"
            placeholder="e.g. write pytest tests for the parser" className="h-8 min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 text-xs outline-none focus:border-accent" />
            <Button size="sm" variant="secondary" onClick={() => void tryPrompt()} disabled={!prompt.trim()} data-testid="skills-try-go">Which skills?</Button></div>
          {preview && <div className="text-xs" data-testid="skills-try-result">
            <div className="text-muted">{preview.project_types.length ? `Project: ${preview.project_types.join(", ")}. ` : "No project kind detected. "}{preview.request_types.length ? `Request: ${preview.request_types.join(", ")}.` : ""}{!preview.auto_skills && " Automatic choice is off."}</div>
            {preview.picked.length ? preview.picked.map((p) => <div key={p.slug} className="mt-1"><span className="font-medium text-accent">{p.name}</span> <span className="text-muted">{p.why.join(" · ")}</span></div>) : <div className="mt-1 text-muted">No skill matches this request.</div>}</div>}
        </div>
        {(orch ? !!sessionId : !!session) && <Button variant="outline" size="sm" className="w-full" onClick={() => setCreator({ edit: null, fromChat: true })} data-testid="skill-from-chat-open"><Wand2 size={13} />Make a skill from this conversation</Button>}
      </div>
      <SkillCreator open={!!creator} onClose={() => setCreator(null)} edit={creator?.edit ?? null} fromChat={creator?.fromChat ?? false} onSaved={() => void refreshSkills()}
        {...(orch ? { sessionId: sessionId ?? null, projectOverride: given ?? null } : {})} />
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
    </div>
  );
}
