import { HistoryTab } from "./HistoryTab";
import { useEffect, useState } from "react";
import { FileText, X } from "lucide-react";
import { api } from "../../services/api";
import { cn } from "../../lib/utils";
import { FilesView } from "../file-explorer/FileTree";
import { DiffView } from "../chat/DiffView";

const MAX_SHOWN = 200_000;

/** The Files tab of the Orchestrator: the files of the selected project folder, with the same right-click menu as everywhere (open, open with, show in the file manager, copy path, new, rename,
 *  delete), and the file you click shown in the section below, which is always there (empty until you pick a file): the file itself, or its changes like `git diff`. The tree reads again whenever a stage finishes or a file is made. */
export function OrchFiles({ project, pipeline, running, version, readOnly, onChanged, notify }: {
  project: { id: number; name: string; path: string }; pipeline: string; running: boolean; version: number; readOnly: boolean; onChanged(): void; notify(text: string, level?: "info" | "error"): void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [diff, setDiff] = useState<{ diff: string; source: string; note: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [view, setView] = useState<"file" | "changes" | "history">("file");
  const [bump, setBump] = useState(0);
  const close = () => { setOpen(null); setText(null); setDiff(null); setProblem(null); };
  useEffect(() => { close(); }, [project.id]);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setProblem(null);
    const nope = (e: unknown) => String(e instanceof Error ? e.message : e).replace(/^binary file$/, "This is a binary file: use Open with in the right-click menu.");
    api.file(project.id, open).then((r) => { if (live) setText(r.content.length > MAX_SHOWN ? r.content.slice(0, MAX_SHOWN) + "\n… (shortened)" : r.content); })
      .catch((e) => { if (live) { setText(null); setProblem(nope(e)); } });
    api.fileDiff(project.id, open).then((d) => { if (live) setDiff(d); }).catch(() => { if (live) setDiff(null); });
    return () => { live = false; };
  }, [project.id, open, version, bump]);
  const tab = (id: "file" | "changes" | "history", label: string) => (
    <button type="button" role="tab" aria-selected={view === id} data-testid={`orch-file-tab-${id}`} disabled={!open && id !== "history"} onClick={() => setView(id)}
      className={cn("cursor-pointer rounded px-2 py-0.5 text-[11px] disabled:cursor-default disabled:opacity-40", view === id ? "bg-accent/20 text-accent" : "text-muted hover:bg-surface-2")}>{label}</button>);
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="orch-files">
      <div className="h-[45%] shrink-0 overflow-auto border-b border-border" data-testid="orch-files-top">
        <FilesView host={{ project, version: version + bump, changes: [], readOnly, openPath: open, onOpen: (p) => { setOpen(p); setView("file"); }, onClose: close, notify, external: true,
          changed: () => { setBump((b) => b + 1); onChanged(); } }} />
      </div>
      <div className="flex min-h-0 flex-1 flex-col" data-testid="orch-file-viewer">
        <div className="flex items-center gap-2 border-b border-border px-3 py-1.5 text-xs text-muted"><FileText size={13} /><span className="min-w-0 flex-1 truncate font-mono" title={open ?? ""} data-testid="orch-file-name">{open ?? ""}</span>
          <div className="flex shrink-0 gap-1" role="tablist" aria-label="File view">{tab("file", "File")}{tab("changes", "Changes")}{tab("history", "History")}</div>
          {open && <button className="cursor-pointer rounded p-0.5 hover:text-foreground" aria-label="Close the file" onClick={close}><X size={13} /></button>}</div>
        {view === "history" ? <div className="min-h-0 flex-1 overflow-auto" data-testid="orch-file-history"><HistoryTab pid={project.id} pipeline={pipeline} refresh={String(version + bump)} running={running} notify={notify} /></div>
          : !open ? null : problem ? <p className="p-3 text-xs text-muted" data-testid="orch-file-problem">{problem}</p>
          : view === "file" ? <pre className="min-h-0 flex-1 overflow-auto whitespace-pre p-3 font-mono text-[11px]" data-testid="orch-file-text">{text ?? "Loading…"}</pre>
          : <div className="min-h-0 flex-1 overflow-auto p-2" data-testid="orch-file-changes">
            {!diff ? <p className="p-1 text-xs text-muted">Loading…</p> : <>
              <p className="mb-1 px-1 text-[11px] text-muted" data-testid="orch-file-diff-note">{diff.note.charAt(0).toUpperCase() + diff.note.slice(1)}.</p>
              {diff.diff.trim() ? <DiffView diff={diff.diff} maxHeight={100000} /> : <p className="px-1 text-xs text-muted" data-testid="orch-file-diff-none">{diff.source === "none" ? "Nothing to compare with." : "No difference."}</p>}</>}
          </div>}
      </div>
    </div>
  );
}
