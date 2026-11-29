import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../services/api";
import { useApp } from "../stores/app";
import { filesNote, folderLabel } from "../features/chat/FolderPicker";
import type { Project, Session, SessionWorkspace } from "../services/types";

const chat = (over: Partial<SessionWorkspace> = {}): SessionWorkspace => ({ folder: false, name: null, path: "/home/me/.local/share/zeus/workspace/chat-3/src", exists: false, project_id: null, ...over });
const inFolder: SessionWorkspace = { folder: true, name: "myapp", path: "/home/me/myapp", exists: true, project_id: 7 };

describe("folderLabel (the name on the folder button)", () => {
  it("names the folder a conversation works in", () => expect(folderLabel(inFolder)).toBe("myapp"));
  it("says No folder for a chat that saves its files in a folder of its own", () => expect(folderLabel(chat())).toBe("No folder"));
  it("has a neutral label while it is not known yet", () => expect(folderLabel(null)).toBe("Folder"));
});

describe("filesNote (where the files of a chat are)", () => {
  it("says a folder is made when files are needed, until it exists", () => expect(filesNote(chat())).toMatch(/made when files are needed/));
  it("names the folder once it exists, shortened under the home folder", () => {
    expect(filesNote(chat({ exists: true }), "/home/me")).toBe("files are in ~/.local/share/zeus/workspace/chat-3/src");
    expect(filesNote(chat({ exists: true }))).toBe("files are in /home/me/.local/share/zeus/workspace/chat-3/src");
  });
  it("says nothing for a conversation in a folder, or before it is known", () => {
    expect(filesNote(inFolder)).toBeNull();
    expect(filesNote(null)).toBeNull();
  });
});

describe("setSessionFolder (the folder button)", () => {
  const sess = { id: 5, project_id: 1, title: "t", model: "m" } as unknown as Session;
  beforeEach(() => useApp.setState({ session: sess, running: false, timeline: [], workspace: null }));
  afterEach(() => vi.restoreAllMocks());

  it("moves the conversation, opens it in its new folder and says so", async () => {
    const proj = { id: 2, name: "myapp", path: "/home/me/myapp", scratch: false } as unknown as Project;
    const move = vi.spyOn(api, "moveSession").mockResolvedValue({ project: proj, session: { ...sess, project_id: 2 } });
    const open = vi.spyOn(useApp.getState(), "openConversation").mockResolvedValue();
    useApp.setState({ openConversation: open });
    await useApp.getState().setSessionFolder({ project_id: 2 });
    expect(move).toHaveBeenCalledWith(5, { project_id: 2 });
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ id: 5, project_id: 2 }));
    expect(JSON.stringify(useApp.getState().timeline)).toMatch(/now works in myapp \(\/home\/me\/myapp\)/);
  });

  it("says what 'No folder' means", async () => {
    vi.spyOn(api, "moveSession").mockResolvedValue({ project: { id: 1, name: "No folder yet", path: "/x", scratch: true } as unknown as Project, session: sess });
    useApp.setState({ openConversation: vi.fn().mockResolvedValue(undefined) });
    await useApp.getState().setSessionFolder({});
    expect(JSON.stringify(useApp.getState().timeline)).toMatch(/has no folder now: its files are saved in a folder of its own/);
  });

  it("does not move a conversation that is answering", async () => {
    const move = vi.spyOn(api, "moveSession");
    useApp.setState({ running: true });
    await useApp.getState().setSessionFolder({ project_id: 2 });
    expect(move).not.toHaveBeenCalled();
    expect(JSON.stringify(useApp.getState().timeline)).toMatch(/wait for the answer/);
  });

  it("reports why a folder could not be used", async () => {
    vi.spyOn(api, "moveSession").mockRejectedValue(new Error("folder does not exist: /nope"));
    await useApp.getState().setSessionFolder({ path: "/nope" });
    expect(JSON.stringify(useApp.getState().timeline)).toMatch(/Could not change the folder: folder does not exist: \/nope/);
  });
});
