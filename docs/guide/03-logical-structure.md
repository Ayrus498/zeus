---
title: "3. Logical structure"
aliases: ["Logical structure", "03-logical-structure"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 3. Logical structure

> [!abstract] In short
> Thin clients, one authoritative backend, and a layered set of Python packages whose import rules are enforced by a test. State lives in your folders; the database is only an index.

How Zeus-Agent is divided, which part may use which, and where each responsibility lives. File-level detail is in [Project structure](../STRUCTURE.md); this chapter is the mental model.

## The three tiers

```mermaid
flowchart TB
    subgraph Clients["Clients (thin: render and ask, never decide)"]
        W["Desktop window<br/>Tauri + React"]
        C["Terminal app<br/>zeus --cli"]
        E["End-to-end tests<br/>Playwright / pty"]
    end
    subgraph Backend["Backend (the only authority)"]
        API["api: REST + WebSockets"]
        ORCH["orchestrator: staged pipeline"]
        AG["agents: loop, missions, Auto routing"]
        TC["toolchain: tools, permissions, sandbox, checkpoints"]
        WS["workspace: projects, sessions, runtime, event log"]
        MEM["memory"]
        MC["modelconnectors + modelhub"]
        SYS["system + core"]
    end
    subgraph World["The outside"]
        OL[(Ollama)]
        FS[(Project folders)]
        DB[(SQLite index)]
        SB[bubblewrap]
    end
    W --> API
    C --> API
    E --> API
    API --> ORCH --> AG --> TC
    API --> WS
    AG --> MC --> OL
    TC --> FS
    TC --> SB
    WS --> DB
    WS --> FS
```

> [!important] Rule of the whole system
> The backend owns every file operation and every authorization decision. A client can only show a request and send an answer.

## The backend packages and their layering

The import rules are enforced by `backend/tests/test_architecture.py`: a change that breaks them fails the test suite. A package may import only the ones listed.

| Package | Responsibility | May import |
|---|---|---|
| `core` | configuration and the SQLite schema | nothing of ours |
| `system` | this computer: device info, live metrics, GPU/RAM, "does this context fit" | (base) |
| `modelconnectors` | the model engine contract and Ollama's client, catalogue, library, loader, downloads | core |
| `modelhub` | which model is best for which job (Arena scores) and what fits this machine | core |
| `memory` | project notes, user memory across projects, the rolling summary of long conversations | core |
| `toolchain` | what an agent can do to a project: the tools, schemas and argument repair, text edits, write guards, the permission engine, the runner, the bubblewrap sandbox, checkpoints | core, memory |
| `workspace` | projects, conversations, the live `SessionRuntime`, the `.zeus` mirror and restore, the event log | core, toolchain |
| `agents` | running a conversation: the loop, skills choice, subagents, learning review, missions, Auto routing, token-budget trimming | core, memory, modelconnectors, system, toolchain, workspace |
| `orchestrator` | the staged development pipeline: stages, state, self-healing, verification, repair, plan check, launch, deployment, child pipelines | agents, core, toolchain, workspace |
| `documents` | document to Markdown conversion in an isolated worker | (isolated) |
| `maintenance` | reset to a fresh installation, uninstall cleanup | |
| `api` | FastAPI app: one router per feature | everything above |
| `cli` | the terminal app | core (it talks to the backend over HTTP) |

> [!tip] Reading the layering
> Read the table top to bottom as the dependency direction. **The orchestrator uses the agent engine, never the other way round**; the API is the only place that knows all of them.

## What each part is for (in one line)

- **Tool engine** (`toolchain/engine.py`): the only code that writes files or runs commands for an agent. It checks arguments against the schema, resolves paths, asks the permission engine, re-checks the file just before writing, and records before/after text.
- **Permission engine** (`toolchain/permissions.py`): modes (read-only, approval, trusted, custom), per-action policy, session grants, path and symlink validation, command classification. Delete always asks.
- **Agent loop** (`agents/engine.py`): sends the conversation and tool schemas to the model, runs the tool calls it returns, feeds results back until it answers without a tool call; with guards for repetition, failed writes, long runs (trimming and summaries).
- **SessionRuntime** (`workspace/runtime.py`): one per open conversation; the single place every event passes (`emit`), which stamps it, writes it to the event log and sends it to the window.
- **Orchestrator pipeline** (`orchestrator/pipeline.py`): runs a stage with its skills, checks the result, fixes it automatically, escalates to a stronger model, verifies by running the real tests, and repairs.
- **Model router and hub** (`agents/router.py`, `modelhub`): Auto mode and the best model per Orchestrator phase, from model metadata, Arena scores and what fits the hardware.
- **Memory and skills** (`memory`, `workspace/skillselect`, learning loop): notes kept across sessions, built-in and user skills chosen per request, a background review that may save a note or a skill.

## The front end

`frontend/src/features/*`: chat, commands, benchmarks, memory, models, maintenance, permissions, projects, terminal, file-explorer, skills, usage, orchestrator. Each feature owns its components and its store slice; `services/api.ts` is the only place that calls the backend; `services/types.ts` holds the shapes.

The Orchestrator screen has three columns:

| Left | Centre | Right (tabs) |
|---|---|---|
| Studio and Pipeline switch, projects and their pipelines, collapsible Skills, runs | The pipeline (phase rail, stage cards, Launch, Deployment) and the conversation (Conversation/Board switch, permissions, sandbox, Auto proceed, Next) | Files (with File / Changes / History), Document, Plan (plan on top, events below), Run (report, models and context, timeline), Usage, Settings |

## Where state lives

| What | Where | Role |
|---|---|---|
| Project files you are working on | your folder | the work itself; edited in place |
| A folder's chat sessions | `<project>/.zeus/chat/sessions/<uid>.json` | source of truth for the conversation |
| The Orchestrator's state, documents index, console, run logs | `<project>/.zeus/orchestrator/` and `<project>/docs/` | source of truth for the pipeline |
| Event logs | `<project>/.zeus/{chat,orchestrator}/events/<uid>.jsonl` | the record of what happened |
| Usage numbers | `<project>/.zeus/*/usage/` | the Token usage window |
| Tool-wide settings, skills, memories | `~/.zeus` | follows you across projects |
| Index of projects, sessions, messages, file changes | SQLite in the data folder | an index; rebuilt from the folders if lost |

Next: [04. The agent flow](04-agent-flow.md).
