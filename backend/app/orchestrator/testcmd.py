"""How to run a generated project's tests. The generated code can be laid out in many ways (code in src/, a package.json in a sub-folder, tests in tests/ or test/), so this looks
at what is really on disk instead of assuming a layout. Pure: only reads the project."""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

SKIP = {"node_modules", ".git", ".zeus", "dist", "build", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "coverage"}
PLACEHOLDER = re.compile(r"no test specified", re.I)                       # the script `npm init` writes
JS_TEST = re.compile(r"\.(?:test|spec)\.(?:[cm]?js|[jt]sx?)$")
RUNNERS = ("mocha", "jest", "vitest")
SAFE_START = re.compile(r"^(?:cd\s+[\w./-]+\s*&&\s*)?(?:[A-Z_]+=\S+\s+)*(?:npm|npx|yarn|pnpm|node|python3?|pytest|go|cargo|mocha|jest|vitest|\.venv/bin/python)\b")


def _walk(root: Path, depth: int = 3):
    """Directories under root (root first), at most `depth` levels down, without dependency and cache folders."""
    stack = [(root, 0)]
    while stack:
        d, n = stack.pop(0)
        yield d
        if n < depth:
            try:
                kids = sorted(k for k in d.iterdir() if k.is_dir() and k.name not in SKIP and not k.name.startswith("."))
            except OSError:
                continue
            stack.extend((k, n + 1) for k in kids)


def _package(d: Path) -> dict | None:
    try:
        data = json.loads((d / "package.json").read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _cd(root: Path, d: Path) -> str:
    rel = os.path.relpath(d, root)
    return "" if rel == "." else f"cd {shlex.quote(rel)} && "


def js_test_files(root: Path) -> list[Path]:
    out = []
    for name in ("tests", "test", "__tests__", "spec"):
        base = root / name
        if base.is_dir():
            out += [p for p in base.rglob("*") if p.is_file() and JS_TEST.search(p.name) and not (set(p.parts) & SKIP)]
    return out


def from_test_plan(plan: str | None) -> str | None:
    """A command the tester wrote in the test plan ("Run: `npm test`"), when it starts with a known tool."""
    for m in re.finditer(r"(?im)^\s*[-*]?\s*(?:\*\*)?(?:command|run(?: the)? tests?|how to run|run)(?:\*\*)?\s*:?\s*`([^`\n]{3,200})`", plan or ""):
        cmd = m.group(1).strip()
        if SAFE_START.match(cmd) and re.search(r"test|mocha|jest|vitest|pytest", cmd):
            return cmd
    return None


def detect(root: Path, override: str = "", plan: str | None = None) -> str | None:
    """The command that runs the project's tests (from the project root), or None.
    Order: the user's own command; a package.json with a real "test" script (root first, then sub-folders); go.mod / Cargo.toml; Python tests; JavaScript tests with mocha, jest
    or vitest installed somewhere in the project (NODE_PATH points at that node_modules so tests outside it can still require their packages); a command named in the test plan."""
    if override.strip():
        return override.strip()
    dirs = list(_walk(root))
    for d in dirs:                                                           # npm test script
        scripts = (_package(d) or {}).get("scripts") or {}
        script = scripts.get("test") if isinstance(scripts, dict) else None
        if isinstance(script, str) and script.strip() and not PLACEHOLDER.search(script):
            return f"{_cd(root, d)}npm test --silent"
    for name, cmd in (("go.mod", "go test ./..."), ("Cargo.toml", "cargo test")):
        d = next((x for x in dirs if (x / name).exists()), None)
        if d:
            return f"{_cd(root, d)}{cmd}"
    py = ".venv/bin/python" if (root / ".venv/bin/python").exists() else "python3"
    tests = root / "tests"
    if (tests.is_dir() and any(tests.rglob("*.py"))) or (root / "pyproject.toml").exists() or (root / "pytest.ini").exists():
        return f"{py} -m pytest -q"
    files = js_test_files(root)
    if files:
        best = None                                                           # (the folder that holds the runner, which runner)
        for d in dirs:
            pkg = _package(d) or {}
            deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
            for r in RUNNERS:
                if r in deps or (d / "node_modules" / ".bin" / r).exists():
                    if best is None or (d / "node_modules" / ".bin" / r).exists() and not (best[0] / "node_modules" / ".bin" / best[1]).exists():
                        best = (d, r)
        if best:
            d, r = best
            base = root / ("tests" if (root / "tests").is_dir() else "test")
            rel = os.path.relpath(base, d)
            glob = f"{rel}/**/*.test.js"
            env = "NODE_PATH=\"$PWD/node_modules\" " if d != root else ""
            run = {"mocha": f'mocha "{glob}"', "jest": f"jest --rootDir={shlex.quote(os.path.relpath(root, d))}", "vitest": f"vitest run --root {shlex.quote(os.path.relpath(root, d))}"}[r]
            return f"{_cd(root, d)}{env}npx --no-install {run}"
    return from_test_plan(plan)


def explain_missing(root: Path) -> str:
    """Why nothing was found, in words the user can act on."""
    tests = [str(p.relative_to(root)) for p in js_test_files(root)][:3]
    seen = tests and f" Test files exist ({', '.join(tests)}{', ...' if len(js_test_files(root)) > 3 else ''}) but no runner (mocha, jest or vitest) is installed or listed in a package.json."
    return ("No way to run the tests was found: no package.json with a \"test\" script, go.mod, Cargo.toml or Python tests." + (seen or "")
            + " Fix: set the test command in Settings (for example `cd src && npx mocha ../tests`), or run Testing again so the tester adds a test script and installs the runner.")


DEPLOY_START = re.compile(r"^(?:cd\s+[\w./-]+\s*&&\s*)?(?:docker|docker-compose|podman|make|npm|npx|yarn|pnpm|bash|sh|\./[\w./-]+\.sh)\b")


def deploy_command(root: Path, doc: str | None) -> str | None:
    """How the project is deployed: the line `Deploy: \`<command>\`` of the deployment document when it starts with a deployment tool, else what the files say (a compose file, a deploy script,
    a `deploy` target in a Makefile or script in package.json). None when there is nothing."""
    for m in re.finditer(r"(?im)^\s*[-*]?\s*(?:\*\*)?deploy(?:ment command)?(?:\*\*)?\s*:?\s*`([^`\n]{3,200})`", doc or ""):
        cmd = m.group(1).strip()
        if DEPLOY_START.match(cmd):
            return cmd
    for d in _walk(root, 1):
        for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            if (d / name).is_file():
                return f"{_cd(root, d)}docker compose up -d --build"
        if (d / "deploy.sh").is_file():
            return f"{_cd(root, d)}bash deploy.sh"
        mk = d / "Makefile"
        if mk.is_file() and re.search(r"^deploy\s*:", mk.read_text(errors="replace")[:20000], re.M):
            return f"{_cd(root, d)}make deploy"
        scripts = (_package(d) or {}).get("scripts") or {}
        if isinstance(scripts, dict) and isinstance(scripts.get("deploy"), str) and scripts["deploy"].strip():
            return f"{_cd(root, d)}npm run deploy"
    return None


def deploy_files(root: Path) -> list[str]:
    """The deployment files present (relative paths): what Prepare deployment should have made."""
    names = ("Dockerfile", ".dockerignore", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", ".env.example", "deploy.sh")
    out = []
    for d in _walk(root, 1):
        for n in names:
            if (d / n).is_file():
                out.append(str((d / n).relative_to(root)))
    return out
