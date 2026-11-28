import { Fragment } from "react";
import { useBrowser } from "./browserStore";
import { splitUrls } from "./url";
import { api } from "../../../services/api";

/** Text in which every http(s) address is a link that opens in the Browser tool on the right (Ctrl/⌘-click: your own browser). Used for command output and the terminal. */
export function Linkify({ text }: { text: string }) {
  return <>{splitUrls(text).map((p, i) => (p.url ? <WebLink key={i} href={p.url}>{p.text}</WebLink> : <Fragment key={i}>{p.text}</Fragment>))}</>;
}

/** One web address as a link: a click shows it in the Browser tool; Ctrl/⌘-click or a middle click opens the system browser instead. */
export function WebLink({ href, children }: { href: string; children: React.ReactNode }) {
  const open = (e: React.MouseEvent) => {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey || e.button === 1) { void api.browserOpenExternal(href).catch(() => useBrowser.getState().open(href)); return; }
    useBrowser.getState().open(href);
  };
  return <a href={href} onClick={open} onAuxClick={(e) => e.button === 1 && open(e)} title={`Open ${href} in the Browser tool (Ctrl-click: your browser)`} className="cursor-pointer text-accent underline decoration-dotted underline-offset-2 hover:decoration-solid" data-testid="web-link">{children}</a>;
}
