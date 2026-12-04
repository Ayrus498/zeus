---
title: "Project structure"
aliases: ["STRUCTURE"]
tags: [zeus, zeus/architecture]
updated: 2026-12-04
---

# Project structure

How the repository is organised, which package may use which, and where new work goes. The rules in the second section are checked by `backend/tests/test_architecture.py`:
a change that breaks them fails the test suite.

## The repository

```
README.md, RELEASE_NOTES.md, DEVELOPMENT_STATUS.md   what it is, what changed, what was verified (the three documents at the root; everything else is in docs/)
Makefile, setup.sh, VERSION                          one entry point for developing, testing, benchmarking and packaging (`make help`); the one place the version is decided
backend/                                             Python: the backend, the terminal app and their tests
frontend/                                            React + TypeScript: the desktop app's pages
src-tauri/                                           the desktop shell (Rust): the window and the backend's life cycle
packaging/                                           the .deb: build scripts, the bundled Python and wheelhouse, maintainer scripts, launchers
scripts/                                             e2e/ (end-to-end suite), bench/ (the Orchestrator benchmark), manual/ (one-off checks), data/ (data updaters), run-backend.sh
dev/                                                 debug.sh: rebuild and reinstall the package on this computer
docs/                                                ARCHITECTURE.md, STRUCTURE.md (this file), COMMANDS.md, agentic/ (requirements, design, process), benchmark/, examples/, screenshots/
```

Generated, never committed by hand: `build/` (the bundled Python, the wheelhouse), `dist/` (the .deb and its checksum), `e2e-report/`, `frontend/dist/`, `node_modules/`, `src-tauri/target/`, `backend/.venv/`. `graphify-out/` is the output of the graphify tool, not part of the product.

## The map

```
backend/app/                 the backend (python -m app) and the terminal app (python -m app.cli)
  core/                      configuration (config.py) and the SQLite database (database.py)           base layer, imports nothing of ours
  system/                    this computer: device information (about), live metrics, free GPU/RAM and "does this context fit" (hardware), web addresses (web), opening files and terminals (fileops)
  modelconnectors/           the model engines ("connectors") and what they share
    base.py                    the connector contract (what the agent loop and the API depend on); loader.py: loads a model ahead of the first prompt
    downloads.py               download manager (Ollama pulls), progress and cancel
    modelinfo.py               model details: context length, memory, what fits
    ollama/                    provider.py (Ollama's HTTP API), catalog.py (curated guide), library.py (the public library)
  modelhub/                  which model is best for which job: Arena scores and what fits this machine (arena.py, data/arena_snapshot.json)
  toolchain/                 what the agent can do to a project, who allows it, and where commands run
    engine.py                  ToolContext and ToolEngine: the tools themselves (read, create, edit, delete, run, git, remember, memory, search_history, save_skill, skill_patch, todo, clarify, execute_code, delegate_task, spawn_pipeline)
    toolspec.py                the tools' JSON schemas and how a model's call is checked and repaired (loose argument names, a correct example when still wrong)
    codecheck.py               cheap content checks before a write (valid Python/JSON stays valid, a code file is not cut to a fragment)
    checkpoints.py             per-step checkpoints over the recorded file changes: marks, the steps, and the plan to go back to one
    textedit.py                text matching for edit_file (exact, ignoring indentation, nearly) and unified diffs
    writeset.py                write sets: normalised paths, which two overlap, whether a path is allowed (child pipelines)
    permissions.py             modes, policies, session grants, path rules, command classification
    runner.py                  controlled subprocess execution (streaming, timeout, cancel), in the sandbox when it is given one
    sandbox.py                 the bubblewrap sandbox of the Orchestrator's commands (filesystem, environment, limits, fail-closed); sandbox_net.py + sandbox_forward.py: the registry proxy and the published port
    orchestration.py           the pure parts of todo / clarify / execute_code / delegate_task: the plan, the question format, the script prelude, the limits
    toolparse.py               tool calls printed as text by models without native tool calling
  agents/                    running a conversation
    engine.py                  AgentEngine: the loop, history, summaries, repetition and failed-write handling, skill choice, subagents (_delegate), the post-run learning review
    learning.py                the closed learning loop: when a review is due, the review prompt, what it may write
    mission.py                 documents run as goal-driven missions
    router.py                  Auto mode: which model for this prompt (also scores models for the Orchestrator's phases)
    modelprefs.py              per-model request shaping (system prompt folding, text tool protocol, context sizing)
    trimming.py                trims a long run to the model's token budget (keeps the task and latest steps, one line per dropped step)
    usagelog.py, prompts.py, intent.py, rescue.py
  memory/                    what the agent remembers: project_memory.py (notes), user_memory.py (USER.md and MEMORY.md across projects), summary.py (rolling summary of long conversations)
  orchestrator/              the staged development pipeline (domain logic; the HTTP side is api/routes/orchestrator/)
    stages.py                  the seven stages: reads, tools, prompts, templates (the detailed design ends with the work-package plan); deployment and debug are not gated stages
    state.py                   state.json, approvals, pipelines and their stores (a child's worktree), conversation thread
    pipeline.py                runs a stage with its skills, the self-healing loop, verification and repair rounds, the debugger, deployment
    modelchoice.py             the best installed model for each phase (the owner can switch a phase)
    repair.py, testcmd.py, runlog.py, console.py   repair prompts, finding the test/deploy command, the run log and analyzer, the per-phase console
    obsidian.py                Obsidian properties, wikilinks, the index note
    launch.py, smoke.py        how to launch the finished project, and the check that it really starts (in the sandbox)
    review.py, sourcefiles.py  the second opinion on a change request's diff; which files are the project's source (and their fingerprint)
    plancheck.py               the plan check: FR/NFR/TC IDs, acceptance criteria, traceability and test case coverage, found by code after the planning phases
    portguard.py               stops the project's own earlier service that still holds its port before the program starts (never another program's)
    intent.py                  what a message in the one prompt is: request, feedback, change request or error to debug
    children.py, spawner.py, locks.py, gitwork.py   child pipelines: caps and results and the merge; starting, queueing, finishing and recovering them; path locks; worktrees and branches
  workspace/                 projects, conversations and their persistence; the managers own their tables' SQL (activity.py: file changes, executions; eventlog.py: the append-only event log of each conversation); the API layer writes none (tests/test_architecture.py)
    layout.py                  every path: ~/.zeus, <project>/.zeus/{chat,orchestrator}, ~/.zeus/chat/<id>
    projects.py, sessions.py, runtime.py (live event bus), zeusdir.py (the .zeus copies of conversations), usagefiles.py (token usage files), state.py (state.json: where you were)
    agentkit.py                agents (personas) and skills (instructions): Markdown files in <project>/.zeus/{agents,skills} or ~/.zeus/{agents,skills}; built-in skills in builtin_skills/
    skillselect.py, skillgen.py  choosing skills for a request, and the local-model skill writer
  documents/                 attaching documents: conversion to Markdown (service.py, worker.py)
  maintenance/               reset to a fresh installation (reset.py) and uninstall cleanup (cleanup.py)
  mcp/                       MCP, planned (README.md says how it plugs in)
  api/                       HTTP and WebSocket
    main.py                    composition root: create_app() mounts the routers
    context.py                 the shared objects (database, managers, agent, engines) built once
    guards.py, schemas.py      who may call a local-only route; request bodies
    routes/                    one router per feature (a file, or a package when it is large): system, ollama, auto, benchmarks, models, workspace, sessions, memory, documents, maintenance, agentkit, live, browser, usage, files
      orchestrator/            the Orchestrator's API as one module per concern: core (shared: finding a pipeline, the view, models per phase, running a phase), projects, studio, pipelines, parallel (children and merge), launching, deployment, debugging, reports, history (the steps and going back to a checkpoint)
  cli/                       the terminal app: app.py (the Cli and its commands), client.py (HTTP client)
    ui/                        the terminal toolkit (screen, chooser, render, cards, theme, banner, ...)
    commands/                  one module per slash-command feature (best, memory, models, reset, skills)

backend/tests/               mirrors backend/app: tests/<package>/test_*.py (+ packaging/ for the install scripts and version tooling, bench/ for the benchmark in scripts/bench/)
                             shared helpers stay at the top: conftest.py, paths.py, fixtures/
frontend/src/
  features/                  one folder per feature: chat, commands, agentkit, benchmarks, memory, models, maintenance, permissions, projects, skills, file-explorer, terminal, tools (right-pane panels: the Browser), usage (the Token usage window), welcome, orchestrator
                             orchestrator/: the page (OrchestratorView), left panel (OrchSidebar), conversation and its one prompt (Conversation, OrchPrompt), the pipeline (PhaseRail, StageCard, PipelineChildren, Flow), the right pane (RightPane, OrchFiles), the studio (Studio), Launch, Deploy, the sandbox chip
  stores/, services/, lib/, layouts/, components/, hooks/, pages/, types/, __tests__/
src-tauri/                   the desktop shell: window, backend lifecycle
packaging/                   .deb build (build-deb.sh), fetch-python.sh + make-wheelhouse.sh (the bundled Python and every dependency as wheels), version.py, publish.py, debian/ maintainer scripts, launchers
scripts/                     e2e/ (the end-to-end suite), bench/ (the Orchestrator benchmark: specs, hidden tests, scorer, report), manual/ (one-off real-model and browser checks), data/ (data updaters), run-backend.sh
docs/                        ARCHITECTURE.md (how it works), STRUCTURE.md (this file), COMMANDS.md, agentic/ (requirements, design, process, testing), benchmark/ (the benchmark's results), examples/
```

## Who may import whom

```
                 api ──────────────────────────────────────────┐
                  │                                             │
               agents ───────────┬───────────┬────────┐         │
                  │              │           │        │         │
              workspace      modelconnectors  system  memory     │      cli  (talks to the backend over HTTP: imports core only)
                  │              │           │        │         │
              toolchain ─────────┤           │        │         │
                  │              │           │        │         │
                  └──────────────┴─────── core ◄───────┴─────────┘
         leaf packages (core only): documents, maintenance, modelhub, system, memory, modelconnectors
```

| Package | may import |
|---|---|
| `core` | nothing of ours |
| `system`, `documents`, `memory`, `maintenance`, `modelhub`, `modelconnectors` | `core` |
| `toolchain` | `core`, `memory` |
| `workspace` | `core`, `toolchain` |
| `agents` | `core`, `memory`, `modelconnectors`, `system`, `toolchain`, `workspace` |
| `orchestrator` | `agents`, `core`, `toolchain`, `workspace` |
| `mcp` (planned) | `core`, `toolchain` |
| `api` | everything except `cli` |
| `cli` | `core` |

Further rules: no cycles between packages; the connector contract `modelconnectors/base.py` imports no app code (shared code goes in `base.py` or `core/`);
every router in `api/routes/` is mounted in `api/main.py`; tests live in the folder of the package they test. Changing a rule is allowed, but it is a decision:
edit `ALLOWED` in `test_architecture.py` and say why in the commit.

## Where does new work go?

| You want to add | Put it in | Also |
|---|---|---|
| a model engine (vLLM, LM Studio, an OpenAI-compatible server) | `modelconnectors/<name>/provider.py` keeping `base.Connector` | one line in `registry.py`, `tests/modelconnectors/`, run `test_connector_contract.py` against it |
| MCP servers and their tools | `mcp/` (client), a tool-source hook in `toolchain/` | see `mcp/README.md`; permissions apply to every call |
| an agent or skill feature (how they are stored, listed, applied) | `workspace/agentkit.py` (files), `api/routes/agentkit.py` (HTTP), applied per run in `api/routes/live.py` (`make_spec`) | `tests/workspace/test_agentkit.py` |
| a built-in tool | `toolchain/toolspec.py` (the schema) and `toolchain/engine.py` (`t_<name>`), authorise through `permissions.py` | `tests/toolchain/`, a line in the agent prompt (`agents/prompts.py`), the stage tool lists in `orchestrator/stages.py` if stages should have it |
| what the agent learns from its work | `agents/learning.py` (when a review is due, what it may write) | `tests/agents/test_learning.py` |
| the Orchestrator (staged development pipeline with approval gates) | `orchestrator/` (stages, state, pipeline; runs `AgentEngine` with one `AgentSpec` per stage), its API in `api/routes/orchestrator/` (a new endpoint goes in the module of its concern; shared lookups in `core.py`), `frontend/src/features/orchestrator/` | `tests/orchestrator/`, the e2e case |
| parallel work in a project (child pipelines, path locks, worktrees, the merge) | `orchestrator/{children,spawner,locks,gitwork}.py`, `toolchain/writeset.py` for the path rules, the tool in `toolchain/engine.py` | `tests/orchestrator/test_children.py` |
| where commands run (the sandbox) | `toolchain/sandbox*.py`, wired through `ToolContext.sandbox` by `api/routes/orchestrator/core.py` | `tests/toolchain/test_sandbox.py` |
| retrieval over a project or documents (RAG) | `memory/` (index, retrieval) fed by `documents/` (conversion, chunking) | a `remember`-style tool in `toolchain/` |
| an HTTP feature | `api/routes/<feature>.py` (or a package for a large one) with `router(ctx)`, mounted in `api/main.py` | request bodies in `schemas.py`, tests in `tests/api/` |
| a terminal command | an entry in `COMMANDS` in `cli/app.py` and a `cmd_<name>`; its views in `cli/commands/<feature>.py` | `docs/COMMANDS.md` |
| a screen in the desktop app | `frontend/src/features/<feature>/` | API calls in `services/api.ts`, state in `stores/app.ts`, an end-to-end case in `scripts/e2e/cases.py` |
| dashboards | `system/` (data) + `api/routes/` + a frontend feature | |
