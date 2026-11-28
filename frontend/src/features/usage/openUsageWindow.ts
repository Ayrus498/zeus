/** Opens the Token usage window: a window of its own, so charts and polling never share a thread with the conversation. In the desktop app it is a second Tauri window
 *  (`usage`); in a browser it is a pop-up. If it is already open it is brought forward and told which conversation to show (over a BroadcastChannel). */
export const USAGE_CHANNEL = "zeus-usage";
const isTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
let popup: Window | null = null;

export const usageQuery = (sessionId?: number | null) => `?window=usage${sessionId ? `&session=${sessionId}` : ""}`;

export async function openUsageWindow(sessionId?: number | null): Promise<void> {
  const query = usageQuery(sessionId);
  const tell = () => { if (typeof BroadcastChannel === "undefined") return; const ch = new BroadcastChannel(USAGE_CHANNEL); ch.postMessage({ session: sessionId ?? null }); ch.close(); };
  if (isTauri()) {
    const { WebviewWindow } = await import("@tauri-apps/api/webviewWindow");
    const existing = await WebviewWindow.getByLabel("usage");
    if (existing) { tell(); await existing.show(); await existing.unminimize(); await existing.setFocus(); return; }
    const w = new WebviewWindow("usage", { url: `index.html${query}`, title: "Zeus-Agent · Token usage", width: 1100, height: 780, minWidth: 760, minHeight: 520, center: true });
    await new Promise<void>((resolve, reject) => { void w.once("tauri://created", () => resolve()); void w.once("tauri://error", (e) => reject(new Error(String((e as { payload?: unknown }).payload ?? "the window could not be created")))); });
    return;
  }
  if (popup && !popup.closed) { tell(); popup.focus(); return; }
  popup = window.open(`${window.location.pathname}${query}`, "zeus-usage", "popup=yes,width=1100,height=780");
  if (!popup) throw new Error("The browser blocked the window: allow pop-ups for this page and try again.");
}
