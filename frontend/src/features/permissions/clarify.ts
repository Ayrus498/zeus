export interface ClarifyQuestion { question: string; choices: string[]; multi_select: boolean }

/** One answer per question: the typed text when there is one, else the chosen options (several are joined). */
export function answersFor(picked: string[][], typed: string[]): string[] {
  return picked.map((p, i) => (typed[i]?.trim() ? typed[i].trim() : p.join(", ")));
}

/** Something must be answered; questions may be left empty (the agent is told they were skipped). */
export function canSend(picked: string[][], typed: string[]): boolean {
  return answersFor(picked, typed).some((a) => a.length > 0);
}
