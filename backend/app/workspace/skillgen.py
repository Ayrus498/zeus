"""Writing a skill with a local model. The user describes what the skill is for (or points at a conversation that went well); the model drafts a SKILL.md; the draft is checked
and cleaned here and shown to the user to edit before it is saved. The model is asked for the file itself (a header and a Markdown body), which small models do far more
reliably than JSON. Pure functions: the route makes the model call."""
from __future__ import annotations

import re

from . import agentkit
from .skillselect import project_types

FORMAT = """---
name: Short name, 2 to 4 words
description: One line: when to use this skill
triggers: words or short phrases in a request that mean this skill applies, comma separated
tags: kinds of work, comma separated (for example test, fix, docs, build, review, git, api, web, refactor)
applies_to: kinds of project, comma separated (python, node, typescript, web, rust, go, java), or leave this line out
---
## When to Use
(one or two sentences)

## Procedure
1. (concrete steps the agent follows, in order)

## Pitfalls
- (mistakes to avoid)

## Verification
(how the agent checks that the work is right)"""

EXAMPLE = """---
name: Release notes
description: Write release notes from the git history
triggers: release notes, changelog, what changed, release
tags: docs, git
---
## When to Use
The user asks for release notes or a changelog for a version.

## Procedure
1. Run git_status, then `git log --oneline` since the last tag.
2. Group the changes: Added, Changed, Fixed. One short line each, in the user's words.
3. Write them to RELEASE_NOTES.md under a heading with the version and date.

## Pitfalls
- Do not list merge commits or version bumps.
- Do not invent changes that are not in the history.

## Verification
Every line matches a commit, and the file renders as Markdown."""


def messages(description: str, project_path: str | None, existing: list[dict], transcript: str = "") -> list[dict]:
    """The request to the model: how a skill is written, an example, what exists already, and what the user wants."""
    kinds = ", ".join(sorted(project_types(project_path))) or "unknown"
    names = ", ".join(s["slug"] for s in existing[:30]) or "none"
    system = ("You write skills for a coding agent. A skill is a short, reusable procedure for one kind of task: the agent reads it before starting work of that kind. "
              "Write it as a procedure with concrete, checkable steps, not as a story and not as general advice. Keep it under 40 lines. Reply with the skill file only, in exactly this format:\n\n"
              + FORMAT + "\n\nExample of a good skill:\n\n" + EXAMPLE)
    user = [f"Write a skill for: {description.strip() or 'the task done in the conversation below'}", f"The project is: {kinds}.", f"Skills that already exist (do not repeat them): {names}."]
    if transcript:
        user.append("A conversation where this kind of task was done. Keep what worked, the order of the steps, and the mistakes that were made and corrected; leave out names and details that belong to that one task:\n\n" + transcript[:6000])
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(user)}]


def parse(text: str) -> dict:
    """The model's reply -> a draft: name, description, triggers, tags, applies_to, instructions (cleaned; nothing is trusted)."""
    t = text.strip()
    fence = re.search(r"```[a-zA-Z]*\n(.*?)\n```", t, re.S) or re.search(r"```[a-zA-Z]*\n(.*)$", t, re.S)       # the file may be wrapped in a code fence, with chatter around it
    if fence:
        t = fence.group(1).strip()
    start = t.find("---")
    if start > 0:                                                      # chatter before the file
        t = t[start:]
    meta, body = agentkit.parse(t)
    if not meta and body:
        first, _, rest = body.partition("\n")
        meta, body = {"name": first.lstrip("# ").strip()}, rest
    body = body.strip()
    name = " ".join(str(meta.get("name", "")).split())[:60]
    return {"name": name, "description": " ".join(str(meta.get("description", "")).split())[:300],
            "triggers": agentkit.as_list(meta.get("triggers", "")), "tags": agentkit.as_list(meta.get("tags", "")), "applies_to": agentkit.as_list(meta.get("applies_to", "")),
            "instructions": body[: agentkit.MAX_BODY]}


def lint(d: dict) -> list[str]:
    """Things worth a look before saving."""
    w = []
    if not d["name"]:
        w.append("The skill has no name.")
    if not d["description"]:
        w.append("It has no description: say in one line when to use it.")
    if not d["triggers"] and not d["tags"]:
        w.append("It has no triggers or tags, so it will only be chosen when its name and description share words with a request.")
    body = d["instructions"]
    if len(body) < 150:
        w.append("The instructions are very short.")
    if "## procedure" not in body.lower() and not re.search(r"^\s*1[.)]", body, re.M):
        w.append("There is no numbered procedure: a skill works best as steps.")
    if len(body) > 12000:
        w.append("The instructions are long: a short skill is used more reliably by a small model.")
    return w
