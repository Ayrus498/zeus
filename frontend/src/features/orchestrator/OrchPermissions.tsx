import { useEffect, useState } from "react";
import { Shield } from "lucide-react";
import { Button } from "../../components/ui/button";
import { ConfirmDialog, type ConfirmRequest } from "../../components/ui/confirm";
import { Dialog } from "../../components/ui/dialog";
import { Select } from "../../components/ui/select";
import { api, type PermInfo } from "../../services/api";
import type { Policy } from "../../services/types";
import { ACTION_LABEL, needsConfirm, PRESETS, presetOf, type PresetId } from "./permissionPresets";

/** The permission level of the open project, next to Auto proceed: what the pipeline's agents may do without asking. It is the project's own permission setting, so it also applies to
 *  chats in the same folder; a change is used from the next stage on. */
export function OrchPermissions({ pid, onChanged, toast }: { pid: number; onChanged?: () => void; toast(text: string, level?: "info" | "error" | "success"): void }) {
  const [perms, setPerms] = useState<PermInfo | null>(null);
  const [custom, setCustom] = useState(false);
  const [draft, setDraft] = useState<Record<string, Policy>>({});
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  useEffect(() => { let live = true; setPerms(null); api.getPerms(pid).then((p) => live && setPerms(p)).catch(() => undefined); return () => { live = false; }; }, [pid]);
  if (!perms) return null;
  const current = presetOf(perms.mode, perms.policy);
  const apply = async (id: PresetId) => {
    const p = PRESETS.find((x) => x.id === id)!;
    if (id === "custom") { setDraft({ ...perms.policy }); setCustom(true); return; }
    try { setPerms(await api.setPerms(pid, p.mode, p.policy)); onChanged?.(); toast(`Permissions: ${p.label}. Used from the next stage on.`, "success"); }
    catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); }
  };
  const choose = (id: PresetId) => {
    if (needsConfirm(id)) setConfirm({ title: "Allow everything?", confirmLabel: "Allow everything", description: "The agents of this project's pipelines will delete files, install packages and run git commit and push without asking. Commands that are never allowed (sudo, rm -rf /, curl | sh) stay blocked. Only use this in a project you can restore." , onConfirm: () => apply(id) });
    else void apply(id);
  };
  const preset = PRESETS.find((p) => p.id === current)!;
  return (
    <>
      <div className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs" data-testid="orch-permissions-label" title={preset.hint}>
        <Shield size={13} className="text-accent" />
        <Select aria-label="Permissions" value={current} data-testid="orch-permissions" onChange={(e) => choose(e.target.value as PresetId)} className="h-6 max-w-[15rem] border-0 bg-transparent py-0 text-xs">
          {PRESETS.map((p) => <option key={p.id} value={p.id} title={p.hint}>{p.label}</option>)}
        </Select>
        {current === "custom" && <Button variant="ghost" size="sm" onClick={() => { setDraft({ ...perms.policy }); setCustom(true); }}>Edit</Button>}
      </div>
      <Dialog open={custom} onOpenChange={setCustom} title="Custom permissions" description="Allow, ask or deny each operation for this project's agents. Enforced by the backend.">
        <div className="space-y-2" data-testid="orch-custom-permissions">
          {Object.keys(ACTION_LABEL).map((a) => (
            <div key={a} className="flex items-center justify-between text-sm"><span>{ACTION_LABEL[a]}</span>
              <Select value={draft[a] ?? "ask"} data-testid={`orch-perm-${a}`} onChange={(e) => setDraft({ ...draft, [a]: e.target.value as Policy })}>
                <option value="allow">Allow</option><option value="ask">Ask</option><option value="deny">Deny</option></Select></div>))}
          <div className="flex justify-end pt-2"><Button data-testid="orch-perm-save" onClick={async () => { try { setPerms(await api.setPerms(pid, "custom", draft)); setCustom(false); onChanged?.(); toast("Custom permissions saved. Used from the next stage on.", "success"); } catch (e) { toast(String(e instanceof Error ? e.message : e), "error"); } }}>Save</Button></div>
        </div>
      </Dialog>
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
    </>
  );
}
