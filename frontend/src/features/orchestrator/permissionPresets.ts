import type { Mode, Policy } from "../../services/types";

type Policies = Record<string, Policy>;
export const ACTION_LABEL: Record<string, string> = {
  read: "Read project files", create_file: "Create files", edit_file: "Edit files", delete_file: "Delete files",
  run_command: "Execute terminal commands", install_packages: "Install packages", git_commit: "Git commit", git_push: "Git push",
};
const ALL = Object.keys(ACTION_LABEL);
const make = (o: Partial<Policies>): Policies => Object.fromEntries(ALL.map((a) => [a, o[a] ?? "ask"])) as Policies;

export type PresetId = "ask_all" | "read_only" | "files" | "files_commands" | "everything" | "custom";
export interface Preset { id: PresetId; label: string; hint: string; mode: Mode; policy?: Policies }

/** What the permission box offers. Commands that are never allowed (sudo, rm -rf /, curl | sh...) stay blocked in every level. */
export const PRESETS: Preset[] = [
  { id: "ask_all", label: "Ask for everything", hint: "Every write and command asks first (reading is free)", mode: "approval" },
  { id: "read_only", label: "Read only", hint: "Agents may read, nothing else", mode: "read_only" },
  { id: "files", label: "Allow file read and write", hint: "Files are written without asking; commands, deleting, installs and git still ask", mode: "custom", policy: make({ read: "allow", create_file: "allow", edit_file: "allow" }) },
  { id: "files_commands", label: "Allow files and commands", hint: "Also runs commands (tests, builds); deleting, installs and git still ask", mode: "trusted" },
  { id: "everything", label: "Allow everything", hint: "Deleting files, installing packages and git commit/push too: nothing asks", mode: "custom", policy: make({ read: "allow", create_file: "allow", edit_file: "allow", delete_file: "allow", run_command: "allow", install_packages: "allow", git_commit: "allow", git_push: "allow" }) },
  { id: "custom", label: "Custom…", hint: "Choose allow, ask or deny for each operation", mode: "custom" },
];

const same = (a: Policies, b: Policies) => ALL.every((k) => (a[k] ?? "ask") === (b[k] ?? "ask"));

/** Which preset the project's current permissions are (custom when they match none). */
export function presetOf(mode: Mode, policy: Policies): PresetId {
  if (mode === "read_only") return "read_only";
  if (mode === "approval") return "ask_all";
  if (mode === "trusted") return "files_commands";
  for (const p of PRESETS) if (p.policy && same(policy, p.policy)) return p.id;
  return "custom";
}

/** Presets that give an agent more than the usual reach need a second look before they are set. */
export const needsConfirm = (id: PresetId): boolean => id === "everything";
