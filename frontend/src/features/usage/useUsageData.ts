import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import type { UsageSessionData, UsageSessions } from "../../services/types";

export const POLL_MS = 2000;

/** The data of the Token usage window: the list of conversations and the chosen one's calls, refreshed every couple of seconds while `live`.
 *  It cannot hang the window: one request at a time (the next poll is scheduled after the last answer, never on a timer that piles up), nothing is polled while the window is hidden,
 *  and an answer of "unchanged" (the version the window already has) costs no re-render. */
export function useUsageData(selected: number | null, live: boolean, enabled = true) {
  const [list, setList] = useState<UsageSessions | null>(null);
  const [detail, setDetail] = useState<UsageSessionData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const versions = useRef<{ list?: string; detail?: string; id?: number | null }>({});
  const kick = useRef<() => void>(() => undefined);

  useEffect(() => {
    if (!enabled) return;                                                                 // an imported file is on screen: nothing to poll
    let stop = false, timer: ReturnType<typeof setTimeout> | undefined, running = false;
    if (versions.current.id !== selected) { versions.current = { list: versions.current.list, id: selected }; setDetail(null); }   // another conversation: its data is not ready yet
    const pull = async () => {
      if (running || stop) return;
      running = true;
      try {
        const l = await api.usageSessions(versions.current.list);
        if (stop) return;
        if (!("unchanged" in l)) { versions.current.list = l.version; setList(l); }
        if (selected != null) {
          const d = await api.usageSession(selected, versions.current.detail);
          if (stop) return;
          if (!("unchanged" in d)) { versions.current.detail = d.version; setDetail(d); }
        }
        setError(null); setUpdatedAt(Date.now());
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : String(e));
      } finally { running = false; if (!stop) setLoading(false); }
    };
    const loop = async () => {
      if (stop) return;
      if (!document.hidden) await pull();
      if (!stop && live) timer = setTimeout(() => void loop(), POLL_MS);
    };
    kick.current = () => { if (timer) clearTimeout(timer); versions.current = { id: selected }; void loop(); };       // a manual refresh asks for everything again
    const visible = () => { if (!document.hidden) { if (timer) clearTimeout(timer); void loop(); } };               // back on screen: catch up at once
    document.addEventListener("visibilitychange", visible);
    void loop();
    return () => { stop = true; if (timer) clearTimeout(timer); document.removeEventListener("visibilitychange", visible); };
  }, [selected, live, enabled]);

  const refresh = useCallback(() => kick.current(), []);
  return { list, detail, error, updatedAt, loading, refresh };
}
