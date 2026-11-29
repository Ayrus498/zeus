/** Web addresses for the Browser tool: what the user typed -> an address, and which parts of a text are addresses. Pure, so it is tested without a browser. */

const SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const HOSTPORT = /^(?:localhost|\d{1,3}(?:\.\d{1,3}){3}|\[[0-9a-f:]+\])(?::\d+)?(?:[/?#].*)?$/i;           // localhost:3000, 127.0.0.1:8000/x, [::1]:80
const PORT_ONLY = /^:\d{2,5}(?:[/?#].*)?$/;                                                                  // :3000
const DOMAIN = /^(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#].*)?$/i;                                          // example.com/path

/** Only http(s) addresses with a host are shown in the tool (never javascript:, data:, file: ...). */
export function isWebUrl(s: string): boolean {
  try { const u = new URL(s); return (u.protocol === "http:" || u.protocol === "https:") && !!u.hostname; } catch { return false; }
}

/** What was typed in the address bar -> an address, or null when it is not one. "localhost:3000" and ":5173" are local services (http), "example.com" is https. */
export function normalizeUrl(input: string): string | null {
  const t = input.trim();
  if (!t || /\s/.test(t)) return null;
  if (SCHEME.test(t) && !HOSTPORT.test(t)) return isWebUrl(t) ? new URL(t).href : null;                   // "localhost:3000" looks like a scheme but is not one
  if (PORT_ONLY.test(t)) return normalizeUrl("http://localhost" + t);
  if (HOSTPORT.test(t)) return isWebUrl("http://" + t) ? new URL("http://" + t).href : null;
  if (DOMAIN.test(t)) return isWebUrl("https://" + t) ? new URL("https://" + t).href : null;
  return null;
}

/** The tool cannot show Zeus-Agent inside itself (a page of the app's own origin would not be sandboxed from it). */
export function isOwnOrigin(url: string, origin: string): boolean {
  try { return new URL(url).origin === origin; } catch { return false; }
}

export interface Piece { text: string; url?: string }
const URL_IN_TEXT = /https?:\/\/[^\s<>"'`]+/gi;

/** Split a text into plain pieces and http(s) addresses. A trailing . , ; : ! ? or an unmatched ) ] is punctuation of the sentence, not part of the address. */
export function splitUrls(text: string): Piece[] {
  const out: Piece[] = [];
  let last = 0;
  for (const m of text.matchAll(URL_IN_TEXT)) {
    let u = m[0];
    for (;;) {
      const c = u[u.length - 1];
      if (/[.,;:!?]/.test(c) || (c === ")" && (u.match(/\(/g) ?? []).length < (u.match(/\)/g) ?? []).length) || (c === "]" && (u.match(/\[/g) ?? []).length < (u.match(/\]/g) ?? []).length)) u = u.slice(0, -1);
      else break;
    }
    if (!isWebUrl(u)) continue;
    const at = m.index ?? 0;
    if (at > last) out.push({ text: text.slice(last, at) });
    out.push({ text: u, url: u });
    last = at + u.length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out.length ? out : [{ text }];
}

/** Pages the Browser tool can show straight from a project's files. */
export const isBrowsable = (path: string): boolean => /\.(?:html?|xhtml|svg)$/i.test(path);

/** The address, on the local backend, that serves a conversation's project file (relative path) to the Browser tool. */
export const servedUrl = (api: string, sessionId: number, path: string): string =>
  `${api}/api/sessions/${sessionId}/serve/${path.replace(/^\.?\//, "").split("/").map(encodeURIComponent).join("/")}`;

/** A path as the project knows it: absolute paths inside the project become relative; null when it is somewhere else. */
export function projectRelative(path: string, root: string | undefined): string | null {
  if (!path.startsWith("/")) return path.replace(/^\.\//, "") || null;
  const r = (root ?? "").replace(/\/+$/, "");
  return r && path.startsWith(r + "/") ? path.slice(r.length + 1) : null;
}

const LISTENING = /\b(?:local|running|listening|started|ready|available|server)\b/i;
const SERVICE_URL = /https?:\/\/(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\]):(\d{2,5})(?:\/[^\s"'<>)\]]*)?/i;
const SERVING_HTTP = /Serving HTTP on \S+ port (\d{2,5})/i;                                       // python -m http.server

/** The address of a web service a command says it started (a dev server, `python -m http.server`, Flask...), or null. 0.0.0.0 and :: become localhost, and the
 *  addresses in `skip` (Zeus-Agent's own backend and page) are never returned. Only lines that talk about listening or running count: a URL in some log is not a service. */
export function serviceUrl(output: string, skip: string[] = []): string | null {
  for (const line of output.split("\n")) {
    const m = SERVICE_URL.exec(line);
    let url: string | null = null;
    if (m && LISTENING.test(line)) url = m[0].replace(/^(https?:\/\/)(?:0\.0\.0\.0|\[::1?\])/i, "$1localhost");
    else { const h = SERVING_HTTP.exec(line); if (h) url = `http://localhost:${h[1]}/`; }
    if (!url) continue;
    const origin = (() => { try { return new URL(url).origin; } catch { return ""; } })();
    if (origin && !skip.includes(origin)) return url;
  }
  return null;
}
