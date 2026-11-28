import { create } from "zustand";
import { api } from "../../../services/api";
import { useApp } from "../../../stores/app";
import { isOwnOrigin, normalizeUrl } from "./url";
import type { WebProbe } from "../../../services/types";

/** idle: nothing opened yet · checking: asking the backend about the address · ready: shown · blocked: the page refuses to be framed · error: it did not answer / not an address */
export type Phase = "idle" | "checking" | "ready" | "blocked" | "error";

interface BrowserState {
  history: string[]; index: number;            // the addresses opened through the tool (a page's own links inside the frame are not visible to us)
  nonce: number;                               // changes to reload the frame
  phase: Phase; info: Extract<WebProbe, { ok: true }> | null; error: string | null;
  forced: boolean;                             // "Show anyway" on a page that refuses framing
  open(input: string): boolean;                // a link was clicked or an address typed: show the tool and load it
  back(): void; forward(): void; reload(): void; showAnyway(): void;
  current(): string | null;
}

let seq = 0;                                   // the newest request wins
const ownOrigin = () => (typeof window === "undefined" ? "" : window.location.origin);

export const useBrowser = create<BrowserState>((set, get) => {
  async function load(url: string) {
    const mine = ++seq;
    set({ phase: "checking", info: null, error: null, forced: false, nonce: get().nonce + 1 });
    if (isOwnOrigin(url, ownOrigin())) { set({ phase: "error", error: "That is Zeus-Agent itself: it cannot be shown inside its own window." }); return; }
    try {
      const p = await api.browserProbe(url);
      if (mine !== seq) return;
      if (!p.ok) set({ phase: "error", error: p.error });
      else set({ info: p, phase: p.frameable ? "ready" : "blocked" });
    } catch (e) {
      if (mine !== seq) return;
      set({ phase: "error", error: `Could not check the address: ${e instanceof Error ? e.message : e}` });
    }
  }
  return {
    history: [], index: -1, nonce: 0, phase: "idle", info: null, error: null, forced: false,
    current: () => get().history[get().index] ?? null,
    open(input) {
      const url = normalizeUrl(input);
      useApp.getState().setRightTab("browser");                                       // it opens on the right, whatever was shown there
      if (!url) { set({ phase: "error", info: null, error: `"${input.trim().slice(0, 80)}" is not a web address. Use http://… or https://…, or something like localhost:3000.` }); return false; }
      const { history, index } = get();
      if (history[index] !== url) set({ history: [...history.slice(0, index + 1), url], index: index + 1 });
      void load(url);
      return true;
    },
    back() { const { index, history } = get(); if (index > 0) { set({ index: index - 1 }); void load(history[index - 1]); } },
    forward() { const { index, history } = get(); if (index < history.length - 1) { set({ index: index + 1 }); void load(history[index + 1]); } },
    reload() { const u = get().current(); if (u) void load(u); },
    showAnyway() { set({ forced: true, phase: "ready" }); },
  };
});
