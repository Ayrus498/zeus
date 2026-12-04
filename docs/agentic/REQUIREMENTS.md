---
title: "Requirements"
aliases: ["REQUIREMENTS"]
tags: [zeus, zeus/process]
updated: 2026-12-04
---

# Requirements

Owner: **A1 Requirements Analyst**. Consumers: A2 (design), A3 to A6 (implementation), A7 and A9 (verification), A10 (docs).
Each requirement has an id, a testable acceptance criterion, an owner agent and the evidence that verifies it. A requirement
that cannot be tested is rewritten until it can.

## 1. Product vision

Zeus-Agent is a local coding agent for developers who want an assistant that reads, edits and runs code in their own project
with their own models, on their own machine. A model served by [Ollama](https://ollama.com) does the thinking; the Zeus-Agent
backend does every file and command operation behind a permission engine the user controls. It is used from a desktop app
and from a terminal.

**Principles:** local first (no cloud model, no telemetry); the user decides (every write and command is gated); honest
(failures, limits and unverified claims are shown, never hidden); small models must be usable (the agent works around the
habits of 7B to 30B local models).

## 2. Users

| Persona | Need |
|---|---|
| Solo developer on Linux | run a capable assistant offline on a laptop GPU and review every change |
| Privacy-conscious team member | keep code and prompts on the machine |
| Terminal-first developer | the same agent from a shell, in the project folder, without a window |
| Model tinkerer | try, switch and manage many local models and see how they behave |

## 3. Scope

**In scope:** Ubuntu or Debian on amd64, Ollama as the only model backend, a desktop app (Tauri) and a terminal app,
an offline-installable `.deb`.
**Out of scope for now:** cloud model providers, Windows and macOS packages, multi-user servers, a plugin marketplace,
running several agents concurrently in one session (designed for, not built; see [Design](DESIGN.md)).

## 4. Functional requirements

Priority: **M** must, **S** should. Verification evidence names the suite or check in [Testing](TESTING.md).

### Workspace and models
| ID | Requirement and acceptance criterion | Pri | Owner | Evidence |
|---|---|---|---|---|
| FR-01 | **Projects.** Add an existing folder or create an empty one, switch between projects, remove a project from the list without touching files. Acceptance: files stay on disk after removal; recent projects survive a restart. | M | A3, A4 | `test_api.py`, `test_zeusdir.py` |
| FR-02 | **Ollama integration.** Discover installed models dynamically (none hard-coded), show connection status and version, let the user set the endpoint, choose a model and a context window. Acceptance: with Ollama stopped the UI explains how to start it; models appear as soon as they are installed. | M | A3, A4 | `test_api.py`, `test_models_library.py` |
| FR-03 | **Model management.** Browse a curated, searchable model guide grouped by family, with purpose, examples and live details from ollama.com; download with progress, unload, and uninstall installed models with a confirmation. Acceptance: uninstalling removes only the chosen model; an in-progress download cannot be uninstalled. | S | A3, A4 | `test_model_details.py`, `test_models_library.py` |
| FR-03a | **The whole Ollama library.** Every family on ollama.com/library is listed in the Models window (not only the curated guide), searchable together with community models, each with description, capabilities, sizes, an `ollama pull` command and a Download button per version. Acceptance: a model that exists only in the public library (for example `ornith`) can be found, opened and pulled; community models are marked with a warning; only the typed search text is sent to ollama.com; with no network the last copy is shown. | S | A3, A4 | `test_library.py`, `modelGroups.test.ts`, `scripts/manual/models_library_check.py` |
| FR-04 | **Auto model mode.** Optionally pick a coding or a reasoning model per prompt from the installed models, with a stated reason, avoiding needless reloads. Acceptance: reasoning-only models run without tools; pins override scoring. | S | A3 | `test_auto_router.py` |

### The agent
| ID | Requirement and acceptance criterion | Pri | Owner | Evidence |
|---|---|---|---|---|
| FR-05 | **Agent loop with nine tools** (list, read, search, create, edit and delete files, run a command, git status and diff). Acceptance: arguments are validated against a schema; the loop is bounded by a step limit; the model is told when an action is denied and must adapt. | M | A3 | `test_agent.py`, `test_tools.py` |
| FR-06 | **Tool-call fallbacks for small models.** Accept tool calls printed as text, repair almost-valid JSON, save a file the model printed instead of creating it, reject fabricated tool results. Acceptance: a reply that prints one large file is saved through the normal approval path. | M | A3, A9 | `test_rescue.py`, `test_agent.py`, real-model runs |
| FR-07 | **Run means run.** When the user says run, execute or launch a file, the agent executes it (`./name`, `python3 file.py`) and does not just read it. Acceptance: "run the swap.out and print the output" runs `./swap.out`; "show me what is inside" still reads it. | M | A3, A9 | real-model runs (3 of 3), prompt tests |
| FR-08 | **Missions.** Attach a Markdown document that becomes a verified objective: the agent works in rounds until each acceptance criterion is met with evidence, stalls, is stopped or reaches the round limit. Acceptance: exit codes and files on disk overrule the reviewer's opinion. | S | A3, A4 | `test_mission.py` |
| FR-09 | **Document attachments.** Convert PDF, Word, PowerPoint, Excel and similar files to Markdown locally and attach the result. Acceptance: conversion has no network access; unsupported or oversized files are rejected with a clear message. | S | A3, A4 | `test_convert.py` |

| FR-05a | **Agent orchestration tools.** `todo` (a plan the agent keeps and the pages show), `clarify` (one to five questions with up to four choices and free text), `execute_code` (a script calling the project tools as functions) and `delegate_task` (up to three parallel subagents with role-limited tools). Acceptance: every tool call a script or subagent makes passes the same permission checks as a direct call; a subagent cannot ask, plan, remember or delegate; a script sees no secrets from the app's environment and is bounded in calls, time and output. | S | A3, A4, A5 | `test_orchestration_tools.py`, e2e orchestration case |
| FR-05c | **Orchestrator conversation and Debug prompt.** Request, feedback, change requests and debug reports go through one prompt box (a small model, rules or a /command decides which) and are messages in one conversation beside the pipeline, which stays visible in the centre while the phases run; the skills the agents used are listed in the left panel. The user reports an error or a concern in the Orchestrator and a debugger agent investigates, fixes and re-runs the tests. Acceptance: the report is sent with the request, the last launch output and test results and the earlier reports; every change passes the permission checks; the outcome (cause, files, tests) is kept in `docs/debug-log.md`; only one run at a time; a failed Launch pre-fills the report. | S | A3, A4 | `test_debug.py`, e2e Orchestrator case |
| FR-05d | **Obsidian documents and Doxygen comments.** The pipeline's documents are Obsidian Markdown (properties, wikilinks that resolve, callouts, Mermaid) with an index note, and can be opened in Obsidian; the implementation phase and the debugger write Doxygen comments. Acceptance: every wikilink in the generated documents points at an existing note; a document is normalised once, before review, so approval hashes stay valid; only `obsidian://` addresses are opened. | S | A3, A4 | `test_obsidian.py`, e2e Orchestrator case |
| FR-13a | **Token usage survives a lost database.** Every model call is also stored next to the conversation (`.zeus/chat/usage/`, `.zeus/orchestrator/usage/`); restoring a conversation (or starting the app) rebuilds the Token usage window's data. Acceptance: with the database deleted the per-call data, summaries and graphs of every conversation come back; a damaged file line never discards earlier lines. | M | A3 | `test_usagefiles.py` |
| FR-05b | **Learning loop.** After real work, a solved error or a correction, a background review keeps notes, a new skill or a fix to a skill and says so. Acceptance: it never delays the answer, passes the memory and skill checks, writes nothing in read-only mode, and can be turned off. | S | A3, A4 | `test_learning.py`, e2e orchestration case |

### Control and safety
| ID | Requirement and acceptance criterion | Pri | Owner | Evidence |
|---|---|---|---|---|
| FR-10 | **Permissions.** Modes read only, approval (default), trusted and custom, enforced by the backend. Acceptance: no write or command runs without an allowed decision; deletes always ask; path traversal and symlink escapes are rejected; a rejected or unanswered request never executes. | M | A3, A8 | `test_permissions.py`, `test_tools.py` |
| FR-11 | **Inline approval.** Each write or command appears in the conversation with its diff or exact command and the choices reject, approve for session, approve once. Acceptance: the same flow works in the terminal app. | M | A4, A5 | UI and pty checks |
| FR-12 | **Terminal and history.** Streaming command output with exit codes, a timeout, cancellation that kills the process group, and a history of executions. | M | A3, A4 | `test_runner.py` |
| FR-13 | **Session memory.** Conversations persist in SQLite (an index) and are kept in their folder's `.zeus/chat/` or `.zeus/orchestrator/` (`~/.zeus/chat/<id>/` when they have no folder), with `~/.zeus/settings.json` for the tool's settings so they reload even if the database is lost. Acceptance: files under `.zeus/` are treated as untrusted input and the agent cannot modify them. | M | A3 | `test_zeusdir.py` |

### Desktop and terminal experience
| ID | Requirement and acceptance criterion | Pri | Owner | Evidence |
|---|---|---|---|---|
| FR-14 | **Terminal app (`zeus --cli`).** A full-screen app in the current folder with a pinned prompt box, slash commands (`/settings`, `/ollama-model`, `/ollama-ctx`, `/permissions`, `/project`, `/shell`, `/mission`, `/fold` and more), organised answer and command-output cards, inline approvals and foldable prompts. Acceptance: shell output is always shown; the prompt stays at the bottom while output scrolls above. | M | A5 | `test_cli.py`, pty runs with a real model |
| FR-15 | **Launch behaviour.** `zeus` opens the desktop app and gives the terminal back: the app runs in its own session, survives closing that terminal, and logs to `~/.local/share/zeus/zeus.log`. `zeus --cli` opens the terminal app (`-cli`, `cli` and the old `-code` also work). `zeus --foreground` keeps the app attached. Launching from the desktop menu (no terminal) runs in-process. Debug builds stay attached. Acceptance: see the checks in [Testing](TESTING.md#7-shell-and-launcher). | M | A6 | Rust unit test; release binary under a pseudo-terminal and a virtual display |
| FR-16 | **Scrolling while generating.** The reader can scroll up in the conversation, in a command's output and in a streaming code block while text is still arriving, and the view stays where they put it. Following the newest content resumes when they scroll back to the end or press "Jump to latest"; sending a message always goes to the end. Acceptance: in a real browser, with a streaming answer, a wheel scroll up holds for at least 5 s while the content grows. | M | A4 | `stickScroll.test.ts` (8 tests); `scripts/manual/scroll_check.py` |
| FR-17 | **Settings, About and usage.** A settings menu (models, endpoint, current model, installed models, about with version, founder, platform and device information) and live GPU, VRAM, CPU and RAM usage. | S | A3, A4 | `test_about.py`, UI checks |
| FR-18 | **Packaging and release.** One `.deb` installs offline (bundled wheels), creates the Python environment, installs `zeus` and `zeus-cli`, and a desktop entry named Zeus-Agent. Acceptance: version numbers agree everywhere; the package's checksum is recorded in the release notes. | M | A6, A10 | `packaging/build-deb.sh`, package inspection |
| FR-19 | **Orchestrator benchmark with real local models.** `make bench-orchestrator MODELS=… SPECS=…` takes five small specs (a CLI tool, a pure-logic library, a FastAPI endpoint with SQLite, a front-end component, a bug fix on a repo with a failing test) through the Orchestrator on 2 to 3 real Ollama models, N = 3 runs per (spec, model), each in a fresh `ZEUS_HOME`, `ZEUS_DATA_DIR` and project, through the UI's API with auto-proceed and a logged auto-approver, capped at 45 minutes and 150 agent steps (a cap hit is a failure). Each run is scored independently (hidden tests in a clean environment, lint, type check, required files, whether the agent's "tests pass" claim is true) and recorded in `docs/benchmark/runs/<run-id>.json`; `docs/benchmark/results-<date>.md` has the pass rate per model, a row per (spec, model) and the tolerance between two runs. Acceptance: a run the agent reports as passing is a failure when the hidden tests fail; no run writes to the owner's `~/.zeus` or outside its temporary folder; nothing is committed or pushed; the real-model runs stay out of the normal pytest run. | S | A7, A9 | `backend/tests/bench/`, [Orchestrator benchmark (FR-19)](../benchmark/README.md) |
| FR-20 | **Child pipelines under path locks.** Only the Orchestrator's own agent starts a second concurrent pipeline in a project (`spawn_pipeline`); a person cannot create one (no route, no button); a new request in a project that has work is a change request. A child has its own documents, state, run log and conversation, a write set it cannot write outside (enforced in the tool engine), and returns a result object to its parent. A backend lock manager keeps one table of active write sets per project (`.zeus/orchestrator/locks.json`): an overlap on normalised paths queues the child with the reason, locks are released when the child ends or its process is gone. Parallel children get their own git worktree and branch `zeus/<parent>/<child>` (the first may use the project folder; without git they run one at a time). Caps: depth 1, 4 children per request, 2 running per project. The parent's merge step is an approval point: it merges passing children in plan order, stops at a conflict and tells the owner, and never commits to the owner's branch or pushes. Acceptance: overlapping write sets never run at the same time; disjoint ones run in parallel in distinct worktrees; a write outside the write set is refused and logged; a child cannot spawn; a killed backend leaves no lock and the child is marked failed; a conflict stops the merge. | M | A3, A4 | `backend/tests/orchestrator/test_children.py` |
| FR-21 | **Sandboxed commands for the Orchestrator.** Every command the Orchestrator runs (tests, builds, the launch command, `execute_code` scripts) runs inside a bubblewrap sandbox: the project folder read-write (its `.git` read-only, its `.zeus` hidden), the system and the toolchains read-only, a fresh `/tmp` and a HOME inside it, no owner home, no `~/.zeus`, an allow-listed environment, no network. A dependency install may reach only the package registries (pip, npm, cargo, go), through an allow-listing proxy on a unix socket; Launch publishes just the server's port to the owner's browser. Per command: timeout (process group killed), memory and process limits, output cap. It fails closed: when the sandbox cannot start the command does not run and the stage stops with how to fix it; only the owner's setting (`sandbox: off`, `ZEUS_SANDBOX=off`) selects the old gated runner. The permission engine still comes first. The run log records the backend, the network mode and every denied access as a finding. Acceptance: a read of `~/.ssh/id_rsa` fails and is logged; an outbound request fails offline and succeeds in a dependency install to an allowed host; `../outside.txt` cannot be written; the existing tests pass with it on; with bubblewrap missing the stage stops with the install command. Out of scope: the chat's agent and `/shell`, the terminal panel, deployment (they are direct owner actions or need the Docker socket); Windows and macOS. | M | A8, A3 | `backend/tests/toolchain/test_sandbox.py`, `backend/tests/orchestrator/test_sandbox_stage.py` |

## 5. Non-functional requirements

| ID | Requirement | Measure |
|---|---|---|
| NFR-01 | **Privacy.** No telemetry; the only network traffic is to the configured Ollama endpoint and, on request, ollama.com for the model library, model details and the search text the user types in the Models window. | code review; no other outbound calls in `backend/app` |
| NFR-02 | **Safety by construction.** Mutating tools cannot bypass the permission engine; backend enforcement does not depend on the UI. | `test_permissions.py`, security review (A8) |
| NFR-03 | **Responsiveness.** The UI stays usable while tokens stream; scrolling, typing and approving are never blocked by generation. | browser check (FR-16) |
| NFR-04 | **Resilience.** The backend recreates a deleted database and restores state from `.zeus/`; a failed detached launch falls back to running in the terminal. | `test_zeusdir.py`, launcher checks |
| NFR-05 | **Portability.** Ubuntu or Debian amd64, Python 3.10 or newer, no network needed to install. | package inspection |
| NFR-06 | **Testability.** Every requirement above has a named check; new behaviour ships with a test that fails without it. | gate G5 |
| NFR-07 | **Maintainability.** Backend packages have single responsibilities (see [Design](DESIGN.md)); shared contracts change through a design note. | review (G4) |
| NFR-08 | **Honest reporting.** Status documents state what was verified and what was not. | `DEVELOPMENT_STATUS.md` |
| NFR-09 | **Licence.** MIT. | `LICENSE` |

## 6. Constraints and assumptions

* Local models vary widely in quality: 7B models may not converge on large tasks (recorded in `DEVELOPMENT_STATUS.md`), so the
  product reports honestly instead of promising results.
* The Tauri webview does not support native `confirm()`, so confirmations are in-app dialogs.
* The backend listens on `127.0.0.1:8765` by default (`ZEUS_PORT`).

## 7. Traceability

| Requirement | Design section | Code | Tests |
|---|---|---|---|
| FR-05 to FR-07 | DESIGN §4.1 | `backend/app/agents/`, `toolchain/` | `test_agent.py`, `test_tools.py`, `test_rescue.py` |
| FR-05a, FR-05b | DESIGN §4.1 | `toolchain/orchestration.py`, `agents/learning.py`, `orchestrator/` | `test_orchestration_tools.py`, `test_learning.py`, `test_orchestration_upgrade.py` |
| FR-10, FR-11 | DESIGN §4.2, §6 | `backend/app/toolchain/permissions.py`, `frontend/src/features/permissions/` | `test_permissions.py` |
| FR-13 | DESIGN §4.5 | `backend/app/workspace/zeusdir.py` | `test_zeusdir.py` |
| FR-14 | DESIGN §4.6 | `backend/app/cli/` | `test_cli.py` |
| FR-15 | DESIGN §4.7 | `src-tauri/src/main.rs`, `lib.rs` | Rust unit test, launcher checks |
| FR-16 | DESIGN §4.4 | `frontend/src/lib/stickScroll.ts`, `hooks/useStickScroll.ts` | `stickScroll.test.ts`, `scripts/manual/scroll_check.py` |
| FR-18 | DESIGN §7 | `packaging/`, `src-tauri/tauri.conf.json` | build script |
| FR-19 | ORCHESTRATION §10 | `scripts/bench/`, `docs/benchmark/` | `backend/tests/bench/test_bench.py`, `make bench-orchestrator` |
| FR-20 | ORCHESTRATION §5, §6, §7 | `orchestrator/{locks,children,spawner,gitwork}.py`, `toolchain/writeset.py`, `api/routes/orchestrator/` | `test_children.py` |
| FR-21 | DESIGN §6 (safety) | `toolchain/{sandbox,sandbox_net,sandbox_forward,runner,engine}.py`, `orchestrator/{pipeline,smoke}.py`, `api/routes/orchestrator/` | `test_sandbox.py`, `test_sandbox_stage.py` |

## 8. Definition of ready for a requirement

* It has an id, one sentence of intent and an acceptance criterion a stranger could check.
* The owner agent and the verifying check are named.
* Open questions are answered by the repository owner, not assumed.

## 9. Open questions

* Zeus-Agent is focused on Ollama. If another provider is ever added, which one should the connector contract (`modelconnectors/base.py`) target first?
* Should the terminal app and the desktop app share one conversation list at the same time, or only after a restart?
