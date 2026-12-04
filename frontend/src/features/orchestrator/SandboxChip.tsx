import { ShieldAlert, ShieldCheck, ShieldOff } from "lucide-react";
import { cn } from "../../lib/utils";
import type { OrchView } from "../../services/types";

/** A hint in the header: the sandbox is there for isolation and safety (or why it is not working, or that it is off). Click for the details and the switch in Settings. */
export function SandboxChip({ sandbox, onOpen }: { sandbox: OrchView["sandbox"]; onOpen(): void }) {
  const off = sandbox.mode === "off", broken = !off && !sandbox.ready;
  const Icon = off ? ShieldOff : broken ? ShieldAlert : ShieldCheck;
  const text = off ? "Sandbox off" : broken ? "Sandbox cannot start" : "Sandboxed";
  const hint = off || broken ? sandbox.why
    : "Tests, builds and Launch run in an isolated sandbox for your safety: only the project folder is visible, nothing outside it can be changed, your home folder and secrets are hidden, and there is no network (a package install reaches the registries only). Click for details.";
  return (
    <button type="button" onClick={onOpen} title={hint} data-testid="orch-sandbox-chip" data-state={off ? "off" : broken ? "broken" : "on"}
      className={cn("flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs", off || broken ? "bg-warn/15 text-warn" : "bg-ok/10 text-ok hover:bg-ok/20")}><Icon size={13} />{text}</button>
  );
}
