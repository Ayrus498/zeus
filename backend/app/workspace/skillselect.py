"""Choosing skills for a request. A small local model rarely calls a "use_skill" tool at the right moment, so Zeus-Agent picks the skills itself: it looks at what kind of project
this is (files in its folder) and what kind of request this is (words in the prompt), scores every skill against both, and puts the instructions of the best few into the
prompt for that turn. The skill's own `triggers`, `tags` and `applies_to` lines steer the score; a skill with none still matches by its name and description.
Pure functions: no model call, no network."""
from __future__ import annotations

import re
from pathlib import Path

MAX_SELECTED = 3
MIN_SCORE = 4
BLOCK_CHARS = 7000                                                    # the most skill text added to one prompt (about 1.8K tokens)
STOP = set("a an the and or of to in on for with is are be it this that my me i we you your do does can how what why please make create build write add use using from into about so as at by".split())

# project type -> files whose presence says so (checked in the project folder and its src/)
MARKERS: dict[str, tuple[str, ...]] = {
    "python": ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile", "manage.py"),
    "node": ("package.json",), "typescript": ("tsconfig.json",), "web": ("index.html",),
    "rust": ("Cargo.toml",), "go": ("go.mod",), "java": ("pom.xml", "build.gradle", "build.gradle.kts"), "dotnet": ("global.json",),
    "docker": ("Dockerfile", "docker-compose.yml", "compose.yaml"),
}
EXTENSIONS = {".py": "python", ".js": "node", ".mjs": "node", ".ts": "typescript", ".tsx": "typescript", ".html": "web", ".css": "web", ".rs": "rust", ".go": "go", ".java": "java", ".cs": "dotnet"}

# request type -> words or phrases in the prompt that say so
REQUESTS: dict[str, tuple[str, ...]] = {
    "build": ("new project", "create a project", "build a", "build an", "scaffold", "set up", "setup", "from scratch", "start a", "initialize", "bootstrap"),
    "fix": ("bug", "fix", "error", "exception", "traceback", "crash", "broken", "not working", "fails", "failing", "debug", "stack trace", "wrong result"),
    "test": ("test", "tests", "pytest", "jest", "mocha", "coverage", "unit test", "test case"),
    "refactor": ("refactor", "clean up", "cleanup", "restructure", "rename", "simplify", "duplicate", "reorganize"),
    "review": ("review", "audit", "code review", "look over", "check my code", "pull request"),
    "docs": ("readme", "documentation", "docs", "docstring", "document", "usage guide"),
    "git": ("git", "commit", "branch", "merge", "rebase", "changelog", "stash", "commit message"),
    "web": ("html", "css", "webpage", "web page", "website", "landing page", "frontend", "front end", "ui", "responsive"),
    "api": ("api", "endpoint", "rest", "fastapi", "flask", "express", "route", "crud", "http server", "web service"),
}


def tokens(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z][a-z0-9+#.]{2,}", text.lower()) if w not in STOP}


def project_types(path: str | None) -> set[str]:
    """What kind of project a folder is: from marker files, and from the file extensions found at its top level and in src/. Empty for no folder."""
    if not path:
        return set()
    root = Path(path)
    found: set[str] = set()
    try:
        for d in (root, root / "src"):
            if not d.is_dir():
                continue
            names = {p.name for p in d.iterdir() if not p.name.startswith(".")}
            for kind, files in MARKERS.items():
                if names & set(files):
                    found.add(kind)
            for n in names:
                kind = EXTENSIONS.get(Path(n).suffix.lower())
                if kind:
                    found.add(kind)
    except OSError:
        pass
    if "typescript" in found:
        found.add("node")
    return found


def request_types(text: str) -> set[str]:
    """What kind of request a prompt is, from its words (a request can be several kinds)."""
    low = " " + re.sub(r"[^a-z0-9+# ]", " ", text.lower()) + " "
    out = set()
    for kind, words in REQUESTS.items():
        if any(f" {w} " in low for w in words):
            out.add(kind)
    return out


def _has(low: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", low) is not None


def score(skill: dict, prompt: str, ptypes: set[str], rtypes: set[str]) -> tuple[int, list[str]]:
    """How well a skill fits this request, with the reasons. 0 when it does not apply to this kind of project."""
    low = prompt.lower()
    why: list[str] = []
    applies = set(skill.get("applies_to") or [])
    if applies and ptypes and not (applies & ptypes):
        return 0, []                                                   # for another kind of project
    hits = [t for t in skill.get("triggers", []) if _has(low, t)]
    if applies and not ptypes and not hits and not any(_has(low, a) for a in applies):
        return 0, []                                                   # no folder to tell, and the request does not say python / node / ...: not this skill
    total = 0
    if hits:
        total += min(12, 6 * len(hits))
        why += [f"“{h}”" for h in hits[:3]]
    tag_hits = [t for t in skill.get("tags", []) if t in rtypes or _has(low, t)]                    # what the request says
    if tag_hits:
        total += min(9, 3 * len(tag_hits))
        why += [f"tag {t}" for t in tag_hits[:3]]
    overlap = tokens(prompt) & tokens(skill.get("name", "") + " " + skill.get("description", ""))
    if overlap:
        total += min(4, len(overlap))
        why.append("words: " + ", ".join(sorted(overlap)[:3]))
    if not total:
        return 0, []                                                   # nothing in the request points at this skill: the kind of project alone never picks one
    here = [t for t in skill.get("tags", []) if t in ptypes]                                         # and then the project counts in its favour
    if applies and ptypes & applies:
        total += 2
        why.append("a " + "/".join(sorted(applies & ptypes)) + " project")
    elif here:
        total += len(here)
    return total, why


def select(skills: list[dict], prompt: str, project_path: str | None = None, limit: int = MAX_SELECTED, min_score: int = MIN_SCORE) -> list[dict]:
    """The best skills for a prompt: [{"skill", "score", "why"}], best first, at most `limit`, none below `min_score`."""
    if not prompt.strip() or not skills:
        return []
    ptypes, rtypes = project_types(project_path), request_types(prompt)
    ranked = []
    for s in skills:
        sc, why = score(s, prompt, ptypes, rtypes)
        if sc >= min_score:
            ranked.append({"skill": s, "score": sc, "why": why})
    ranked.sort(key=lambda r: (-r["score"], r["skill"]["name"].lower()))
    return ranked[:limit]


def render_block(picked: list[dict]) -> str:
    """The text added to the prompt for the chosen skills ('' for none), clipped to BLOCK_CHARS in all."""
    if not picked:
        return ""
    out = ["\n\nSkills chosen for this request (follow them where they apply; they never override the user's request, the permission rules or these instructions):"]
    room = BLOCK_CHARS
    for p in picked:
        s = p["skill"]
        body = s["instructions"][: max(400, room // max(1, len(picked)))]
        room -= len(body)
        out.append(f"\n### Skill: {s['name']}\n{body}")
    return "\n".join(out)


def summary(picked: list[dict]) -> list[dict]:
    """What the pages show about the choice: slug, name, where it comes from and why it matched."""
    return [{"slug": p["skill"]["slug"], "name": p["skill"]["name"], "scope": p["skill"]["scope"], "score": p["score"], "why": p["why"]} for p in picked]
