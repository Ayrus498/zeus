import { useApp } from "../../stores/app";
import { openUsageWindow } from "./openUsageWindow";

/** Open the Token usage window on the current conversation (the one entry point the buttons and `/tokens` share); a failure is shown as a message, never thrown. */
export async function showUsageWindow(): Promise<void> {
  try { await openUsageWindow(useApp.getState().session?.id ?? null); }
  catch (e) { useApp.getState().toast(`Could not open the Token usage window: ${e instanceof Error ? e.message : String(e)}`, "error"); }
}
