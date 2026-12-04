"""Agents and skills the user defines. Each is a small Markdown file in a `.zeus` folder:

    <project>/.zeus/agents/<slug>.md            an agent for this project
    <project>/.zeus/skills/<slug>/SKILL.md      a skill for this project
    ~/.zeus/agents/<slug>.md                    an agent for every project
    ~/.zeus/skills/<slug>/SKILL.md              a skill for every project
    <this package>/builtin_skills/<slug>/SKILL.md   the skills that come with Zeus-Agent (read only; a skill with the same name elsewhere replaces one)

A project's entry replaces a user-wide one with the same slug. Files are plain text with a few `key: value` lines, then the instructions:

    ---
    name: Reviewer
    description: Reviews a diff for bugs
    triggers: review, code review, audit      (skills only, optional: words in a request that make Zeus-Agent use it)
    tags: review, quality                     (skills only, optional)
    applies_to: python, node                  (skills only, optional: only for these kinds of project)
    model: qwen3-coder:30b          (agents only, optional)
    tools: read_file, list_files    (agents only, optional: limits what the agent may call)
    ---
    You review code carefully...

An AGENT is a persona a chat can start with: its instructions are added to the system prompt, and it may be limited to some tools and a model.
A SKILL is a pack of instructions the agent loads on demand (the `use_skill` tool) or that the user applies with /<slug>.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from ..toolchain.engine import SCHEMA_BY_NAME
from .zeusdir import zeus_home

BUILTIN_DIR = Path(__file__).parent / "builtin_skills"
MAX_BODY = 20_000
MAX_LIST = 16
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
SCOPES = ("project", "user")
LIST_FIELDS = ("triggers", "tags", "applies_to")


class KitError(Exception):
    pass


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:48].strip("-")


def root(scope: str, project_path: str | None) -> Path:
    if scope == "user":
        return zeus_home()
    if scope == "project":
        if not project_path:
            raise KitError("a project folder is needed to save here: choose All projects, or open a folder first")
        return Path(project_path) / ".zeus"
    raise KitError("scope must be 'project' or 'user'")


def parse(text: str) -> tuple[dict, str]:
    """('---' key: value lines '---' body) -> (meta, body). A file with no header is all body."""
    meta: dict = {}
    if text.startswith("---"):
        head, sep, rest = text[3:].partition("\n---")
        if sep:
            for line in head.strip().splitlines():
                k, _, v = line.partition(":")
                if k.strip() and _:
                    meta[k.strip().lower()] = v.strip()
            return meta, rest.lstrip("\r\n").rstrip() + "\n"
    return meta, text


def render(meta: dict, body: str) -> str:
    head = "\n".join(f"{k}: {' '.join(str(v).split())}" for k, v in meta.items() if v)
    return f"---\n{head}\n---\n{body.strip()}\n"


def _read(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        return path.read_text(encoding="utf-8", errors="replace")[: MAX_BODY * 2]
    except OSError:
        return None


def as_list(v) -> list[str]:
    """'a, b' or ['a', 'b'] -> ['a', 'b'] (lower case, no empty items, at most MAX_LIST of them)."""
    items = v.split(",") if isinstance(v, str) else list(v or [])
    out = []
    for i in items:
        i = " ".join(str(i).split()).lower()[:40]
        if i and i not in out:
            out.append(i)
    return out[:MAX_LIST]


def _entry(kind: str, scope: str, slug: str, path: Path, text: str) -> dict:
    meta, body = parse(text)
    tools = [t.strip() for t in meta.get("tools", "").split(",") if t.strip()]
    e = {"kind": kind, "slug": slug, "name": meta.get("name") or slug, "description": meta.get("description", ""), "scope": scope,
         "model": meta.get("model") or None, "tools": tools, "instructions": body.strip(), "path": str(path)}
    if kind == "skill":
        e.update({k: as_list(meta.get(k, "")) for k in LIST_FIELDS})
        e["readonly"] = scope == "builtin"
    return e


def _scan(kind: str, scope: str, project_path: str | None) -> list[dict]:
    try:
        base = BUILTIN_DIR if scope == "builtin" else root(scope, project_path) / ("agents" if kind == "agent" else "skills")
    except KitError:
        return []
    if scope == "builtin" and kind != "skill":
        return []
    out = []
    if not base.is_dir() or base.is_symlink():
        return out
    for p in sorted(base.iterdir()):
        slug = p.stem if kind == "agent" else p.name
        if not SLUG.match(slug):
            continue
        f = p if kind == "agent" else p / "SKILL.md"
        if kind == "agent" and p.suffix != ".md":
            continue
        text = _read(f)
        if text is not None:
            out.append(_entry(kind, scope, slug, f, text))
    return out


def _merged(kind: str, project_path: str | None) -> list[dict]:
    items = {e["slug"]: e for e in _scan(kind, "builtin", None)}                       # what comes with Zeus-Agent, then yours, then the project's
    items.update({e["slug"]: e for e in _scan(kind, "user", None)})
    items.update({e["slug"]: e for e in _scan(kind, "project", project_path)})      # the project's own entry wins
    return sorted(items.values(), key=lambda e: e["name"].lower())


def list_agents(project_path: str | None) -> list[dict]:
    return _merged("agent", project_path)


def list_skills(project_path: str | None) -> list[dict]:
    return _merged("skill", project_path)


def get_agent(slug: str | None, project_path: str | None) -> dict | None:
    return next((a for a in list_agents(project_path) if a["slug"] == slug), None) if slug else None


def _check(name: str, description: str, instructions: str) -> str:
    slug = slugify(name)
    if not slug or not SLUG.match(slug):
        raise KitError("give it a name made of letters or numbers")
    if len(name) > 60 or len(description) > 300:
        raise KitError("the name is limited to 60 characters and the description to 300")
    if not instructions.strip():
        raise KitError("the instructions are empty")
    if len(instructions) > MAX_BODY:
        raise KitError(f"the instructions are longer than {MAX_BODY:,} characters")
    return slug


def save(kind: str, scope: str, project_path: str | None, name: str, description: str, instructions: str,
         model: str | None = None, tools: list[str] | None = None, overwrite: bool = False,
         triggers: list[str] | None = None, tags: list[str] | None = None, applies_to: list[str] | None = None) -> dict:
    slug = _check(name, description, instructions)
    base = root(scope, project_path)
    meta = {"name": name.strip(), "description": description.strip()}
    if kind == "skill":
        meta.update({"triggers": ", ".join(as_list(triggers)), "tags": ", ".join(as_list(tags)), "applies_to": ", ".join(as_list(applies_to))})
    if kind == "agent":
        bad = [t for t in (tools or []) if t not in SCHEMA_BY_NAME]
        if bad:
            raise KitError(f"unknown tool(s): {', '.join(bad)}")
        meta.update({"model": (model or "").strip(), "tools": ", ".join(tools or [])})
        target = base / "agents" / f"{slug}.md"
    else:
        target = base / "skills" / slug / "SKILL.md"
    if target.exists() and not overwrite:
        raise KitError(f"{'an agent' if kind == 'agent' else 'a skill'} named '{slug}' already exists in this scope")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(meta, instructions), encoding="utf-8")
    return _entry(kind, scope, slug, target, target.read_text(encoding="utf-8"))


def delete(kind: str, scope: str, project_path: str | None, slug: str) -> None:
    if not SLUG.match(slug or ""):
        raise KitError("unknown name")
    if scope == "builtin":
        raise KitError("the skills that come with Zeus-Agent cannot be deleted: save a skill with the same name to replace one")
    base = root(scope, project_path) / ("agents" if kind == "agent" else "skills")
    target = base / f"{slug}.md" if kind == "agent" else base / slug
    if not (target.exists() or target.is_symlink()) or target.parent != base:
        raise KitError("not found")
    shutil.rmtree(target) if target.is_dir() and not target.is_symlink() else target.unlink()
    try:
        base.rmdir()                                              # the last one gone: no empty agents/ or skills/ folder left behind
    except OSError:
        pass


def skills_note(skills: list[dict]) -> str:
    """Added to the system prompt (only on turns that have tools): which skills exist and how to load one."""
    if not skills:
        return ""
    lines = "\n".join(f"- {s['slug']}: {s['description'] or s['name']}" for s in skills[:30])
    return ("\n\nSkills (packs of instructions) you can load: when the task matches one, call the use_skill tool with its name BEFORE acting, then follow it.\n" + lines)


def persona(agent: dict | None) -> str:
    return f"\n\n## Agent: {agent['name']}\n{agent['instructions']}" if agent else ""


def patch_skill(project_path: str | None, name: str, old: str, new: str) -> dict:
    """Improve a skill in place: replace one exact, unique piece of its instructions. A skill that comes with Zeus-Agent is copied into the project (or the user's skills) with the change, so
    the original stays and the improved one takes its place."""
    want = slugify(name)
    sk = next((s for s in list_skills(project_path) if s["slug"] == want or s["name"].lower() == name.strip().lower()), None)
    if not sk:
        raise KitError(f"no skill named '{name}'")
    if not old.strip():
        raise KitError("old_string is empty")
    n = sk["instructions"].count(old)
    if n != 1:
        raise KitError("old_string was not found in the skill" if n == 0 else f"old_string appears {n} times in the skill: include more of the surrounding text")
    scope = sk["scope"] if sk["scope"] != "builtin" else ("project" if project_path else "user")
    return save("skill", scope, project_path if scope == "project" else None, sk["name"], sk["description"], sk["instructions"].replace(old, new, 1),
                triggers=sk.get("triggers"), tags=sk.get("tags"), applies_to=sk.get("applies_to"), overwrite=True)
