---
title: "Zeus-Agent: architecture, performance and build consolidation plan"
aliases: ["OPTIMIZATION_PLAN"]
tags: [zeus, zeus/history]
updated: 2026-12-04
---

# Zeus-Agent: architecture, performance and build consolidation plan

Status: proposal. Nothing here is implemented yet. Each phase is independent and ends green on the full test suite (`backend` pytest, `frontend` vitest + typecheck, `scripts/e2e`).

## 1. What the repo looks like today (measured)

| Area | Finding | Source |
|---|---|---|
| Backend | 11.2k lines of Python across about 100 modules, already layered by package with an import-rule test (`test_architecture.py`) | `docs/STRUCTURE.md` |
| Largest files | `cli/app.py` (one `Cli` class, graph degree 89), `cli/ui/screen.py` 520, `agents/mission.py` 409 | `wc -l`, graph |
| Backend deps | 7 direct: fastapi, uvicorn, websockets, httpx, markitdown[pdf,docx,pptx,xlsx,xls], prompt_toolkit, rich | `requirements.txt` |
| The heavy dependency | `markitdown[...]` pulls the whole office/PDF stack. It is already isolated in `documents/worker.py` (a subprocess), but it is installed in the same venv as the always-on backend | `documents/worker.py` |
| Frontend | the main JS chunk is 3.5 MB (Monaco editor plus app), plus 84 files in `dist/assets` (one per Monaco language) | `frontend/dist/assets` |
| Package | `.deb` is about 105 MiB. `packaging/wheelhouse` is 105 MB, built from the venv on the build machine | `dist/`, `packaging/` |
| Build system | `packaging/build-deb.sh` (111 lines) and `packaging/build_deb.sh` (3 lines, a differing alias), plus `make-wheelhouse.sh`, `version.py`, `publish.py`. No Makefile, no CI workflow in the repo | `packaging/` |
| Local disk cost | `src-tauri/target` 1.7 GB, `node_modules` 304 MB | `du` |
| Runtime numbers | Measured in `docs/BASELINE.md`: imports are fast (0.13 s CLI, 0.22 s backend); the venv is 414 MB, of which about 220 MB is pandas, onnxruntime and numpy via markitdown | `docs/BASELINE.md` |

## 2. Architecture recommendations

### 2.1 Keep the layering, fix the two places it is weakest

The package graph (`core` at the base, `toolchain`, `agents`, `api` above it, `cli` talking to the backend over HTTP) is sound. Do not restructure it. Two problems stand out in the knowledge graph:

1. **`Cli` is a god class.** `cli/app.py` holds the prompt loop, slash-command dispatch, model setup, settings, permissions, projects and reset. The clustering splits its methods into five communities (CLI Commands, CLI Model Setup, and Communities 51, 79, 91), which is the refactor map. `cli/commands/` already exists with `engines`, `best`, `llamamodels`, `memory`, `reset`, `models`; the move is to finish that job:
   - `cli/app.py` keeps only the loop, `start`/`run`/`loop`, and a dispatch table.
   - each `cmd_*` moves to `cli/commands/<feature>.py` as a function taking the `Cli` context (the pattern `commands/reset.py` already uses).
   - target: `app.py` under 400 lines. Behaviour unchanged, guarded by `tests/cli` and the pty e2e suite.

### 2.2 Make the backend one process with lazy edges

- **Lazy imports (low value, measured).** The backend import already loads none of the document stack (see `docs/BASELINE.md`), so only keep the rule for new code.  Original text: `rich.progress`, `difflib`, `rich.syntax` are already imported inside functions in `cli/app.py`; apply the same rule to `markitdown`, `documents/*` and the `mission` and `arena` modules, so `zeus --cli` and the first window paint do not import them.
- **Defer the document stack.** Split requirements into `requirements.txt` (core) and `requirements-docs.txt` (`markitdown[...]`). The `.deb` installs core in the venv at install time and installs the docs extra on first use of Attach (or as a `Recommends`-style optional step). `documents/service.py` already reports `markitdown_version()`, so "not installed" is an existing, handled state to extend. This removes the largest share of the venv and of the postinst download time.
- **Startup order.** Bring the HTTP server up first, then build `api/context.py` pieces that talk to Ollama (model lists, hardware probe, Arena snapshot) in a background task; routes return "warming up" instead of blocking the port from opening. Needs a measurement first (Phase 0) to confirm it matters.
- **SQLite.** Confirm WAL mode and `synchronous=NORMAL` in `core/database.py`; add indexes only for queries a profile shows are slow. No ORM, no new database.

### 2.3 Frontend: stop shipping Monaco up front

- Load `@monaco-editor/react` with `React.lazy` / dynamic `import()` so the 3.5 MB chunk loads only when the diff or file viewer opens. The chat window then paints from a small shell bundle.
- Restrict Monaco to the languages Zeus can plausibly show (a short allowlist via the Monaco Vite plugin or by importing `editor.api` plus chosen language contributions). The 84 per-language files are an easy cut; keep a plain-text fallback.
- Keep the token-streaming path off React state per token: batch updates with `requestAnimationFrame` (check whether the chat store already does this before changing it).
- Set `build.target` to the WebKitGTK version Tauri uses, so no unneeded transforms or polyfills ship.

### 2.4 Desktop shell

The Tauri shell is already minimal (`tauri`, `serde`, `serde_json`; release profile has `strip`, `lto`, `codegen-units = 1`). Add `panic = "abort"` and `opt-level = "s"` to the release profile and compare binary size and startup before keeping them. No further change recommended.

## 3. Build system consolidation

Goal: one entry point, one place for each rule, reproducible, runnable in CI.

1. **One script name.** Delete `packaging/build_deb.sh` (3-line alias that differs from `build-deb.sh`). Keep `build-deb.sh`, update the README line that mentions the alias.
2. **A single `Makefile` (or `justfile`) at the root** as the only documented interface:
   - `make setup` creates the backend venv and installs frontend deps
   - `make test` runs backend pytest, `vitest`, typecheck
   - `make e2e` runs `scripts/e2e`
   - `make deb` runs the checks, builds the UI, then `tauri build --bundles deb`
   - `make release TAG=subrelease|mainrelease` bumps `VERSION`, builds, publishes
   - `make clean` removes `dist/`, `frontend/dist`, `packaging/wheelhouse`, and with `make distclean` also `src-tauri/target` and `node_modules`
   `build-deb.sh`, `version.py` and `publish.py` stay as the implementation; the Makefile only orders them.
3. **Split `build-deb.sh` by stage** into small functions or sourced files (`check`, `ui`, `shell`, `package`), so a failed stage can be re-run without redoing the rest. At 111 lines this is a tidy-up, not a rewrite.
4. **Wheelhouse out of the repo tree.** `packaging/wheelhouse` (105 MB) is a build product. Done in Phase 1: moved to `build/wheelhouse/` (git-ignored) and make `make-wheelhouse.sh` part of `make deb`. One `build/` directory for all intermediate output makes `clean` trivial.
5. **Pin everything the build consumes.** Add `backend/requirements.lock` (hashes via `pip-compile --generate-hashes` or `uv pip compile`) and use it for the wheelhouse; keep `requirements.txt` as the human-edited range file. Same for `package-lock.json` (already present) and `Cargo.lock`.
6. **CI.** Add one workflow: lint and unit tests on every push; `make deb` plus a checksum on tags. Today the release gate lives only in the maintainer's shell.
7. **Cache rules, not code.** `src-tauri/target` at 1.7 GB is normal for Tauri; cache it in CI, and document `make distclean` for local use.

## 4. Phases

| Phase | Work | Risk | Done when |
|---|---|---|---|
| 0 | Measure: cold start of `zeus --cli` and of the backend, backend RSS idle, `.deb` size, frontend first-paint bundle size. Record in `docs/BASELINE.md` | none | numbers committed |
| 1 | Build: delete the alias script, add the Makefile, move the wheelhouse to `build/`, `.gitignore` update | low | `make deb` produces the same `.deb` as today (compare file list) |
| 2 | Frontend: lazy Monaco, language allowlist, build target | low-medium (UI regression) | e2e suite green; first-paint JS under 500 KB (target to confirm in Phase 0) |
| 3 | Backend lazy imports and `requirements-docs.txt` split, deferred docs install | medium (postinst, offline installs) | install on a clean VM works; Attach still converts after first-use install |
| 4 | Split `Cli` into `cli/commands/*` | medium (large mechanical move) | `app.py` under 400 lines; `tests/cli`, pty e2e and `test_architecture.py` pass unchanged |
| 5 | Lockfile with hashes, CI workflow | low | CI builds a `.deb` from a tag |

## 5. Targets (to be confirmed or revised by Phase 0)

- `.deb`: smaller than today's 105 MiB by moving the document stack out of the default install. Exact saving unknown until measured.
- Main JS chunk: from 3.5 MB to a shell bundle plus an on-demand editor chunk.
- `app.py`: 1,302 lines to under 400.
- Build: one command (`make deb`) from a clean checkout; no duplicate scripts; intermediates in one `build/` directory.

## 6. Open decisions for the owner

1. Is the document converter acceptable as an install-on-first-use extra, or must the `.deb` work fully offline?
2. Is CI wanted (GitHub Actions), or is the release gate staying local?
3. Is Linux-only packaging the scope, or should the Makefile leave room for other bundles Tauri can build?
