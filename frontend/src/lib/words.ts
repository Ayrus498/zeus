import { useApp } from "../stores/app";
import type { Project, SavedState, Session } from "../services/types";

/** What a conversation is called: a "chat" when no folder is open (it has nowhere to keep files), a "session" once it belongs to a folder/project. */
export type Noun = "chat" | "session";
export const nounFor = (project?: { scratch?: boolean } | null): Noun => (!project || project.scratch ? "chat" : "session");
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** The noun for the project that is open right now. */
export const useNoun = (): Noun => nounFor(useApp((s) => s.project));
/** A conversation that was never renamed is stored as "New session"; it is shown with the noun that fits where it lives. */
export const displayTitle = (title: string, noun: Noun) => (/^New (chat|session)$/.test(title) ? `New ${noun}` : title);

export interface Resume { session: Session; folder: Project | null }          // folder is null for a chat that has no folder

/** The conversation "Resume" should open: the one that was open when Zeus-Agent was last closed (from the saved state), else the most recently used one in the history.
 *  A conversation in a folder that no longer exists is skipped. Sessions of the hidden no-folder project are the ones whose project is not in `projects`. */
export function pickResume(saved: SavedState | null, recent: Session[], projects: Project[]): Resume | null {
  const candidates = [...(saved?.resolved?.session ? [saved.resolved.session] : []), ...recent];
  for (const s of candidates) {
    const folder = projects.find((p) => p.id === s.project_id) ?? null;
    if (folder && folder.exists === false) continue;
    return { session: s, folder };
  }
  return null;
}
