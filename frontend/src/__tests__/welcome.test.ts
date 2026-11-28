import { describe, expect, it } from "vitest";
import { tidyPath } from "../features/welcome/WelcomeScreen";
import { ollamaUnavailable, SETUP_URL } from "../features/welcome/NewChatDialog";
import type { OllamaStatus } from "../services/types";

describe("tidyPath", () => {
  it("shortens paths under the home folder", () => expect(tidyPath("/home/me/code/app", "/home/me")).toBe("~/code/app"));
  it("leaves other paths and a missing home alone", () => {
    expect(tidyPath("/srv/app", "/home/me")).toBe("/srv/app");
    expect(tidyPath("/home/me/app")).toBe("/home/me/app");
    expect(tidyPath("/home/meow/app", "/home/me")).toBe("/home/meow/app");
  });
});

const status = (connected: boolean) => ({ connected, endpoint: "http://localhost:11434" } as OllamaStatus);

describe("ollamaUnavailable (the New chat setup notice)", () => {
  it("says nothing while Ollama's status is still loading", () => expect(ollamaUnavailable(null)).toBe(false));
  it("is true only when Ollama is not reachable", () => {
    expect(ollamaUnavailable(status(false))).toBe(true);
    expect(ollamaUnavailable(status(true))).toBe(false);
  });
  it("points at the Zeus-Agent website, which the backend allows to be opened", () => expect(SETUP_URL).toBe("https://zeus-agent.web.app/"));
});
