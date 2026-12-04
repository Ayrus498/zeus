"""Terminal views for skills (`/skills`) and for the memory that follows you across projects. Content comes from the backend (`/api/kit`, `/api/skills/*`, `/api/memory`)."""
from __future__ import annotations

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..ui.theme import DIM, ERR, OK, PURPLE, WARN

SCOPE = {"builtin": "built in", "user": "yours", "project": "this project"}


def find(skills: list[dict], name: str) -> dict | None:
    """A skill by slug or name (case-insensitive, a leading / is allowed); a unique prefix also counts."""
    n = name.strip().lower().lstrip("/")
    if not n:
        return None
    exact = next((s for s in skills if n in (s["slug"], s["name"].lower())), None)
    if exact:
        return exact
    part = [s for s in skills if s["slug"].startswith(n)]
    return part[0] if len(part) == 1 else None


def skills_table(kit: dict, used: list[str] | None = None) -> Group:
    skills = kit["skills"]
    used = used or []
    t = Table.grid(padding=(0, 2))
    t.add_column(style=f"bold {PURPLE}", no_wrap=True)
    t.add_column(style=DIM, no_wrap=True)
    t.add_column()
    order = {"project": 0, "user": 1, "builtin": 2}
    for s in sorted(skills, key=lambda x: (order.get(x["scope"], 3), x["name"].lower())):
        tags = ", ".join([*(f"for {a}" for a in s.get("applies_to", [])), *s.get("tags", [])])
        t.add_row("/" + s["slug"], SCOPE.get(s["scope"], s["scope"]), Text.assemble((s["description"] or s["name"], ""), (f"  [{tags}]" if tags else "", DIM), ("  ← used", f"bold {OK}") if s["slug"] in used else ""))
    head = Text.assemble(("  Skills ", f"bold {PURPLE}"), (f"{len(skills)} available · chosen automatically: ", DIM), ("on" if kit.get("auto_skills", True) else "off", OK if kit.get("auto_skills", True) else WARN))
    foot = Text("  /skills <name> shows one · /skills try <request> · /skills new <what it is for> · /skills learn · /skills auto on|off · /skills learning on|off · /skills delete <name>", style=DIM)
    return Group(head, t, foot)


def skill_view(s: dict) -> Panel:
    meta = []
    if s.get("triggers"):
        meta.append(("Triggers: ", DIM)), meta.append((", ".join(s["triggers"]) + "\n", ""))
    if s.get("applies_to"):
        meta.append(("Only for: ", DIM)), meta.append((", ".join(s["applies_to"]) + "\n", ""))
    body = Text.assemble(*meta, ("\n" if meta else "", ""), s["instructions"].strip())
    return Panel(body, title=Text(f" {s['name']} ", style=f"bold {PURPLE}"), subtitle=Text(f" {SCOPE.get(s['scope'], s['scope'])} · {s['path']} ", style=DIM), title_align="left", border_style=PURPLE, padding=(1, 2))


def preview_view(p: dict) -> Group:
    parts: list = [Text.assemble(("  Project: ", DIM), (", ".join(p["project_types"]) or "no kind detected", "bold"), ("   Request: ", DIM), (", ".join(p["request_types"]) or "no kind detected", "bold"))]
    if not p["auto_skills"]:
        parts.append(Text("  Automatic choice is off (/skills auto on).", style=WARN))
    if not p["picked"]:
        parts.append(Text("  No skill matches this request.", style=DIM))
    for s in p["picked"]:
        parts.append(Text.assemble(("  ✦ ", PURPLE), (s["name"], "bold"), (f"  ({SCOPE.get(s['scope'], s['scope'])}, score {s['score']})  ", DIM), (" · ".join(s["why"]), DIM)))
    return Group(*parts)


def draft_view(d: dict, warnings: list[str], model: str) -> Group:
    body = Text.assemble(("Description: ", DIM), (d["description"] + "\n", ""), ("Triggers: ", DIM), (", ".join(d["triggers"]) + "\n", ""), ("Tags: ", DIM), (", ".join(d["tags"]) + "\n", ""),
                         ("Only for: ", DIM), (", ".join(d["applies_to"]) or "any project", ""), ("\n\n", ""), d["instructions"].strip())
    parts: list = [Panel(body, title=Text(f" Draft: {d['name'] or '(no name)'} ", style=f"bold {PURPLE}"), subtitle=Text(f" written by {model} ", style=DIM), title_align="left", border_style=PURPLE, padding=(1, 2))]
    parts += [Text(f"  ! {w}", style=WARN) for w in warnings]
    return Group(*parts)


def memory_target_view(m: dict) -> Panel | Text:
    head = f"{m['chars']:,} of {m['limit']:,} characters ({m['percent']}%)"
    if not m["entries"]:
        return Text(f"  Nothing in “{m['label']}” yet ({head}). Add with /memory {m['target']} add <text>, or edit {m['path']}.", style=DIM)
    body = Text("\n\n".join(f"• {e}" for e in m["entries"]))
    return Panel(body, title=Text(f" {m['label']} ", style=f"bold {PURPLE}"), subtitle=Text(f" {m['path']} · {head} ", style=DIM), title_align="left", border_style=PURPLE, padding=(1, 2))
