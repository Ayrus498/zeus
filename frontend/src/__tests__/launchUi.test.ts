import { describe, expect, it } from "vitest";
import { canLaunch, KIND_LABEL, launched, LAUNCH_VERB, toPort } from "../features/orchestrator/launchUi";
import type { LaunchPlan } from "../services/types";

const plan = (o: Partial<LaunchPlan> = {}): LaunchPlan => ({ kind: "web", command: "npm start", port: 3000, url: "http://localhost:3000/", why: "express", ...o });

describe("Launch", () => {
  it("says what each kind of project does", () => {
    expect(LAUNCH_VERB.web).toMatch(/browser/);
    expect(LAUNCH_VERB.terminal).toMatch(/terminal/);
    expect(KIND_LABEL).toEqual({ web: "Web server", static: "Web page", terminal: "Terminal program", desktop: "Window program", unknown: "Not known yet" });
  });
  it("reports what happened", () => {
    expect(launched({ ok: true, kind: "web", url: "http://localhost:3000/" })).toBe("Started the server and opened http://localhost:3000/ in your browser.");
    expect(launched({ ok: true, kind: "web", url: "http://localhost:3000/", already: true })).toMatch(/already running/);
    expect(launched({ ok: true, kind: "static", opened: "/p/index.html" })).toBe("Opened the page in your browser.");
    expect(launched({ ok: true, kind: "terminal", terminal: "gnome-terminal", command: "python3 main.py" })).toBe("Running in gnome-terminal: python3 main.py");
    expect(launched({ ok: true, kind: "desktop", command: "python3 gui.py" })).toBe("Started: python3 gui.py");
  });
  it("launches only when every stage is approved and something is known to run", () => {
    expect(canLaunch(plan(), true)).toBe(true);
    expect(canLaunch(plan(), false)).toBe(false);
    expect(canLaunch(plan({ kind: "unknown" }), true)).toBe(false);
  });
  it("reads a port field", () => {
    expect(toPort(" 8080 ")).toBe(8080);
    for (const bad of ["", "abc", "0", "70000", "80.5"]) expect(toPort(bad)).toBeNull();
  });
  it("says why when the project's own page was opened instead of the server", () => {
    expect(launched({ ok: true, kind: "web", url: "http://localhost:3000/", note: "The server only answers with data there, so the page was opened." })).toContain("only answers with data");
  });
});
