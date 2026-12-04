---
title: "Event log: design"
aliases: ["EVENT_LOG_DESIGN"]
tags: [zeus, zeus/architecture, zeus/design]
updated: 2026-12-04
---

# Event log: design

Status: phase 1 built (envelope, registry, writer, wiring in `SessionRuntime.emit`, the setting `event_log`, trace mode); phases 2-5 are proposals. Scope: one append-only, typed record of what happens in every conversation (chat and Orchestrator), written at one place, readable for replay, resume, audit and tests.

## 1. Why

Zeus emits about 35 kinds of events from about 80 call sites (`emit({"type": ...})`), but they only travel to the open window over the WebSocket. What survives is spread over four stores, none complete:

| Store | Holds | Gap |
|---|---|---|
| `messages` table / `sessions/<uid>.json` | the conversation the model is sent | no permission asks, notices, timings, sandbox findings, guard nudges |
| `.zeus/orchestrator/console.jsonl` | the Orchestrator's console, trimmed | Orchestrator only; trimmed to a window; lines, not events |
| `.zeus/orchestrator/runs/<run>.jsonl` | run summary: steps, fixes, repairs | Orchestrator only; chosen fields |
| `file_changes` table | file content before and after | no link to the step that made it |

Much of what was built to compensate for the missing record: checkpoints, the benchmark's "final state" capture, the console file, the run log. A chat that is reloaded mid-run cannot show what it missed. A bug found with a real model cannot be replayed.

Goals: (1) one complete, ordered record per session; (2) resume a client from where it left off; (3) replay a recorded session against a scripted model (golden traces); (4) an audit trail of permission decisions; (5) a stable stream that hooks and evals can subscribe to.

Non-goals: replacing `messages` (it stays the model's input); a database of events; changing what the window receives (the wire format does not change in phase 1); logging prompts by default.

## 2. The envelope

Every event is one JSON line:

```json
{"v": 1, "seq": 42, "t": 1796310729.548, "session": "<uid>", "run": "20261203-202919-8d0e",
 "name": "tool.start", "type": "tool_call", "agent": "engineer", "stage": 5,
 "data": {"name": "create_file", "args": {"path": "src/app.py"}}}
```

- `seq`: integer, 1, 2, 3, ... per session, assigned by the writer. Gap-free in the file. This is what a client resumes from.
- `t`: seconds, wall clock. `run`: the run id when inside a run (Orchestrator run id, or a generated one for a chat run), else absent.
- `name`: the canonical dotted name (below). `type`: the legacy name the window already understands. Both are written; consumers use `name`, the WebSocket keeps sending `type` until the frontends move.
- `data`: the event's own fields, as emitted today (nothing is renamed inside it in phase 1).
- `v`: schema version. Changes are additive (new names, new data fields); a reader ignores what it does not know.

## 3. Names and persistence policy

A registry (`workspace/eventlog.py`, `EVENTS`) maps every legacy `type` to its canonical name and a policy. Unknown types are written as `unknown.<type>` and counted, never dropped.

| Legacy type | Canonical name | Policy |
|---|---|---|
| `run_start` / `run_end` | `run.start` / `run.end` | persist, fsync |
| `model_selected`, `model_loading`, `model_ready` | `model.selected`, `model.loading`, `model.ready` | persist |
| `token` | (none) | ephemeral: sent to the window, coalesced into `model.text` when `assistant_end` arrives |
| `assistant_end` | `model.text` | persist (full text, with `has_tool_calls`) |
| `usage` | `model.usage` | persist (tokens, timings, context size) |
| `tool_call` / `tool_result` | `tool.start` / `tool.result` | persist; `output` capped at 4,000 chars with `length` and `sha256` of the full output (the full output stays in `messages`) |
| `command_start`, `command_output`, `command_end` | `command.start`, `command.output`, `command.end` | `command.output` coalesced per command, capped like tool output |
| `permission_request` / `permission_decision` | `permission.asked` / `permission.decided` | persist, fsync (audit) |
| `file_change` | `file.changed` | persist; adds `change_id` (the `file_changes` row: the link to checkpoints) |
| `write_refused`, `sandbox`, `sandbox_denied` | `policy.refused`, `sandbox.run`, `sandbox.denied` | persist |
| `compaction` | `context.compacted` | persist |
| (new) | `context.trimmed` | persist: what the token-budget trimmer dropped |
| `notice`, `error` | `notice`, `error` | persist |
| `todo_updated`, `clarified`, `subagent`, `skills_used`, `skill_saved`, `memory_saved` | same with dots (`todo.updated`, ...) | persist |
| `mission_*`, `stage_start`, `orchestrator` | `mission.*`, `stage.start`, `orchestrator.*` | persist |

Not logged by default: the full prompt sent to the model (private, large). The log keeps a `model.request` event with the model, message count, estimated tokens, what was trimmed and the hash of the prompt. A **trace mode** (setting `event_trace` set to `on`; off by default) also stores the prompt, for golden traces and debugging.

## 4. Storage

- **One file per session**, JSON Lines, append-only: `<project>/.zeus/chat/events/<uid>.jsonl` and `<project>/.zeus/orchestrator/events/<uid>.jsonl`; a chat without a folder: `~/.zeus/chat/<id>/events.jsonl`. Folders stay the source of truth and SQLite only an index (the rule everywhere else in Zeus): no events table.
- **Segments**: when a file passes 8 MB it is closed and `<uid>.000002.jsonl` starts; `seq` continues. Retention is by the existing cleanup (`maintenance/cleanup.py`): age and total size, oldest segments first. A session is never left without its last segment.
- **Permissions**: files `0600`, folders `0700`, like `console.jsonl`.
- **One writer** per session: the session's runtime. No locks across processes; a second backend on the same folder is not supported (as for the rest of the session files).
- **Durability**: each event is appended (one small `write` to a file opened for append) as it happens; there is no writer task or queue, a line is a few hundred bytes and the append takes microseconds. `fsync` at `run.end`, `permission.*` and `error`. A damaged last line (crash) is skipped on read, and the next `seq` is taken from the last good line.
- **Failure never breaks a run**: if the log cannot be written (disk full, folder gone), events are dropped, a counter is kept and one `notice` is shown; the run continues.

## 5. The one place it is written

`SessionRuntime.emit` (`workspace/runtime.py`) is already the single choke point: the engine, the tools, the Orchestrator's `Sink` and the missions all emit through it. It becomes:

```
emit(event) -> stamp envelope (seq, t, session, run, name) -> queue for the writer -> fan out to the WebSocket
```

No call site changes. Invariants (go in the architecture doc and `AGENTS.md`):

1. Nothing writes the log except the runtime's `emit`. Tools, the kernel and adapters call `ctx.emit` and nothing else.
2. The log is never read to build a prompt. `messages` is the model's input; events are what happened.
3. Schema changes are additive.

## 6. Reading

- `GET /api/sessions/{sid}/events?after=<seq>&names=tool.*,permission.*&limit=500`: events after a point, filtered by name (a `*` suffix matches a family). Orchestrator pipelines use the same route with their session.
- **Resume**: the WebSocket accepts `last_seq` on connect. The server replays everything after it from the log, then continues live. A reload or a dropped connection no longer loses the console of a chat, and the Orchestrator's console stops needing its own trimmed file (phase 4).
- `eventlog.read(path)`: a generator for tests, tools and the replay harness; tolerates damaged lines.

## 7. Replay and golden traces

A recorded session is a fixture: the `model.text` events (with their tool calls) are the scripted model's replies; the `tool.result` events can be re-run for real in a temporary folder or compared. The harness feeds the scripted replies to the real loop and diffs the resulting events with the recording, after normalising what varies (`t`, `run`, ids, durations, temporary paths). A difference is a behaviour change in the loop, the guards or the tools. This is how the failures found by real models this month (the "I will rewrite it" stop, the plan written into `app.py`, the edit loop) become tests that run in a second.

## 8. How it relates to what exists

| Existing | After |
|---|---|
| `messages` / session JSON | unchanged: the model's input |
| `console.jsonl` | derived from `stage.*`, `model.text`, `tool.*`, `notice` events (phase 4); until then written as today |
| `runs/<run>.jsonl` and the analyzer | kept as the Orchestrator's summary; later derived from events |
| `file_changes` and checkpoints | unchanged; `file.changed` carries `change_id` |
| `usage/<id>.jsonl` | the same numbers appear in `model.usage`; the usage window keeps its file until it can read events |
| WebSocket events | unchanged in phase 1: same `type`, same fields, plus `seq` |

## 9. Phases

1. **Envelope and writer** (built; no behaviour change): registry, `EventLog` writer (segments, recovery, redaction, caps), `SessionRuntime.emit` stamps and writes, `seq` added to the WebSocket events, setting `event_log` (on unless set to `off`, or `ZEUS_EVENT_LOG=off`), two new events (`model.request`, `context.trimmed`), tests.
2. **Read and resume**: the events route, `last_seq` on the WebSocket, the frontend sends it on reconnect.
3. **Replay harness and the first golden traces**, from the failures above.
4. **Derive the console and the run summary** from events; delete the duplicate writers.
5. **Hooks** subscribe to the same stream (`pre_tool` and friends sit in front of the same events), which is the next step of the architecture plan.

Each phase ships alone. Phase 1 is about 250 lines plus tests.

## 10. Decisions needed

1. **Names**: write canonical dotted `name` next to the legacy `type` now and migrate the frontends later (recommended), or rename on the wire in phase 1 (touches the whole frontend and the terminal app).
2. **Prompts**: hash and counts by default, full prompt only in trace mode (recommended), or never.
3. **Retention default**: 30 days and 200 MB per project (proposed).
4. **Chats without a folder**: log them (in `~/.zeus/chat/<id>/`, proposed) or skip.

## 11. Risks

- **Privacy**: events contain file content, commands and their output, as the conversation does. They sit under the project's `.zeus/` with private permissions; output is capped; a redaction pass for token-shaped strings (`ghp_...`, `sk-...`) belongs in phase 1.
- **Size**: tool output and tokens dominate; the cap, coalescing of tokens and segment retention bound it. A heavy Orchestrator run is expected in the low tens of MB.
- **Ordering**: events from concurrent tasks (a subagent, a command streaming) interleave; `seq` is assigned at the writer so the file is totally ordered, and `run`/`agent` identify the source.
- **Writer lag**: not an issue with direct appends; if it ever is (a slow disk), a bounded queue goes in front of the same function.
- **Replay realism**: replay tests the loop, guards and tools, not model behaviour; the real-model benchmark stays for that.
