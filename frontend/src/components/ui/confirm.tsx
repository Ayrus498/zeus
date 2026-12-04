import { useEffect, useState } from "react";
import { Dialog } from "./dialog";
import { Button } from "./button";

export interface ConfirmRequest { title: string; description: string; confirmLabel?: string; option?: { label: string; hint?: string }; onConfirm: (option?: boolean) => void | Promise<void> }

/** In-app replacement for window.confirm(), which the Tauri/WebKitGTK webview silently answers with "false". */
export function ConfirmDialog({ request, onClose }: { request: ConfirmRequest | null; onClose: () => void }) {
  const [opt, setOpt] = useState(false);                                     // the extra choice of a request (a checkbox), off every time
  useEffect(() => { setOpt(false); }, [request]);
  return (
    <Dialog open={!!request} onOpenChange={(o) => !o && onClose()} title={request?.title ?? ""} description={request?.description} className="w-[min(420px,94vw)]">
      {request?.option && <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs" data-testid="confirm-option"><input type="checkbox" checked={opt} onChange={(e) => setOpt(e.target.checked)} className="mt-0.5" data-testid="confirm-option-box" />
        <span><span className="font-medium">{request.option.label}</span>{request.option.hint && <span className="block text-muted">{request.option.hint}</span>}</span></label>}
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" autoFocus data-testid="confirm-ok" onClick={() => { const r = request; onClose(); void r?.onConfirm(request?.option ? opt : undefined); }}>{request?.confirmLabel ?? "Delete"}</Button>
      </div>
    </Dialog>
  );
}
