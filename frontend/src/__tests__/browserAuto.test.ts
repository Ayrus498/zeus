import { describe, expect, it } from "vitest";
import { isBrowsable, projectRelative, serviceUrl, servedUrl } from "../features/tools/browser/url";
import { buildMenu, dirOf, join, type FileActions } from "../features/file-explorer/fileMenu";
import type { MenuItem } from "../components/ui/contextmenu";

describe("serviceUrl (a command says a web service started)", () => {
  it("finds the address of common dev servers", () => {
    expect(serviceUrl("  ➜  Local:   http://localhost:5173/\n  ➜  Network: use --host")).toBe("http://localhost:5173/");
    expect(serviceUrl(" * Running on http://127.0.0.1:5000\nPress CTRL+C to quit")).toBe("http://127.0.0.1:5000");
    expect(serviceUrl("Server listening on http://localhost:3000")).toBe("http://localhost:3000");
    expect(serviceUrl("Serving HTTP on 0.0.0.0 port 8000 (http://0.0.0.0:8000/) ...")).toBe("http://localhost:8000/");
    expect(serviceUrl("INFO:     Uvicorn running on http://0.0.0.0:8001 (Press CTRL+C to quit)")).toBe("http://localhost:8001");
    expect(serviceUrl("ready - started server on http://[::]:3001")).toBe("http://localhost:3001");
  });
  it("ignores URLs that are not a service starting, and Zeus-Agent's own addresses", () => {
    expect(serviceUrl("curl http://localhost:3000/api returned 200")).toBeNull();
    expect(serviceUrl("echo serving at http://127.0.0.1:9999/api")).toBeNull();
    expect(serviceUrl("visit https://example.com for docs")).toBeNull();
    expect(serviceUrl("Running on http://127.0.0.1:8765", ["http://127.0.0.1:8765"])).toBeNull();
    expect(serviceUrl("Running on http://127.0.0.1:8765\nRunning on http://127.0.0.1:5000", ["http://127.0.0.1:8765"])).toBe("http://127.0.0.1:5000");
  });
});

describe("pages from the project", () => {
  it("knows which files a browser can show", () => {
    for (const f of ["a.html", "dir/b.HTM", "c.xhtml", "logo.svg"]) expect(isBrowsable(f)).toBe(true);
    for (const f of ["a.py", "index.html.bak", "readme.md", "htm"]) expect(isBrowsable(f)).toBe(false);
  });
  it("makes the address that serves a file of the conversation", () => {
    expect(servedUrl("http://127.0.0.1:8765", 4, "site/my page.html")).toBe("http://127.0.0.1:8765/api/sessions/4/serve/site/my%20page.html");
    expect(servedUrl("http://x", 1, "./index.html")).toBe("http://x/api/sessions/1/serve/index.html");
  });
  it("turns a path the agent used into one inside the project", () => {
    expect(projectRelative("index.html", "/home/me/app")).toBe("index.html");
    expect(projectRelative("./web/a.html", "/home/me/app")).toBe("web/a.html");
    expect(projectRelative("/home/me/app/web/a.html", "/home/me/app")).toBe("web/a.html");
    expect(projectRelative("/etc/passwd", "/home/me/app")).toBeNull();
    expect(projectRelative("/home/me/app2/a.html", "/home/me/app")).toBeNull();
  });
});

describe("file menu", () => {
  const calls: string[] = [];
  const act = new Proxy({}, { get: (_t, k: string) => (...a: unknown[]) => calls.push(`${k}:${a.map((x) => (typeof x === "object" ? (x as { path: string }).path : x)).join(",")}`) }) as FileActions;
  const state = { root: "/home/me/app/", apps: [{ id: "firefox.desktop", name: "Firefox" }], loading: false, readOnly: false };
  const labels = (items: ReturnType<typeof buildMenu>) => items.filter((i): i is MenuItem => i !== "separator").map((i) => i.label);
  const file = { name: "a.html", path: "web/a.html", is_dir: false, symlink: false };
  const dir = { name: "web", path: "web", is_dir: true, symlink: false };

  it("offers open, open in browser, explorer, open with, copy, rename and delete for a web page", () => {
    expect(labels(buildMenu(file, act, state))).toEqual(["Open", "Open in browser", "Open in file explorer", "Open with", "Copy path", "Copy relative path", "Rename…", "Delete"]);
  });
  it("leaves out open in browser for other files, and has new file/folder for a folder", () => {
    expect(labels(buildMenu({ ...file, name: "a.py", path: "a.py" }, act, state))).not.toContain("Open in browser");
    expect(labels(buildMenu(dir, act, state))).toEqual(["Open in file explorer", "New file…", "New folder…", "Copy path", "Copy relative path", "Rename…", "Delete"]);
  });
  it("has a menu for the empty area of the tree", () => {
    expect(labels(buildMenu(null, act, state))).toEqual(["New file…", "New folder…", "Open project folder in file explorer", "Copy project path", "Refresh"]);
  });
  it("lists the applications under Open with and disables changes in a read-only project", () => {
    const w = buildMenu(file, act, state).find((i) => i !== "separator" && i.label === "Open with") as MenuItem;
    expect(w.children?.map((c) => c.label)).toEqual(["Default application", "Firefox"]);
    const ro = buildMenu(file, act, { ...state, readOnly: true }).filter((i): i is MenuItem => i !== "separator");
    expect(ro.find((i) => i.label === "Delete")?.disabled).toBe(true);
    expect(ro.find((i) => i.label === "Rename…")?.disabled).toBe(true);
    expect(ro.find((i) => i.label === "Open in file explorer")?.disabled).toBeFalsy();
  });
  it("copies the absolute and the relative path and creates files next to a file", () => {
    calls.length = 0;
    const items = buildMenu(file, act, state).filter((i): i is MenuItem => i !== "separator");
    items.find((i) => i.label === "Copy path")?.onSelect?.();
    items.find((i) => i.label === "Copy relative path")?.onSelect?.();
    expect(calls).toEqual(["copy:/home/me/app/web/a.html", "copy:web/a.html"]);
    expect(dirOf("web/a.html")).toBe("web"); expect(dirOf("a.html")).toBe(""); expect(join("", "x")).toBe("x"); expect(join("web", "x")).toBe("web/x");
  });
});
