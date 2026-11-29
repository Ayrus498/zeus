import { useEffect, useState } from "react";
import { Dialog } from "../../components/ui/dialog";
import { Button } from "../../components/ui/button";

export interface NameRequest { title: string; label: string; initial?: string; confirmLabel: string; allowSlash?: boolean; onSubmit: (name: string) => void | Promise<void> }

/** Asks for a name (new file, new folder, rename). */
export function NameDialog({ request, onClose }: { request: NameRequest | null; onClose: () => void }) {
  const [name, setName] = useState("");
  useEffect(() => setName(request?.initial ?? ""), [request]);
  const t = name.trim();
  const bad = !t || /[\\\0]/.test(t) || (!request?.allowSlash && t.includes("/")) || t === "." || t === ".." || t.startsWith("/") || t.split("/").includes("..");
  const go = () => { if (bad || !request) return; const r = request; onClose(); void r.onSubmit(t); };
  return (
    <Dialog open={!!request} onOpenChange={(o) => !o && onClose()} title={request?.title ?? ""} description={request?.label} className="w-[min(420px,94vw)]">
      <form className="mt-3" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <input autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-label={request?.label} data-testid="name-input" spellCheck={false}
          onFocus={(e) => { const dot = e.currentTarget.value.lastIndexOf("."); e.currentTarget.setSelectionRange(0, dot > 0 ? dot : e.currentTarget.value.length); }}
          className="h-9 w-full rounded-md border border-border bg-surface px-2 text-sm outline-none focus:border-accent" />
        {name && bad && <p className="mt-1 text-[11px] text-danger">{request?.allowSlash ? "Use a name without .. or a leading slash." : "Use a plain name, without slashes."}</p>}
        <div className="mt-4 flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" disabled={bad} data-testid="name-ok">{request?.confirmLabel}</Button>
        </div>
      </form>
    </Dialog>
  );
}
