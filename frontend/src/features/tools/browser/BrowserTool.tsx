import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, ExternalLink, Globe, Loader2, RotateCw, TriangleAlert } from "lucide-react";
import { api } from "../../../services/api";
import { useApp } from "../../../stores/app";
import { useBrowser } from "./browserStore";

const iconBtn = "grid h-7 w-7 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent";

/** A small browser in the right pane: open a web page or a web service (a dev server the agent started, an API, documentation) without leaving Zeus-Agent. */
export function BrowserTool() {
  const { history, index, phase, info, error, forced, nonce, open, back, forward, reload, showAnyway, auto, setAuto } = useBrowser();
  const toast = useApp((s) => s.toast);
  const url = history[index] ?? "";
  const [typed, setTyped] = useState(url);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => setTyped(url), [url]);
  useEffect(() => setLoaded(false), [nonce, url]);
  const external = (u: string) => api.browserOpenExternal(u).catch((e) => toast(`Could not open your browser: ${e instanceof Error ? e.message : e}`, "error"));
  const showFrame = !!url && phase === "ready";
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="browser-tool" data-phase={phase}>
      <form className="flex items-center gap-1 border-b border-border px-2 py-1.5" onSubmit={(e) => { e.preventDefault(); open(typed); }}>
        <button type="button" className={iconBtn} aria-label="Back" title="Back" disabled={index <= 0} onClick={back}><ArrowLeft size={14} /></button>
        <button type="button" className={iconBtn} aria-label="Forward" title="Forward" disabled={index >= history.length - 1} onClick={forward}><ArrowRight size={14} /></button>
        <button type="button" className={iconBtn} aria-label="Reload" title="Reload" disabled={!url} onClick={reload}><RotateCw size={13} className={phase === "checking" ? "animate-spin" : ""} /></button>
        <input value={typed} onChange={(e) => setTyped(e.target.value)} onFocus={(e) => e.currentTarget.select()} aria-label="Address" data-testid="browser-address" spellCheck={false}
          placeholder="Web address, e.g. localhost:3000 or https://example.com"
          className="h-7 min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 font-mono text-xs outline-none focus:border-accent" />
        <button type="button" className={`${iconBtn} w-auto px-1.5 text-[10px] font-medium ${auto ? "text-accent" : ""}`} aria-pressed={auto} data-testid="browser-auto" onClick={() => setAuto(!auto)}
          title={auto ? "Pages the agent writes and web services it starts open here automatically. Click to turn off" : "Automatic opening is off. Click to open pages and web services here as they appear"}>Auto</button>
        <button type="button" className={iconBtn} aria-label="Open in your browser" title="Open in your own browser" disabled={!url} onClick={() => void external(url)}><ExternalLink size={13} /></button>
      </form>

      {url && (phase === "checking" || (phase === "ready" && !loaded)) && <div className="flex items-center gap-2 border-b border-border px-3 py-1 text-[11px] text-muted" role="status"><Loader2 size={11} className="animate-spin text-accent" />{phase === "checking" ? "Checking the address…" : "Loading…"}</div>}
      {info && phase === "ready" && loaded && <div className="truncate border-b border-border px-3 py-1 text-[11px] text-muted" data-testid="browser-title" title={info.final_url}>{info.title ?? info.final_url}{info.status >= 400 ? ` · the server answered ${info.status}` : ""}</div>}

      <div className="relative min-h-0 flex-1">
        {phase === "idle" && !url && (
          <div className="grid h-full place-items-center p-6 text-center" data-testid="browser-empty">
            <div className="max-w-xs text-xs text-muted"><Globe size={28} className="mx-auto mb-2 text-accent" />
              <div className="mb-1 text-sm font-medium text-foreground">Browser</div>
              Open a web page or a web service here. Type an address above, or click a link in the chat or in command output, for example the <span className="font-mono">http://localhost:5173</span> a dev server prints.</div>
          </div>)}
        {phase === "error" && (
          <div className="p-4 text-xs" data-testid="browser-error" role="alert">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-danger"><TriangleAlert size={13} />Cannot open this address</div>
            <p className="text-muted">{error}</p>
            {url && <button type="button" className="mt-2 cursor-pointer text-accent hover:underline" onClick={reload}>Try again</button>}
          </div>)}
        {phase === "blocked" && info && (
          <div className="p-4 text-xs" data-testid="browser-blocked">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-warn"><TriangleAlert size={13} />{info.title ?? new URL(info.final_url).host} does not allow being shown here</div>
            <p className="text-muted">The site asks browsers not to embed it ({info.blocked_by}). Open it in your own browser instead.</p>
            <div className="mt-3 flex gap-3">
              <button type="button" className="cursor-pointer rounded-md bg-accent px-3 py-1.5 text-accent-foreground hover:bg-accent/90" onClick={() => void external(info.final_url)} data-testid="browser-open-external">Open in your browser</button>
              <button type="button" className="cursor-pointer text-muted hover:text-foreground hover:underline" onClick={showAnyway} data-testid="browser-show-anyway">Show anyway</button>
            </div>
          </div>)}
        {(showFrame || forced) && url && (
          <iframe key={`${nonce}:${url}`} title={info?.title ?? url} src={url} data-testid="browser-frame" onLoad={() => setLoaded(true)}
            sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-modals allow-downloads" referrerPolicy="no-referrer"
            className="h-full w-full border-0 bg-white" />)}
      </div>
    </div>
  );
}
