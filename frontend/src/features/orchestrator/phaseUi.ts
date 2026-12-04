import { Blocks, Boxes, Code2, FileText, FlaskConical, Puzzle, ShieldCheck } from "lucide-react";
import type { OrchStatus } from "../../services/types";

/** What each phase is, in a line, and its icon: the pipeline's stages as the pages draw them. */
export const PHASES: Record<number, { icon: typeof FileText; short: string; blurb: string }> = {
  1: { icon: FileText, short: "Requirements", blurb: "What the software must do: users, features and how each is checked" },
  2: { icon: Boxes, short: "System", blurb: "The parts of the system, how they talk, and the data they keep" },
  3: { icon: Blocks, short: "Architecture", blurb: "Modules, the key decisions and why, and the folder layout" },
  4: { icon: Puzzle, short: "Detail", blurb: "The files, functions and algorithms to write, in enough detail to build" },
  5: { icon: Code2, short: "Code", blurb: "The code itself, written and run to see that it starts" },
  6: { icon: FlaskConical, short: "Tests", blurb: "Automated tests that show every requirement works" },
  7: { icon: ShieldCheck, short: "Verify", blurb: "The real test run, with repair rounds if it fails" },
};

/** The title of a phase, used instead of its number everywhere the page names one (the number is only an order). */
export const STAGE_TITLE: Record<number, string> = { 1: "Requirements", 2: "System design", 3: "Architecture", 4: "Detailed design", 5: "Implementation", 6: "Testing", 7: "Verification", 8: "Deployment", 9: "Debug" };
export const stageTitle = (n: number): string => STAGE_TITLE[n] ?? `Phase ${n}`;

/** Tailwind classes for a status: the accent bar of a card, the tint of the phase icon, the ring of the rail node. */
export const LOOK: Record<OrchStatus, { bar: string; tile: string; ring: string; pill: string }> = {
  pending: { bar: "border-l-border", tile: "bg-surface-2 text-muted", ring: "border-border text-muted", pill: "bg-surface-2 text-muted" },
  running: { bar: "border-l-accent", tile: "bg-accent/15 text-accent", ring: "border-accent text-accent", pill: "bg-accent/15 text-accent" },
  review: { bar: "border-l-warn", tile: "bg-warn/15 text-warn", ring: "border-warn text-warn", pill: "bg-warn/15 text-warn" },
  approved: { bar: "border-l-ok", tile: "bg-ok/15 text-ok", ring: "border-ok bg-ok/10 text-ok", pill: "bg-ok/15 text-ok" },
  stale: { bar: "border-l-warn", tile: "bg-warn/10 text-warn", ring: "border-warn/60 text-warn", pill: "bg-warn/15 text-warn" },
  failed: { bar: "border-l-danger", tile: "bg-danger/15 text-danger", ring: "border-danger text-danger", pill: "bg-danger/15 text-danger" },
};

/** Whether a card starts open: the stage in progress, waiting, failed or out of date, and the next one to start; approved stages fold away. */
export const startsOpen = (status: OrchStatus, isNext: boolean): boolean => status === "approved" ? false : status === "pending" ? isNext : true;

/** How far along the pipeline is, as a share of approved stages (0-100). */
export const pipelinePercent = (statuses: OrchStatus[]): number => (statuses.length ? Math.round((100 * statuses.filter((s) => s === "approved").length) / statuses.length) : 0);

/** Example requests offered before the first one is written. */
export const EXAMPLES = ["A command-line todo list in Python", "A REST API for a small bookstore with tests", "A landing page for a coffee shop", "A calculator web app with history"];
