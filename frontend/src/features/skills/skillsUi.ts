import type { KitItem, SkillDraft } from "../../services/types";

export const SCOPE_LABEL: Record<KitItem["scope"], string> = { builtin: "Built in", user: "You", project: "This project" };

/** "a, b ,A" -> ["a", "b"] (lower case, no empties, no repeats): the lists a skill's header holds. */
export const toList = (s: string): string[] => [...new Set(s.split(",").map((x) => x.trim().toLowerCase()).filter(Boolean))].slice(0, 16);
export const fromList = (l: string[] | undefined): string => (l ?? []).join(", ");

/** Skills matching a search (name, description, tags, triggers, project kinds), the project's own first, then yours, then the built-in ones. */
export function filterSkills(skills: KitItem[], query: string): KitItem[] {
  const q = query.trim().toLowerCase();
  const order = { project: 0, user: 1, builtin: 2 } as const;
  return skills
    .filter((s) => !q || [s.name, s.description, ...(s.tags ?? []), ...(s.triggers ?? []), ...(s.applies_to ?? [])].some((x) => x.toLowerCase().includes(q)))
    .sort((a, b) => order[a.scope] - order[b.scope] || a.name.localeCompare(b.name));
}

export const blankDraft = (): SkillDraft => ({ name: "", description: "", triggers: [], tags: [], applies_to: [], instructions: "" });

/** The draft as the creator's text fields hold it. */
export const draftFields = (d: SkillDraft) => ({ name: d.name, description: d.description, triggers: fromList(d.triggers), tags: fromList(d.tags), applies: fromList(d.applies_to), instructions: d.instructions });

/** Where a skill is saved, written out for the user. */
export const skillPath = (scope: "project" | "user", projectPath: string | undefined) => `${scope === "project" && projectPath ? projectPath : "~"}/.zeus/skills/<name>/SKILL.md`;
