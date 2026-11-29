/** The title of the window ("Zeus-Agent" by default). In the desktop app it is the native window title; in a browser it is the tab title. */
const isTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function setWindowTitle(title: string): Promise<void> {
  if (typeof document !== "undefined") document.title = title;
  if (!isTauri()) return;
  try { const { getCurrentWindow } = await import("@tauri-apps/api/window"); await getCurrentWindow().setTitle(title); } catch { /* the title is cosmetic */ }
}
