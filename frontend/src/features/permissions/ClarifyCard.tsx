import { useState } from "react";
import { HelpCircle } from "lucide-react";
import { Button } from "../../components/ui/button";
import type { PermissionRequest } from "../../services/types";
import { answersFor, canSend, type ClarifyQuestion } from "./clarify";

/** The agent's `clarify` tool: one to five questions with up to four choices each (and always a way to type another answer). The reply goes back as JSON, one answer per question. */
export function ClarifyCard({ req, count, respond }: { req: PermissionRequest; count: number; respond(id: string, decision: string): void }) {
  const questions = (req.detail?.questions ?? []) as ClarifyQuestion[];
  const [picked, setPicked] = useState<string[][]>(() => questions.map(() => []));
  const [typed, setTyped] = useState<string[]>(() => questions.map(() => ""));
  const set = <T,>(arr: T[], i: number, v: T) => arr.map((x, j) => (j === i ? v : x));
  const toggle = (i: number, c: string) => setPicked((p) => set(p, i, questions[i].multi_select ? (p[i].includes(c) ? p[i].filter((x) => x !== c) : [...p[i], c]) : [c]));
  return (
    <div className="my-2 overflow-hidden rounded-lg border border-accent/50 bg-surface shadow-lg" role="alertdialog" aria-label="Question from the agent" data-testid="clarify-card">
      <div className="flex items-center gap-2 border-b border-accent/30 bg-accent/10 px-3 py-2 text-sm text-accent">
        <HelpCircle size={16} /><span className="font-medium">{questions.length > 1 ? `${questions.length} questions` : "A question"}</span>
        <span className="ml-auto text-xs text-muted">{count > 1 ? `${count - 1} more waiting · ` : ""}{req.agent}</span>
      </div>
      <div className="space-y-4 p-3 text-sm">
        {questions.map((q, i) => (
          <div key={i} className="space-y-1.5" data-testid={`clarify-q-${i}`}>
            <div className="font-medium">{q.question}</div>
            {q.choices.length > 0 && <div className="flex flex-wrap gap-1.5">
              {q.choices.map((c, k) => (
                <button key={c} type="button" aria-pressed={picked[i].includes(c)} data-testid={`clarify-choice-${i}-${k}`} onClick={() => { toggle(i, c); setTyped((t) => set(t, i, "")); }}
                  className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs ${picked[i].includes(c) ? "border-accent bg-accent/15 text-accent" : "border-border hover:bg-surface-2"}`}>
                  {c}{k === 0 && !q.multi_select ? <span className="ml-1 text-muted">(recommended)</span> : null}</button>))}
            </div>}
            <input value={typed[i]} onChange={(e) => { setTyped((t) => set(t, i, e.target.value)); if (e.target.value) setPicked((p) => set(p, i, [])); }} data-testid={`clarify-text-${i}`}
              placeholder={q.choices.length ? "Or type another answer" : "Type your answer"} aria-label={`Answer to: ${q.question}`}
              className="h-8 w-full rounded-md border border-border bg-surface-2 px-2 text-xs outline-none focus:border-accent" />
          </div>))}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <Button variant="outline" data-testid="clarify-skip" onClick={() => respond(req.id, "reject")} title="Tell the agent to use its best judgment">Skip</Button>
          <Button data-testid="clarify-send" disabled={!canSend(picked, typed)} onClick={() => respond(req.id, JSON.stringify(answersFor(picked, typed)))}>Send answers</Button>
        </div>
      </div>
    </div>
  );
}
