import { describe, expect, it } from "vitest";
import { draftFields, filterSkills, fromList, SCOPE_LABEL, skillPath, toList } from "../features/skills/skillsUi";
import type { KitItem } from "../services/types";

const sk = (o: Partial<KitItem>): KitItem => ({ kind: "skill", slug: "x", name: "X", description: "", scope: "user", model: null, tools: [], instructions: "1. do", path: "/p", triggers: [], tags: [], applies_to: [], ...o });

describe("skill lists", () => {
  it("turns the comma text into a clean list and back", () => {
    expect(toList(" Release notes, changelog ,RELEASE NOTES,, ")).toEqual(["release notes", "changelog"]);
    expect(toList("")).toEqual([]);
    expect(toList(Array.from({ length: 30 }, (_, i) => `t${i}`).join(","))).toHaveLength(16);
    expect(fromList(["a", "b"])).toBe("a, b");
    expect(fromList(undefined)).toBe("");
  });
  it("shows a draft in the creator's fields", () => {
    expect(draftFields({ name: "N", description: "D", triggers: ["a", "b"], tags: ["t"], applies_to: ["node"], instructions: "I" })).toEqual({ name: "N", description: "D", triggers: "a, b", tags: "t", applies: "node", instructions: "I" });
  });
});

describe("filterSkills", () => {
  const all = [sk({ slug: "b", name: "Beta", scope: "builtin", tags: ["docs"] }), sk({ slug: "a", name: "Alpha", scope: "user", triggers: ["deploy"] }), sk({ slug: "c", name: "Gamma", scope: "project", applies_to: ["python"] })];
  it("lists the project's skills first, then yours, then the built-in ones", () => {
    expect(filterSkills(all, "").map((s) => s.slug)).toEqual(["c", "a", "b"]);
  });
  it("searches names, descriptions, tags, triggers and project kinds", () => {
    expect(filterSkills(all, "deploy").map((s) => s.slug)).toEqual(["a"]);
    expect(filterSkills(all, "DOCS").map((s) => s.slug)).toEqual(["b"]);
    expect(filterSkills(all, "python").map((s) => s.slug)).toEqual(["c"]);
    expect(filterSkills(all, "zzz")).toEqual([]);
  });
});

describe("labels", () => {
  it("names where a skill comes from and is saved", () => {
    expect(SCOPE_LABEL).toEqual({ builtin: "Built in", user: "You", project: "This project" });
    expect(skillPath("project", "/home/me/app")).toBe("/home/me/app/.zeus/skills/<name>/SKILL.md");
    expect(skillPath("user", undefined)).toBe("~/.zeus/skills/<name>/SKILL.md");
    expect(skillPath("project", undefined)).toBe("~/.zeus/skills/<name>/SKILL.md");
  });
});
