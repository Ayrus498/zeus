import { ArrowDown, Sparkles, Workflow } from "lucide-react";
import { EXAMPLES, PHASES } from "./phaseUi";

/** What the pipeline shows before the first request: no stages yet, just what is about to happen and a few ideas. The request itself is typed in the box under it. */
export function OrchIntro({ onExample, project }: { onExample(text: string): void; project: string }) {
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center gap-5 py-8 text-center" data-testid="orch-intro">
      <span className="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-accent/30 to-accent/5 text-accent shadow-lg ring-1 ring-accent/30"><Workflow size={30} /></span>
      <div><h2 className="text-xl font-semibold">What should we build{project ? ` in ${project}` : ""}?</h2>
        <p className="mx-auto mt-1 max-w-lg text-sm text-muted">Describe the software in the box below. Seven phases turn it into working, tested code. Each phase writes a document you approve before the next one starts.</p></div>
      <ol className="flex flex-wrap items-center justify-center gap-x-1 gap-y-2 text-[11px] text-muted" aria-label="The phases" data-testid="orch-intro-phases">
        {[1, 2, 3, 4, 5, 6, 7].map((n, i) => { const P = PHASES[n].icon; return (
          <li key={n} className="flex items-center gap-1"><span className="flex items-center gap-1 rounded-full border border-border bg-surface px-2 py-1" title={PHASES[n].blurb}><P size={12} className="text-accent" />{PHASES[n].short}</span>{i < 6 && <span aria-hidden className="text-border">›</span>}</li>); })}
      </ol>
      <div className="w-full">
        <div className="mb-2 flex items-center justify-center gap-1 text-[11px] font-medium uppercase tracking-wide text-muted"><Sparkles size={12} />Ideas to start from</div>
        <div className="flex flex-wrap justify-center gap-2">{EXAMPLES.map((e) => (
          <button key={e} type="button" onClick={() => onExample(e)} data-testid="orch-example" className="cursor-pointer rounded-full border border-border bg-surface px-3 py-1.5 text-xs hover:border-accent hover:text-accent">{e}</button>))}</div>
      </div>
      <ArrowDown size={18} className="animate-bounce text-muted" aria-hidden />
    </div>
  );
}
