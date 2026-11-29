# Tools

Panels that live in the tabs of the right pane, next to Files, Changes, Terminal and Usage. Each tool has its own folder; `registry.ts` lists them.

| Tool | Folder | What it does |
|---|---|---|
| Browser | `browser/` | Shows a web page or a web service (a dev server the agent started, an API, documentation) inside Zeus-Agent. |

## Browser

* **Opening an address.** Click a link in a chat answer or in command/terminal output, or type an address in the tool's address bar (`localhost:3000`, `:5173`, `example.com`, `https://…`).
  Ctrl/⌘-click (or middle click) opens the system browser instead.
* **Before showing it** the backend looks at the address (`GET /api/browser/probe`, `backend/app/system/web.py`): does it answer, what is the page called, does it allow being framed.
  A page that sends `X-Frame-Options` / `frame-ancestors` cannot be embedded: the tool says so and offers "Open in your browser" (`POST /api/browser/open-external`) or "Show anyway".
  Both endpoints answer only to the app itself (`backend/app/api/guards.py`), because they make this computer fetch an address.
* **Safety.** Only `http(s)` addresses. The page runs in a sandboxed `<iframe>` (no access to Zeus-Agent), and Zeus-Agent's own address is refused (a page of the same origin would not be sandboxed).
  The desktop app's content-security policy allows frames in `src-tauri/tauri.conf.json` (`frame-src http: https:`).
* **Automatic opening.** An HTML page the agent writes (`create_file` / `edit_file` of `.html`, `.htm`, `.xhtml`, `.svg`) and a web service a command starts (output such as `Local: http://localhost:5173/`,
  `Running on http://127.0.0.1:5000`, `Serving HTTP on 0.0.0.0 port 8000`) open here by themselves; the **Auto** button in the tool turns it off. Project files are served by
  `GET /api/sessions/{id}/serve/{path}` (`backend/app/api/routes/files.py`) with a sandbox header. In the file tree, HTML files have an open-in-browser button at the right of the row and in the right-click menu.
* **State** is in `browser/browserStore.ts` (history, back/forward, reload). `browser/url.ts` has the pure helpers (tested in `src/__tests__/browser.test.ts`).
