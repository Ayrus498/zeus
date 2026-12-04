---
title: "2. Technology stack"
aliases: ["Technology stack", "02-technology-stack"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 2. Technology stack

> [!abstract] In short
> A Tauri window around a React UI, a Python FastAPI backend on loopback, Ollama for models, folders as the source of truth with SQLite as an index, bubblewrap for isolation, and four test layers. Packaged as one self-contained `.deb`.

What Zeus-Agent is built from, and why each piece is there. Versions are the ones in `frontend/package.json`, `backend/requirements.txt`, `src-tauri/Cargo.toml` and `VERSION` (0.2.1) at the time of writing; the files are the source of truth.

## At a glance

```mermaid
flowchart LR
    subgraph Desktop["Desktop app (one .deb)"]
        T[Tauri 2 shell<br/>Rust] --> UI[React 19 + TypeScript UI<br/>Vite, Tailwind, zustand, Monaco]
    end
    UI -- "REST + WebSocket<br/>127.0.0.1:8765" --> B[FastAPI backend<br/>Python, uvicorn]
    CLI[Terminal app zeus --cli<br/>prompt_toolkit + rich] -- "same REST + WebSocket" --> B
    B --> O[(Ollama<br/>local models)]
    B --> S[(SQLite index)]
    B --> F[(Project folders<br/>source of truth)]
    B --> X[bubblewrap sandbox<br/>commands, Launch]
```

## By layer

### Shell: Tauri 2 (Rust)
- Opens the native window (WebKitGTK on Linux) and starts and stops the backend process. It does **no** product logic: no file access, no permissions.
- Gives the app a small footprint compared with Electron, and a second window for the Token usage view.
- Why: native window and installer without bundling a browser engine.

### Front end: React 19, TypeScript, Vite, Tailwind CSS 4, zustand
- **React + TypeScript** for the UI; **Vite** for dev server and build; **Tailwind** and **Radix UI** primitives (dialog, select) with `class-variance-authority` for styling.
- **zustand** for client state (`stores/app`), kept small: the backend is the source of truth.
- **Monaco editor** (lazy loaded) for the file and diff viewer; **react-markdown + remark-gfm + highlight.js** to render answers and code.
- **lucide-react** icons. **vitest** for unit tests.
- The same UI runs in any browser (`http://localhost:1420`), which is how the end-to-end tests drive it.

### Backend: Python, FastAPI, uvicorn, websockets, httpx
- **FastAPI** exposes REST routes (one router per feature) and two WebSockets: `/ws/sessions/{id}` (a conversation's live events) and `/ws/terminal/{pid}` (a project terminal).
- **uvicorn** serves it on `127.0.0.1:8765` only (nothing listens on the network).
- **httpx** talks to Ollama (streaming `/api/chat`, `/api/tags`, `/api/ps`, `/api/generate` to preload models).
- The agent loop, tools, permission engine, Orchestrator, memory and model selection are all plain Python packages (see [03](03-logical-structure.md)).

### Terminal app: prompt_toolkit + rich
- `zeus --cli` is a client of the same backend: slash-command menu, answer cards with Markdown, permission cards, resume of the desktop conversation.

### Models: Ollama
- Every model runs locally through Ollama; nothing is hard-coded. Zeus reads each model's own metadata (tool and thinking capability, recommended sampling parameters, context length) and shapes requests per model family.
- **Model hub**: Arena scores say which model is good at which job; a hardware-fit check (GPU, VRAM, RAM) says whether it will run here. **Auto** mode combines both per prompt.

### Storage: folders first, SQLite as an index
- A project's conversations, Orchestrator state, run logs, usage and event logs live in `<project>/.zeus/`. Chats without a folder live in `~/.zeus/chat/<id>/`. Tool-wide settings, skills and memories live in `~/.zeus`.
- **SQLite** (`~/.local/share/zeus/zeus.db`) indexes projects, sessions, messages, and the `file_changes` table (every write with content before and after). If the database is lost, conversations are restored from the folders.

### Safety: permission engine and bubblewrap
- The **permission engine** (`toolchain/permissions.py`) validates paths (no traversal, no symlink escape), classifies commands, and asks you when policy says ask.
- **bubblewrap (`bwrap`)** isolates the Orchestrator's commands (tests, builds, Launch, scripts): they see only the project folder and the system, not the home folder, SSH keys or other projects. Overhead is measured in `docs/benchmark/sandbox-overhead.md`.

### Documents and tools
- **MarkItDown** (Microsoft) converts PDF, Word, PowerPoint, Excel, HTML, EPUB and more into Markdown, in an isolated worker with no network.
- **Obsidian**-format notes: the Orchestrator's documents have front matter, tags and an index note, and can be opened as a vault.
- **git** is used for `git_status` / `git_diff` tools and diff views.
- **Docker** is optional: the Deployment step writes a Dockerfile and compose file and builds the image if Docker is installed.

### Testing
| Layer | Tool | What it covers |
|---|---|---|
| Backend | **pytest** | ~1,070 tests: tools, permissions, agent loop (scripted Ollama), Orchestrator (scripted models), API, event log, layering rules |
| Front end | **vitest** + `tsc` | ~210 tests and the type check |
| End to end | **Playwright** (Chromium) + a pty for the terminal, against a **fake Ollama** | 42 cases of the real GUI and CLI |
| Real model | `make bench-orchestrator` | Runs specs through the whole pipeline with a real Ollama model; scoring uses hidden tests in a clean environment |

### Packaging and release
- `packaging/build-deb.sh` runs the backend tests, the end-to-end tests, builds the UI and runs `tauri build --bundles deb`. `VERSION` is the single place a version is decided.
- The `.deb` is self-contained: a bundled wheelhouse and a `postinst` that creates a virtualenv in `/usr/lib/zeus/venv` and installs offline. `prerm` / `postrm` remove it cleanly; **Reset** returns a fresh installation and keeps your files.

## Choices worth knowing

| Choice | Reason |
|---|---|
| Python backend instead of putting logic in Rust | Fast iteration, the Ollama and document ecosystem, the same code serves GUI, terminal and tests |
| Loopback-only HTTP/WebSocket instead of Tauri commands | One protocol for the window, the terminal app and the tests; the window stays a thin client |
| Folders as the source of truth | A project is portable and inspectable; the database can be rebuilt |
| Ollama only (for now) | Fewer moving parts; the model connector has one contract (`modelconnectors/base.py`) so another engine would be a new subpackage |
| MCP planned, not built | A place and rules exist (`backend/app/mcp/README.md`); nothing depends on it yet |

Next: [03. Logical structure](03-logical-structure.md).
