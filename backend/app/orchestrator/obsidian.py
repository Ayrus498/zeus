"""The pipeline's documents in Obsidian's Markdown: YAML properties at the top, [[wikilinks]] between documents, callouts and Mermaid diagrams, and an index note that links every
document with its status. Open the project's `docs/` folder as a vault in Obsidian (the Document tab has a button for it) and the links, the graph view and the properties all work.
Pure text functions plus two small file writers; nothing here needs Obsidian installed."""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import quote

from .stages import BY_N, CHANGELOG, DEBUG, DEPLOY, STAGES

STATUS_MARK = {"pending": "⚪ not started", "running": "🔵 running", "review": "🟡 waiting for review", "approved": "🟢 approved", "stale": "🟠 to be redone", "failed": "🔴 stopped"}
CLASS_OF = {"pending": "pending", "running": "running", "review": "review", "approved": "approved", "stale": "stale", "failed": "failed"}

def link(store, name: str, label: str = "") -> str:
    """A wikilink to a document of this pipeline, by its path from the vault root (docs/), so it resolves even when other pipelines have documents with the same names."""
    target = Path(store.docs_rel).relative_to("docs") / Path(name).stem
    return f"[[{target.as_posix()}|{label}]]" if label else f"[[{target.as_posix()}]]"


def split(text: str) -> tuple[dict[str, str], list[str], str]:
    """(properties, their raw lines, body) of a document that may start with YAML properties. Only `key: value` lines are understood; anything else is kept as it is."""
    if not text.startswith("---\n"):
        return {}, [], text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, [], text
    raw = text[4:end].splitlines()
    props = {m.group(1): m.group(2).strip() for m in (re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", l) for l in raw) if m}
    body = text[end + 4:].lstrip("\n")
    return props, raw, body


def properties(store, stage_n: int, project: str, extra_tags: list[str] | None = None) -> dict[str, str]:
    st = BY_N.get(stage_n) or {8: DEPLOY, 9: DEBUG}.get(stage_n)
    name, key = (st.name, st.key) if st else ("Note", "note")
    tags = ["zeus", f"zeus/{key}", *(extra_tags or [])]
    return {"title": f"{name} - {project}", "aliases": f"[{name}]", "tags": "[" + ", ".join(dict.fromkeys(tags)) + "]", "stage": str(stage_n), "project": project,
            "pipeline": store.pipeline, "updated": time.strftime("%Y-%m-%d")}


def normalize(text: str, store, stage_n: int, project: str) -> str:
    """The document with Obsidian properties (the agent's own are kept, missing ones are added, `updated` is today) and, when it links to nothing, a Related section that links the documents it
    was written from and the next one. Running it again changes nothing but the date."""
    props, raw, body = split(text)
    want = properties(store, stage_n, project)
    lines = list(raw)
    for k, v in want.items():
        if k == "updated":
            lines = [l for l in lines if not l.startswith("updated:")]
            lines.append(f"updated: {v}")
        elif k not in props:
            lines.append(f"{k}: {v}")
    created = "created" in props
    if not created:
        lines.append(f"created: {want['updated']}")
    out = "---\n" + "\n".join(lines) + "\n---\n\n" + body.strip() + "\n"
    st = BY_N.get(stage_n)
    if st and "[[" not in body:
        rel = [link(store, d) for d in st.reads]
        nxt = BY_N.get(stage_n + 1)
        if nxt:
            rel.append(link(store, nxt.doc) + " (next)")
        rel.append(link(store, "index", "Index"))
        out += "\n## Related\n\n" + "\n".join(f"- {r}" for r in rel) + "\n"
    return out


def frontmatter_for(store, stage_n: int, project: str, title: str, tags: list[str]) -> str:           # (stage_n 0: a note that belongs to no phase)
    """The properties block for a document Zeus-Agent writes itself (the changelog, the debug log, the test results, the run report)."""
    p = properties(store, stage_n, project, tags)
    p["title"] = title
    if stage_n == 0:                                                         # belongs to no phase
        p.pop("stage"), p.pop("aliases")
        p["tags"] = "[" + ", ".join(t for t in ["zeus", *tags]) + "]"
    return "---\n" + "\n".join(f"{k}: {v}" for k, v in p.items()) + "\n---\n\n"


def index_text(store, state: dict, project: str) -> str:
    """The index note of a pipeline: the request, a table of the phases with links and status, a Mermaid map coloured by status, and the other notes that exist."""
    docs = store.docs
    rows, edges, nodes = [], [], []
    for s in STAGES:
        status = state["stages"][str(s.n)]["status"]
        exists = (docs / s.doc).is_file()
        rows.append(f"| {s.n} | {s.name} | {link(store, s.doc) if exists else s.doc} | {STATUS_MARK.get(status, status)} |")
        nodes.append(f'  S{s.n}["{s.n}. {s.name}"]:::{CLASS_OF.get(status, "pending")}')
        if s.n > 1:
            edges.append(f"  S{s.n - 1} --> S{s.n}")
    others = [(CHANGELOG, "Changelog: every change request"), ("debug-log.md", "Debug log: what was reported and fixed"), ("deployment.md", "Deployment"),
              ("08-run-report.md", "Run report")]
    extra = [f"- {link(store, n)}: {why}" for n, why in others if (docs / n).is_file()]
    req = " ".join((state.get("request") or "").split())[:700]
    props = {"title": f"{project} - index", "tags": "[zeus, zeus/index]", "project": project, "pipeline": store.pipeline, "updated": time.strftime("%Y-%m-%d %H:%M")}
    return ("---\n" + "\n".join(f"{k}: {v}" for k, v in props.items()) + "\n---\n\n"
            f"# {project}\n\n> [!abstract] Request\n> {req or 'No request yet.'}\n\n## Phases\n\n| # | Phase | Document | Status |\n|---|---|---|---|\n" + "\n".join(rows) + "\n\n"
            "## Map\n\n```mermaid\nflowchart LR\n" + "\n".join(nodes + edges) + "\n"
            "  classDef approved fill:#1f6f43,color:#fff\n  classDef review fill:#8a6d00,color:#fff\n  classDef running fill:#1b4f8a,color:#fff\n  classDef failed fill:#8a1f1f,color:#fff\n"
            "  classDef stale fill:#8a4b00,color:#fff\n  classDef pending fill:#444,color:#ddd\n```\n" + ("\n## Notes\n\n" + "\n".join(extra) + "\n" if extra else "")
            + "\n> [!info] Zeus-Agent keeps this note up to date. Open the `docs` folder as a vault in Obsidian to follow the links and the graph.\n")


VAULT_CONFIG = '{\n  "useMarkdownLinks": false,\n  "newLinkFormat": "absolute",\n  "alwaysUpdateLinks": true\n}\n'


def write_index(store, state: dict, project: str) -> None:
    """Write `index.md` (and, once, the vault settings that make wikilinks use full paths). Never raises: the index is a convenience."""
    try:
        if not (state.get("request") or "").strip():
            return
        store.docs.mkdir(parents=True, exist_ok=True)
        (store.docs / "index.md").write_text(index_text(store, state, project), encoding="utf-8")
        vault = store.root / "docs" / ".obsidian"
        if not vault.exists():
            vault.mkdir(parents=True, exist_ok=True)
            (vault / "app.json").write_text(VAULT_CONFIG, encoding="utf-8")
    except OSError:
        pass


def vault_uri(project_path: str, rel_file: str | None = None) -> str:
    """obsidian://open?path=... for the docs folder (or one note in it): Obsidian opens it as a vault, asking once to trust it."""
    path = Path(project_path) / "docs" / (rel_file or "")
    return "obsidian://open?path=" + quote(str(path), safe="")
