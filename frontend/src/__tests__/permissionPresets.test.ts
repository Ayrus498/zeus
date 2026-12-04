import { describe, expect, it } from "vitest";
import { needsConfirm, PRESETS, presetOf } from "../features/orchestrator/permissionPresets";

const preset = (id: string) => PRESETS.find((p) => p.id === id)!;

describe("permission presets", () => {
  it("offers the levels from asking for everything to allowing everything", () => {
    expect(PRESETS.map((p) => p.id)).toEqual(["ask_all", "read_only", "files", "files_commands", "everything", "custom"]);
  });
  it("file read and write only allows files: commands, deleting, installs and git still ask", () => {
    const p = preset("files").policy!;
    expect(p).toMatchObject({ read: "allow", create_file: "allow", edit_file: "allow", run_command: "ask", delete_file: "ask", install_packages: "ask", git_commit: "ask", git_push: "ask" });
  });
  it("files and commands is the trusted mode", () => {
    expect(preset("files_commands").mode).toBe("trusted");
  });
  it("everything allows every operation", () => {
    expect(Object.values(preset("everything").policy!).every((v) => v === "allow")).toBe(true);
  });
  it("recognises the current permissions", () => {
    expect(presetOf("approval", {})).toBe("ask_all");
    expect(presetOf("read_only", {})).toBe("read_only");
    expect(presetOf("trusted", {})).toBe("files_commands");
    expect(presetOf("custom", preset("files").policy!)).toBe("files");
    expect(presetOf("custom", preset("everything").policy!)).toBe("everything");
    expect(presetOf("custom", { ...preset("files").policy!, run_command: "deny" })).toBe("custom");
  });
  it("asks for a second look only before allowing everything", () => {
    expect(PRESETS.filter((p) => needsConfirm(p.id)).map((p) => p.id)).toEqual(["everything"]);
  });
});
