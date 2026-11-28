import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../services/api";
import { useApp } from "../stores/app";
import { useBrowser } from "../features/tools/browser/browserStore";
import { isOwnOrigin, isWebUrl, normalizeUrl, splitUrls } from "../features/tools/browser/url";
import type { WebProbe } from "../services/types";

describe("isWebUrl", () => {
  it("accepts http and https addresses with a host", () => {
    for (const u of ["http://localhost:3000", "https://example.com/a?b=c", "http://127.0.0.1:8000/x", "http://[::1]:80/"]) expect(isWebUrl(u)).toBe(true);
  });
  it("refuses every other scheme and things that are not addresses", () => {
    for (const u of ["javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd", "ftp://x.org", "mailto:a@b.c", "example.com", "http://", ""]) expect(isWebUrl(u)).toBe(false);
  });
});

describe("normalizeUrl (what was typed in the address bar)", () => {
  it("keeps full addresses and tidies them", () => {
    expect(normalizeUrl("https://example.com/a b".replace(" ", "%20"))).toBe("https://example.com/a%20b");
    expect(normalizeUrl("  http://localhost:5173  ")).toBe("http://localhost:5173/");
  });
  it("treats host:port, :port and localhost as local services (http)", () => {
    expect(normalizeUrl("localhost:3000")).toBe("http://localhost:3000/");
    expect(normalizeUrl("127.0.0.1:8000/api")).toBe("http://127.0.0.1:8000/api");
    expect(normalizeUrl(":5173")).toBe("http://localhost:5173/");
    expect(normalizeUrl("localhost")).toBe("http://localhost/");
    expect(normalizeUrl("[::1]:8080")).toBe("http://[::1]:8080/");
  });
  it("treats a bare domain as https", () => {
    expect(normalizeUrl("example.com")).toBe("https://example.com/");
    expect(normalizeUrl("docs.example.co.uk/guide?x=1")).toBe("https://docs.example.co.uk/guide?x=1");
  });
  it("refuses what is not a web address", () => {
    for (const t of ["", "   ", "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "hello world", "just words", "ftp://x.org", "http://"]) expect(normalizeUrl(t)).toBeNull();
  });
});

describe("isOwnOrigin", () => {
  it("recognises the app's own origin so it is not framed inside itself", () => {
    expect(isOwnOrigin("http://localhost:1420/x", "http://localhost:1420")).toBe(true);
    expect(isOwnOrigin("http://localhost:3000/x", "http://localhost:1420")).toBe(false);
    expect(isOwnOrigin("not a url", "http://localhost:1420")).toBe(false);
  });
});

describe("splitUrls (addresses inside command output and text)", () => {
  const urls = (t: string) => splitUrls(t).filter((p) => p.url).map((p) => p.url);
  it("finds the addresses a dev server prints", () => {
    expect(urls("  ➜  Local:   http://localhost:5173/\n  ➜  Network: http://192.168.1.4:5173/")).toEqual(["http://localhost:5173/", "http://192.168.1.4:5173/"]);
  });
  it("leaves the punctuation of a sentence out of the address", () => {
    expect(urls("Open http://localhost:3000, then https://example.com/a.")).toEqual(["http://localhost:3000", "https://example.com/a"]);
    expect(urls("(see https://example.com/x)")).toEqual(["https://example.com/x"]);
    expect(urls("https://en.wikipedia.org/wiki/Foo_(bar) is long")).toEqual(["https://en.wikipedia.org/wiki/Foo_(bar)"]);
  });
  it("keeps the text between addresses, in order, and loses nothing", () => {
    const text = "a http://x.org/1 b https://y.org/2 c";
    expect(splitUrls(text).map((p) => p.text).join("")).toBe(text);
    expect(splitUrls("no links here")).toEqual([{ text: "no links here" }]);
    expect(splitUrls("")).toEqual([{ text: "" }]);
  });
  it("does not make links out of other schemes", () => {
    expect(urls("javascript:alert(1) file:///etc/passwd ftp://x.org")).toEqual([]);
  });
});

describe("the Browser tool's state", () => {
  const ok = (over: Partial<Extract<WebProbe, { ok: true }>> = {}): WebProbe => ({ ok: true, url: "u", final_url: "u", status: 200, title: "T", content_type: "text/html", frameable: true, blocked_by: null, ...over });
  beforeEach(() => { useBrowser.setState({ history: [], index: -1, phase: "idle", info: null, error: null, forced: false, nonce: 0 }); useApp.setState({ rightTab: "files" }); });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it("opening an address shows the tool on the right, checks it, and is ready when it allows framing", async () => {
    const probe = vi.spyOn(api, "browserProbe").mockResolvedValue(ok({ title: "Dev" }));
    expect(useBrowser.getState().open("localhost:3000")).toBe(true);
    expect(useApp.getState().rightTab).toBe("browser");
    expect(useBrowser.getState().phase).toBe("checking");
    await vi.waitFor(() => expect(useBrowser.getState().phase).toBe("ready"));
    expect(probe).toHaveBeenCalledWith("http://localhost:3000/");
    expect(useBrowser.getState().info?.title).toBe("Dev");
    expect(useBrowser.getState().current()).toBe("http://localhost:3000/");
  });

  it("says why a page that refuses framing is not shown, and can show it anyway", async () => {
    vi.spyOn(api, "browserProbe").mockResolvedValue(ok({ frameable: false, blocked_by: "X-Frame-Options: DENY" }));
    useBrowser.getState().open("https://example.com");
    await vi.waitFor(() => expect(useBrowser.getState().phase).toBe("blocked"));
    useBrowser.getState().showAnyway();
    expect(useBrowser.getState()).toMatchObject({ phase: "ready", forced: true });
  });

  it("reports an address nothing answers at, and refuses what is not an address without asking the backend", async () => {
    const probe = vi.spyOn(api, "browserProbe").mockResolvedValue({ ok: false, kind: "unreachable", error: "Nothing answered at localhost:1." });
    useBrowser.getState().open("localhost:1");
    await vi.waitFor(() => expect(useBrowser.getState().phase).toBe("error"));
    expect(useBrowser.getState().error).toMatch(/Nothing answered/);
    probe.mockClear();
    expect(useBrowser.getState().open("javascript:alert(1)")).toBe(false);
    expect(useBrowser.getState()).toMatchObject({ phase: "error" });
    expect(useBrowser.getState().error).toMatch(/not a web address/);
    expect(probe).not.toHaveBeenCalled();
  });

  it("goes back and forward through the addresses opened, and does not repeat the same address", async () => {
    vi.spyOn(api, "browserProbe").mockResolvedValue(ok());
    const b = useBrowser.getState();
    b.open("http://a.test/"); b.open("http://b.test/"); b.open("http://b.test/"); b.open("http://c.test/");
    expect(useBrowser.getState().history).toEqual(["http://a.test/", "http://b.test/", "http://c.test/"]);
    useBrowser.getState().back();
    expect(useBrowser.getState().current()).toBe("http://b.test/");
    useBrowser.getState().back(); useBrowser.getState().back();                            // (the first page is the end)
    expect(useBrowser.getState().current()).toBe("http://a.test/");
    useBrowser.getState().forward();
    expect(useBrowser.getState().current()).toBe("http://b.test/");
    useBrowser.getState().open("http://d.test/");                                          // a new address drops what was forward
    expect(useBrowser.getState().history).toEqual(["http://a.test/", "http://b.test/", "http://d.test/"]);
    await vi.waitFor(() => expect(useBrowser.getState().phase).toBe("ready"));
  });

  it("refuses the app's own address, and ignores the answer of an older request", async () => {
    vi.stubGlobal("window", { location: { origin: "http://localhost:1420" } });
    vi.spyOn(api, "browserProbe").mockResolvedValue(ok());
    useBrowser.getState().open("http://localhost:1420/");
    await vi.waitFor(() => expect(useBrowser.getState().phase).toBe("error"));
    expect(useBrowser.getState().error).toMatch(/Zeus-Agent itself/);

    let slow!: (p: WebProbe) => void;
    const probe = vi.spyOn(api, "browserProbe").mockImplementationOnce(() => new Promise((r) => { slow = r; })).mockResolvedValueOnce(ok({ title: "Newer" }));
    useBrowser.getState().open("http://old.test/");
    useBrowser.getState().open("http://new.test/");
    await vi.waitFor(() => expect(useBrowser.getState().info?.title).toBe("Newer"));
    slow(ok({ title: "Older" }));
    await Promise.resolve();
    expect(useBrowser.getState().info?.title).toBe("Newer");
    expect(probe).toHaveBeenCalledTimes(2);
  });
});
