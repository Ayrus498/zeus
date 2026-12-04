"""What "Launch" does for a finished project. The generated project can be a web server (open it in the browser), a web page (open the file), a terminal program (run it in a terminal
window) or a window program (run it). This looks at what is on disk and says which, with the command and the port; the user can change any of it. Pure: it only reads the project."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .testcmd import SKIP, _cd, _package, _walk

SCRIPT = "run.sh"
MARK = "# zeus-agent launcher"
KINDS = ("web", "static", "terminal", "desktop", "unknown")
WEB_NODE = {"express": 3000, "fastify": 3000, "koa": 3000, "hapi": 3000, "@hapi/hapi": 3000, "restify": 3000, "next": 3000, "nuxt": 3000, "@nestjs/core": 3000, "vite": 5173,
            "serve": 3000, "http-server": 8080, "live-server": 8080, "sirv-cli": 3000, "json-server": 3000, "webpack-dev-server": 8080, "parcel": 1234}
PORT_RES = (re.compile(r"\.listen\(\s*(\d{2,5})"), re.compile(r"\bPORT\s*(?:\|\||\?\?|=|:)\s*(\d{2,5})"), re.compile(r"\bport\s*[:=]\s*(\d{2,5})", re.I), re.compile(r"ListenAndServe\(\s*\"[^\"]*:(\d{2,5})\""))
MAX_READ = 120_000


def _read(p: Path) -> str:
    try:
        return p.read_text(errors="replace")[:MAX_READ] if p.is_file() and not p.is_symlink() else ""
    except OSError:
        return ""


def _port(text: str) -> int | None:
    for r in PORT_RES:
        m = r.search(text)
        if m and 1024 <= int(m.group(1)) <= 65535:
            return int(m.group(1))
    return None


def _plan(kind: str, command: str = "", port: int | None = None, why: str = "", url: str | None = None) -> dict:
    return {"kind": kind, "command": command, "port": port, "url": url or (f"http://localhost:{port}/" if port and kind == "web" else None), "why": why}


def _python(root: Path) -> str:
    return ".venv/bin/python" if (root / ".venv" / "bin" / "python").exists() else "python3"


SERVER_HINT = re.compile(r"require\(['\"](express|fastify|koa|@hapi/hapi|restify)['\"]\)|from ['\"](express|fastify|koa|@hapi/hapi|restify)['\"]|\bhttp\.createServer\(|\bcreateServer\(|\.listen\(\s*[\w.]+")
SERVES_PAGES = re.compile(r"express\.static|\.sendFile\(|res\.render\(|serve-static|\bsirv\b")
JS_SUFFIX = (".js", ".mjs", ".cjs")
ENTRY_NAMES = ("server", "app", "index", "main")
NOT_CODE_DIRS = SKIP | {"test", "tests", "__tests__", "spec", "coverage", "public", "static", "assets", "docs", "frontend", "client"}


def _find_server(root: Path, below: Path) -> tuple[Path, str] | None:
    """A JavaScript file under `below` that starts a web server (express(), createServer(), .listen(...)), the likeliest entry point first; tests, dependencies and front-end folders are not searched."""
    found: list[tuple[int, Path, str]] = []
    stack = [(below, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for e in entries:
            if e.is_dir() and not e.is_symlink() and depth < 3 and e.name not in NOT_CODE_DIRS and not e.name.startswith("."):
                stack.append((e, depth + 1))
            elif e.is_file() and e.suffix in JS_SUFFIX:
                text = _read(e)
                if SERVER_HINT.search(text) and re.search(r"\.listen\(", text):
                    rank = (ENTRY_NAMES.index(e.stem) if e.stem in ENTRY_NAMES else len(ENTRY_NAMES)) * 10 + depth
                    found.append((rank, e, text))
    found.sort(key=lambda f: (f[0], str(f[1])))
    return (found[0][1], found[0][2]) if found else None


def _script_target(d: Path, root: Path, script: str) -> tuple[str, Path | None]:
    """For a script like `node src/backend/app.js`: where it runs from so that the file exists ('' = the package folder, 'root' = the project folder), and that file. Scripts that are not a plain
    `node <file>` are taken as they are."""
    m = re.match(r"^\s*node\s+(?:--[\w-]+(?:=\S+)?\s+)*([\w./-]+\.(?:c|m)?js)\b", script)
    if not m:
        return "", None
    for base, label in ((d, ""), (root, "root")):
        if (base / m.group(1)).is_file():
            return label, base / m.group(1)
    return "missing", None


def _node(root: Path, d: Path, pkg: dict) -> dict | None:
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    main = pkg.get("main") if isinstance(pkg.get("main"), str) and (d / pkg["main"]).is_file() else ""          # a "main" that is not there (npm init writes index.js) is not an entry point
    framework = next((k for k in WEB_NODE if k in deps), None)
    start_script = scripts.get("start") if isinstance(scripts.get("start"), str) else ""
    where, target = _script_target(d, root, start_script) if start_script else ("", None)
    command, code = "", ""
    if start_script and where != "missing":
        command = f"node {target.relative_to(root)}" if where == "root" else _cd(root, d) + "npm start"   # (a script that names a path from the project folder is run from there)
        code = _read(target) if target else _read(d / main) if main else ""
    elif "dev" in scripts and framework in ("vite", "next", "nuxt"):
        command, code = _cd(root, d) + "npm run dev", ""
    elif main:
        command, code = f"{_cd(root, d)}node {main}", _read(d / main)
    found = _find_server(root, d) if not command or (framework and not code) else None
    if found and not command:
        command, code = f"node {found[0].relative_to(root)}", found[1]
    if framework or SERVER_HINT.search(code or "") or (found and command):
        if not command:
            return None
        plan = _plan("web", command, _port(code) or WEB_NODE.get(framework or "", 3000), f"{framework or 'a Node server'}: {command}")
        plan["serves_pages"] = bool(SERVES_PAGES.search(code or ""))
        return plan
    if pkg.get("bin") and main:
        return _plan("terminal", f"{_cd(root, d)}node {main}", None, f"a Node program that runs in the terminal: node {main}")
    if command:
        return _plan("terminal", command, None, f"a Node program that runs in the terminal: {command}")
    return None


def _python_app(root: Path, d: Path) -> dict | None:
    files = sorted(p for p in d.glob("*.py") if p.is_file())[:40]
    py = _python(root)
    if (d / "manage.py").exists() and "django" in _read(d / "manage.py").lower():
        return _plan("web", f"{_cd(root, d)}{py} manage.py runserver 8000", 8000, "a Django project: manage.py runserver")
    texts = {p: _read(p) for p in files}
    for p, t in texts.items():
        m = re.search(r"^(\w+)\s*=\s*FastAPI\(", t, re.M)
        if m:
            if re.search(r"uvicorn\.run\(", t):
                return _plan("web", f"{_cd(root, d)}{py} {p.name}", _port(t) or 8000, f"a FastAPI app that starts itself ({p.name})")
            return _plan("web", f"{_cd(root, d)}{py} -m uvicorn {p.stem}:{m.group(1)} --port 8000", 8000, f"a FastAPI app ({p.stem}:{m.group(1)}) served with uvicorn")
    for p, t in texts.items():
        if re.search(r"\bFlask\(", t):
            port = _port(t) or 5000
            if re.search(r"\.run\(", t):
                return _plan("web", f"{_cd(root, d)}{py} {p.name}", port, f"a Flask app that starts itself ({p.name})")
            m = re.search(r"^(\w+)\s*=\s*Flask\(", t, re.M)
            return _plan("web", f"{_cd(root, d)}{py} -m flask --app {p.stem}{':' + m.group(1) if m else ''} run --port {port}", port, f"a Flask app ({p.name})")
    for p, t in texts.items():
        if re.search(r"HTTPServer\(|run_app\(|uvicorn\.run\(|socketserver\.TCPServer\(|\bapp\.listen\(", t):
            return _plan("web", f"{_cd(root, d)}{py} {p.name}", _port(t) or 8000, f"a Python server ({p.name})")
    for p, t in texts.items():
        if re.search(r"^\s*(import tkinter|from tkinter|import pygame|from PyQt\d|from PySide\d|import wx\b|import kivy)", t, re.M):
            return _plan("desktop", f"{_cd(root, d)}{py} {p.name}", None, f"a window program ({p.name})")
    for name in ("main.py", "__main__.py", "cli.py", "app.py", "run.py"):
        if (d / name).is_file():
            return _plan("terminal", f"{_cd(root, d)}{py} {name}", None, f"a terminal program ({name})")
    for p, t in texts.items():
        if re.search(r"^if __name__ == [\"']__main__[\"']", t, re.M):
            return _plan("terminal", f"{_cd(root, d)}{py} {p.name}", None, f"a terminal program ({p.name})")
    return None


def detect(root: Path, override: dict | None = None) -> dict:
    """The launch plan: {"kind": web|static|terminal|desktop|unknown, "command", "port", "url", "why"}. `override` (what the user set) replaces the parts it names."""
    plan = _detect(root)
    alts = _alternatives(root, plan)
    o = override or {}
    if o.get("kind") in KINDS:
        plan = {**plan, "kind": o["kind"], "why": "set by you"}
    if isinstance(o.get("command"), str) and o["command"].strip():
        plan = {**plan, "command": o["command"].strip()[:300], "why": "set by you"}
    if o.get("port") is not None:
        try:
            plan = {**plan, "port": int(o["port"])}
        except (TypeError, ValueError):
            pass
    if plan["kind"] == "web" and plan.get("port"):
        plan["url"] = f"http://localhost:{plan['port']}/"
    if alts:
        plan["alternatives"] = alts
    return plan


def _alternatives(root: Path, plan: dict) -> list[dict]:
    """Other things Launch could do, offered in the settings: a server that only offers an API (it does not serve pages) is not what a project with its own index.html is looking at."""
    out = []
    idx = root / "index.html"
    if plan["kind"] == "web" and idx.is_file() and not plan.get("serves_pages"):
        out.append(_plan("static", "", None, "the page itself (index.html), when the server only offers an API", url=str(idx)))
    return out


def _detect(root: Path) -> dict:
    dirs = list(_walk(root, 2))
    for d in dirs:                                                                     # servers and programs, the project folder first
        pkg = _package(d)
        if pkg is not None:
            p = _node(root, d, pkg)
            if p:
                return p
        if (d / "go.mod").exists():
            code = "\n".join(_read(f) for f in sorted(d.glob("*.go"))[:10])
            if "ListenAndServe(" in code:
                return _plan("web", _cd(root, d) + "go run .", _port(code) or 8080, "a Go web server: go run .")
            return _plan("terminal", _cd(root, d) + "go run .", None, "a Go program: go run .")
        if (d / "Cargo.toml").exists():
            toml = _read(d / "Cargo.toml")
            if re.search(r"\b(axum|actix-web|rocket|warp|tide|hyper)\b", toml):
                return _plan("web", _cd(root, d) + "cargo run", 8080, "a Rust web server: cargo run")
            return _plan("terminal", _cd(root, d) + "cargo run", None, "a Rust program: cargo run")
        py = _python_app(root, d)
        if py:
            return py
    for d in dirs:                                                                     # a plain web page
        idx = d / "index.html"
        if idx.is_file():
            rel = idx.relative_to(root)
            return _plan("static", "", None, f"a web page ({rel}): opened in your browser", url=str(idx))
    if (root / SCRIPT).is_file():                                                      # a launcher script (made by an agent): that is how to start it
        return _plan("terminal", f"bash {SCRIPT}", None, f"the launcher script {SCRIPT}")
    return _plan("unknown", "", None, "Zeus-Agent could not tell how to run this project. Set the launch command (the gear next to Launch).")


def missing_file(root: Path, command: str) -> str | None:
    """For a command like `cd src && node app.js` or `python3 main.py`: the script it names when that file is not there, so Launch can say so instead of opening a terminal that only prints an error."""
    m = re.match(r"^\s*(?:cd\s+(\S+)\s*&&\s*)?(?:[A-Z_]+=\S+\s+)*(?:node|python3?|bash|sh|\.venv/bin/python3?)\s+(?:-[\w-]+\s+)*([^\s;&|-][^\s;&|]*\.(?:[cm]?js|py|sh))\s*$", command)
    if not m:
        return None
    base = root / m.group(1).strip("'\"") if m.group(1) else root
    rel = m.group(2)
    return None if (base / rel).is_file() else str((base / rel).relative_to(root)) if (base / rel).is_relative_to(root) else rel


def describe(plan: dict) -> str:
    """One line for the button's tooltip."""
    what = {"web": "Starts the server and opens it in your browser", "static": "Opens the page in your browser", "terminal": "Runs it in a terminal window", "desktop": "Starts the program", "unknown": "Not known yet"}[plan["kind"]]
    return f"{what} ({plan['why']})." + (f" Command: {plan['command']}" if plan.get("command") else "")


def override_from(data: dict) -> dict:
    """What the user may set, cleaned: kind, command and port."""
    out: dict = {}
    if data.get("kind") in KINDS:
        out["kind"] = data["kind"]
    if isinstance(data.get("command"), str) and data["command"].strip():
        out["command"] = " ".join(data["command"].split())[:300]
    try:
        port = int(data["port"]) if data.get("port") not in (None, "") else None
    except (TypeError, ValueError):
        port = None
    if port and 1 <= port <= 65535:
        out["port"] = port
    return out


__all__ = ["detect", "describe", "override_from", "ensure_script", "KINDS", "SKIP", "SCRIPT"]


def answers_with_data(url: str, timeout: float = 3.0) -> bool:
    """True when the address answers with JSON or an error instead of a page: a server that has an API but does not serve the project's front end."""
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            kind = (r.headers.get("Content-Type") or "").lower()
            return "json" in kind
    except urllib.error.HTTPError as e:
        return e.code >= 400
    except (OSError, ValueError):
        return False


_CD = re.compile(r"^cd\s+(\S+)\s*&&\s*(.*)$", re.S)
_PY = re.compile(r"^(?:\./)?(?:\.venv/bin/)?python3?\b")


def build_script(root: Path, plan: dict) -> str:
    """The text of run.sh for a plan: it prepares what the program needs (a virtual environment and its requirements, node_modules) and then starts it, so Launch works from a clean checkout."""
    command = plan["command"].strip()
    m = _CD.match(command)
    where, rest = (m.group(1).strip("'\""), m.group(2)) if m else (".", command)
    lines = [f"#!/usr/bin/env bash", f"{MARK} - prepares the environment, then starts the project. Safe to run again; Zeus-Agent rewrites it when it is regenerated.", "set -e",
             'ROOT="$(cd "$(dirname "$0")" && pwd)"', 'cd "$ROOT"']
    is_py = bool(_PY.match(rest)) or any((root / d / "requirements.txt").is_file() for d in (".", where))
    if is_py:
        lines += ['[ -x "$ROOT/.venv/bin/python" ] || python3 -m venv "$ROOT/.venv"']
        for d in dict.fromkeys((".", where)):
            if (root / d / "requirements.txt").is_file():
                lines.append(f'"$ROOT/.venv/bin/python" -m pip install -q -r "$ROOT/{d}/requirements.txt"'.replace("/./", "/"))
        rest = _PY.sub('"$ROOT/.venv/bin/python"', rest, count=1)
    for d in dict.fromkeys((".", where)):
        if (root / d / "package.json").is_file():
            lines.append(f'( cd "$ROOT/{d}" && [ -d node_modules ] || npm install --no-audit --no-fund )'.replace("/./", "/").replace('/." &&', '" &&'))
    if plan.get("port"):
        lines.append(f'export PORT="${{PORT:-{plan["port"]}}}"')
    lines.append(f'cd "$ROOT/{where}"'.replace("/.\"", "\""))
    lines.append(f"exec {rest}")
    return "\n".join(lines) + "\n"


def ensure_script(root: Path, override: dict | None) -> dict | None:
    """Make the project launchable by one command: write run.sh (unless an agent or the user made their own) and return the launch settings that use it ({"kind", "command": "bash run.sh", "port"}),
    or None when the project is not a program that can be started, or the user chose their own command. Called before Launch, and by the pipeline and the debugger."""
    o = override or {}
    if o.get("command") and o["command"].strip() != f"bash {SCRIPT}":
        return None                                                                    # the user's own command is respected
    script = root / SCRIPT
    if script.is_file() and MARK not in _read(script):
        plan = detect(root, {k: v for k, v in o.items() if k != "command"})            # a script someone else wrote: use it as it is
        return {"kind": o.get("kind") or plan["kind"] if plan["kind"] != "static" else "terminal", "command": f"bash {SCRIPT}", **({"port": plan["port"]} if plan.get("port") else {})}
    base = _detect(root) if not script.is_file() or MARK in _read(script) else None
    if base is None or base["kind"] in ("unknown", "static") or not base["command"]:
        return None if not script.is_file() else {"kind": "terminal", "command": f"bash {SCRIPT}"}
    if base["command"].strip() != f"bash {SCRIPT}":
        text = build_script(root, base)
        if not script.is_file() or _read(script) != text:
            script.write_text(text)
            script.chmod(0o755)
    return {"kind": base["kind"], "command": f"bash {SCRIPT}", **({"port": base["port"]} if base.get("port") else {})}
