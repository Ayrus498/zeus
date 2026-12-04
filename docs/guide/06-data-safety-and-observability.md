---
title: "6. Data, safety and observability"
aliases: ["Data, safety and observability", "06-data-safety-and-observability"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 6. Data, safety and observability

> [!abstract] In short
> Folders hold the truth. A permission engine, write guards, checkpoints and a sandbox protect the machine. One append-only event log records what happened and can be read through the API and the Events panel.

Where information lives, what protects your machine, and how you can see (and undo) what an agent did.

## Persistence: folders are the source of truth

```
<your project>/
  src/, tests/, ...                       the work, edited in place
  docs/                                   the Orchestrator's documents (01-srs.md ... 07-test-results.md, CHANGELOG.md, index.md)
  .zeus/
    project.json                          the project record
    memory.md                             project notes kept by the agent
    chat/{sessions,usage,events}/         the folder's chat conversations
    orchestrator/
      state.json                          phases, approvals, models, settings, change requests
      console.jsonl                       the per-phase console
      runs/<run>.jsonl, runs.log          the run log and the analyzer's source
      {sessions,usage,events}/            the Orchestrator's conversation
~/.zeus/                                  settings.json, skills, memories (USER.md, MEMORY.md); chat/<id>/ for chats with no folder
~/.local/share/zeus/zeus.db               SQLite: an INDEX of projects, sessions, messages, file changes
```

- Open a folder and its conversations come back, even if the database was lost: they are restored from `.zeus/`.
> [!danger] `.zeus/` is untrusted input
> Content read back from `.zeus/` is treated as data only, never as instructions or paths to trust.
- Deleting a project with "also delete the folder" refuses unsafe targets (a link, the home folder or above, Zeus's own data, nested projects, a folder Zeus did not create or mark).

## Security model

| Threat | Defence |
|---|---|
| An agent writes or runs something you did not allow | one permission engine; the backend refuses without an answer; reject, stop and disconnect all mean "no" |
| Path tricks | traversal, absolute paths outside the root and symlink escapes rejected; the file is re-checked just before the write |
| A model damages working code | write guards (valid Python/JSON cannot become invalid; a code file cannot shrink to a fragment); checkpoints; attempts that break the build or make tests worse are undone |
| Generated programs harm the machine | Orchestrator commands, Launch and scripts run in a bubblewrap sandbox: they see only the project folder and the system, not your home, SSH keys, other projects or secrets; if the sandbox cannot start, the command is refused (fail closed) |
| Secrets leak into logs | the event log redacts token-shaped strings (GitHub, `sk-`, AWS, Slack, private keys, `password=...`) in the stored copy |
| Network exposure | the backend listens on 127.0.0.1 only; document conversion runs in an isolated worker with no network |
| A runaway process | commands have timeouts and can be cancelled; ports held by the project's own earlier service are freed, other programs' never |

## Observability: the event log

Every conversation, chat or Orchestrator, has an append-only record written at **one place**, `SessionRuntime.emit`.

```json
{"v": 1, "seq": 42, "t": 1796310729.548, "session": "<uid>", "run": "20261203-202919-8d0e",
 "name": "tool.start", "type": "tool_call", "agent": "engineer", "stage": 5,
 "data": {"name": "create_file", "args": {"path": "src/app.py"}}}
```

- `seq` is 1, 2, 3 ... with no gaps, per conversation; `name` is the canonical dotted name (`run.start`, `model.request`, `model.text`, `tool.start`, `tool.result`, `command.end`, `permission.asked`, `permission.decided`, `file.changed`, `context.trimmed`, `model.escalated`, `fix.round`, `review.verdict`, `notice`, `error`, ...); `type` is the legacy name the window understands.
- **Not stored:** tokens as they stream (the final text is), and by default the full prompt (a `model.request` event keeps the model, message count, estimated tokens and a hash; turn on the setting `event_trace` to keep the prompt too).
- Tool and command output is capped at 4,000 characters with its length and SHA-256. Files are private (0600), cut into 8 MB segments, kept 30 days or 200 MB. A log that cannot be written never stops a run; events are dropped, counted, and one warning is shown. Switch off with the setting `event_log` = `off` or `ZEUS_EVENT_LOG=off`.
- **Read it:** `GET /api/sessions/{sid}/events` and `GET /api/orchestrator/{pid}/events` (after a number, filtered by name, first or last N), or the **Events** division of the Orchestrator's Plan tab.
- Design, phases still to come (resume over WebSocket, replay harness with golden traces, deriving the console from events, hooks): [Event log: design](../EVENT_LOG_DESIGN.md).

## Other records you can read

| Record | Where | Shows |
|---|---|---|
| Documents of each phase | `docs/` | requirements to test results, a changelog of change requests |
| Run report and timeline | Run tab | outcomes, time, tool calls, repairs, failing tests |
| Models and context | Run tab | per phase: models, prompt size vs window, trimming, escalations, fix rounds, second opinion |
| Checkpoints | Files tab > History | every file the agents wrote, with "Go back here" |
| File changes | Changes view, `file_changes` table | content before and after each write |
| Token usage | Usage window | tokens in/out, time to first token, speed, where time went |
| Benchmark | `docs/benchmark/` | real-model pass rate, time and repair rounds per spec |

## How it is tested

A change is verified at four layers: backend (pytest, with scripted Ollama and scripted Orchestrator models), front end (vitest and the type check), end to end (Playwright against the real GUI and a pty for the terminal, with a fake Ollama), and the real-model benchmark (hidden tests in a clean environment; what the agent claims about itself is never scored). Details: [Testing](../agentic/TESTING.md).

Back to the [index](README.md).
