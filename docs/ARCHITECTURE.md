# Zeus-Agent architecture (Phase 1)

## Components

| Package | Responsibility |
|---|---|
| `backend/app/api` | FastAPI: `main.py` builds the shared context and mounts one router per feature (`routes/`); REST plus two WebSockets (`/ws/sessions/{id}`, `/ws/terminal/{pid}`) |
| `backend/app/agents` | Agent loop (`AgentEngine`), missions, Auto-mode routing, per-model request shaping, prompts, loop/repetition guard |
| `backend/app/toolchain` | Tool schemas and implementations (`engine.py`), the permission engine (`permissions.py`: modes, policy, path/symlink validation, command classification), the subprocess runner, the text tool-call parser |
| `backend/app/modelconnectors` | Ollama behind one contract (`base.py`): the `ollama/` client, catalogue and library, the model loader, downloads, model details |
| `backend/app/modelhub` | Which model is best for which job (Arena scores) and what fits this machine |
| `backend/app/memory` | Project memory notes and the rolling summary of long conversations |
| `backend/app/workspace` | Project registry, conversations, the live `SessionRuntime`, the `.zeus` mirror and restore, `state.json` |
| `backend/app/documents` | Document-to-Markdown conversion in an isolated worker |
| `backend/app/maintenance` | Reset to a fresh installation; uninstall cleanup |
| `backend/app/system`, `core` | Device information, metrics, hardware fit; configuration and the SQLite schema |
| `backend/app/mcp` | Planned: MCP servers and their tools (see its README) |
| `backend/app/cli` | The terminal app: `ui/` toolkit, `commands/` per feature, a client of the same backend |
| `frontend/src/features/*` | chat, commands, benchmarks, memory, models, maintenance, permissions, projects, terminal, file-explorer |
| `src-tauri` | Window + backend process lifecycle only |

Which package may import which, and where new work goes: [STRUCTURE.md](STRUCTURE.md).

## Agent turn

1. UI sends `{"type":"prompt"}` over the session WebSocket.
2. `AgentEngine.run` rebuilds history from SQLite and streams `/api/chat` with the tool schemas and `options.num_ctx`.
3. Tool calls come from native `tool_calls`, or — for models that print JSON instead — from the fallback parser
   (only calls naming a known tool with object arguments are accepted).
4. `ToolEngine.execute` validates arguments against the schema, resolves paths inside the workspace, builds an
   `Operation` (with unified diff for edits) and calls `PermissionManager.authorize`.
5. If policy says *ask*, the runtime emits `permission_request` and the tool coroutine **awaits** the user's answer.
   Reject / stop / disconnect-without-answer ⇒ the operation never runs; the model is told it was denied.
6. After approval the path is re-resolved and the file re-checked (TOCTOU guard), then the write happens and the
   before/after text is stored in `file_changes` (drives the change viewer and the A/M/D badges).
7. Results are saved as `tool` messages and fed back to the model until it answers without a tool call.

## Security properties (each covered by tests in `backend/tests`)

- Backend-enforced approval; no code path to `write_text`/`unlink`/subprocess bypasses `authorize` except the
  user's own typed terminal command (explicit user action; still denied in Read-only mode and for blocked commands).
- Path traversal, absolute paths outside the root, and symlink escapes (file or directory) are rejected.
- `create_file` refuses to overwrite; `edit_file` requires a unique exact match; delete always asks (even Trusted).
- Session grants are keyed by `(action, target)`.

## Designed for Phase 2 (multi-agent)

- Every message, event and permission request carries an `agent` id; `messages.agent` is persisted.
- `AgentSpec(name, system_prompt, tools)` is the unit of an agent; `AgentEngine.run` takes a spec, so several
  specs (different roles/models) can share one engine, one event bus (`SessionRuntime.emit`) and one permission manager.
- Model engines keep one contract (`modelconnectors/base.py`), and MCP has its place and rules (`mcp/README.md`); where new work goes is in [STRUCTURE.md](STRUCTURE.md).
- Tool engine is stateless; all state is in `ToolContext`, so agents can run concurrently with separate contexts.


## Ollama and the agent loop

Conversation and loops (`agents/intent.py`, `AgentEngine.loop`): a message that is entirely chit-chat (`is_chitchat`: the whole text, ignoring case and punctuation, is greetings/thanks/"who are you"/"what can you do", up to three phrases; "hi, create a todo app" is not) runs with tools off, and a turn without tools uses `CHAT_PROMPT` (short, lists no tool) instead of the tool-centred `SYSTEM_PROMPT`, because small models answer "HI" with a tool name when they are shown tools. With tools off a parsed tool call is never executed. Repetition: the second identical batch adds a one-off nudge that quotes what the tool answered; at the guard's threshold the run does one more turn with tools off and a nudge to answer in words (`forced_text`), and only if that turn still produces nothing but a call does it stop with `loop_detected`.

The agent loop and the API hold one provider, `ctx.ollama` (`modelconnectors/ollama/provider.py`); changing the Ollama address in Settings changes its `base_url`, so the running app follows at once. The connector contract (`modelconnectors/base.py`) is what the loop depends on, so a different engine would be a new subpackage.

Loading a model ahead of the first prompt (`modelconnectors/loader.py`, `POST /api/models/load`, `GET /api/models/load-state`): choosing a model or a context size in the UI unloads Ollama's other models and loads the chosen one (an empty `/api/generate` with the context window), one load at a time; the models stay loaded while a conversation is answering. The UI shows the phase under the dropdowns, and Enter queues the message until the model is ready (`stores/app.ts` `warmModel`, `PromptInput.tsx`). Auto mode has nothing to preload.

The Token usage window (`frontend/src/features/usage`, opened by the status bar, the Usage tab or `/tokens`): a second Tauri window labelled `usage` in the desktop app (capability `src-tauri/capabilities/default.json`: create/show/focus a window) and a pop-up in a browser, loaded as `index.html?window=usage&session=<id>` (`main.tsx` renders it lazily, so the main window carries none of its code); an open window is told which conversation to show over a BroadcastChannel. The agent loop times every model call (`agents/usagelog.py` -> table `turns`: tokens in/out from the engine, time to first token and total time measured, load / prompt / generation time from the engine when it reports them) and `GET /api/usage/sessions[/{id}]` serves the picker and one conversation's calls and summary. The window polls every 2 s, one request at a time, not while hidden or paused, and the endpoints answer `{unchanged: true}` for a version it already has, so it cannot slow the conversation. Conversations from before this existed show their totals only.

Chats with no folder (`config.chat_workspace`, `api/routes/live.py` `make_ctx`): a chat lives in the hidden scratch project; the first tool call that needs files creates `<data>/workspace/chat-<id>/src`, points that run at it, posts one notice with the path, and the agent's instructions (`NO_FOLDER_NOTE`) name the folder and ask it to give the full path in its reply. Nothing is asked of the user. `GET /api/sessions/{id}/workspace` says where a conversation works and `PUT /api/sessions/{id}/project` moves it (to a project, a folder opened from a path, or back to no folder; refused while it is answering): that is the folder button under the prompt box (`features/chat/FolderPicker.tsx`). Writes in the chat's own folder still follow the project's permission mode (approval by default).

Orchestrator (`backend/app/orchestrator/`, `api/routes/orchestrator.py`): `stages.py` is the data (seven stages: reads, tools, template, the document each writes under `<project>/docs/`), `state.py` keeps progress and approvals in `<project>/.zeus/orchestrator/state.json` (an approved document that changes on disk goes back to review and the later stages become stale) with a readable `runs.log`, `pipeline.py` runs one stage through the ordinary `AgentEngine` with its own `AgentSpec` (persona and tool list), builds the task from only the documents it needs, checks what it produced and records review or failed with the reason. Stage 7 runs the project's real test command through `run_command` (so permissions apply) and writes the result itself. Runs happen in the project's "Orchestrator" conversation, so the usual session WebSocket carries the progress and permission questions. Every run writes `.zeus/orchestrator/runs/<run-id>.jsonl` (`runlog.py`: stage_start/step/tests/repair/stage_end/approved/change events with time, agent, model, tool, short arguments, result and duration); the stage timeline and the analyzer (`build_report`, exported as `docs/08-run-report.md`) are read from it. When verification fails, `repair.py` sends the coder the failing test names, the failing files and the best-matching spec section, for at most two rounds, then the stage stops for a human. Orchestrator studio: the engine is organised as workspaces > projects > pipelines. There can be several workspace folders (settings `orchestrator_workspaces`, `GET/PUT/DELETE /api/orchestrator/workspace`) and several pipelines per project (`orchestrator/state.py`: `Store(project, pipeline)`; the `main` pipeline keeps the original layout, `docs/` and `.zeus/orchestrator/state.json`; another pipeline `<id>` keeps its documents in `docs/<id>/` and its state, run logs and conversation in `.zeus/orchestrator/pipelines/<id>/`, registered in `pipelines.json`; the code in `src/` and `tests/` is shared). Every pipeline has its own session, so pipelines of different projects, or of one project, run at the same time; every project route takes `?pipeline=<id>` (default `main`). `GET /api/orchestrator/studio` summarises every pipeline of every Orchestrator project (stages, progress, the agent working now with its model and last tool, approvals waiting, failures, repair rounds), and `GET /api/orchestrator/studio/activity` is the merged log of what happened (stage starts and ends, approvals, repairs, tests, files created) with `creations=true` for the creation log only. The studio page (`features/orchestrator/Studio.tsx`, `Flow.tsx`, `studio.ts`) shows them with tiles, a flow diagram per pipeline, Agents at work and the two logs; the sidebar manages workspaces, projects and pipelines. Two kinds of project: `projects.kind` is `chat` (the normal projects, the default of `GET /api/projects`) or `orchestrator` (`?kind=orchestrator` / `all`). The Orchestrator has a workspace folder (setting `orchestrator_workspace`, `GET/PUT /api/orchestrator/workspace`); its projects are made or opened inside it (`POST /api/orchestrator/projects`), and a normal project below the workspace can become an Orchestrator project (`POST .../projects/{id}/adopt`, refused for projects outside it) and go back (`.../release`). Orchestrator projects are not in the chat sidebar or on the start page, their conversations are not in the recent chats, and opening one as a normal project is refused (409). Projects that already had a pipeline are moved to the Orchestrator at start-up (`backfill_kinds`). Finding the tests (`orchestrator/testcmd.py`): the generated code can be laid out any way, so verification looks at the disk: your own command, a package.json with a real `test` script (root first, then sub-folders; `npm init`'s placeholder is ignored), go.mod / Cargo.toml, Python tests, JavaScript tests with mocha, jest or vitest installed or listed anywhere in the project (run with `NODE_PATH` set to that node_modules, so tests outside it can still require their packages), and finally a `Run: \`...\`` line in the test plan when it starts with a known tool. Stage 6 itself fails, with the reason and the fix, when tests were written but nothing can run them; and a missing runner is a setting problem, so it does not count towards the three-failure limit. The Document tab has two sections: the documents created in `docs/` (`GET /api/orchestrator/{id}/files`) above, and the selected one below (a stage's document is editable, the changelog, run report and other Markdown files are read only, `GET .../file?name=`). `GET /api/orchestrator/pending` lists, per project with a pipeline, the stages waiting for approval: the sidebar shows a yellow exclamation mark next to those projects (polled every 4 s; the open project is read from the page itself) and the header says how many approvals are needed. The page has a Pipeline (conversation) and a Board layout (`features/orchestrator/Board.tsx`, `board.ts`): columns To do, In progress, Needs approval, Failed and Done; dropping a card on In progress runs it, on Done approves it, other drops are refused with the reason. The left and right panes are dragged with the mouse (`components/ui/resizer.tsx`; width remembered, double click resets, arrow keys nudge). Approving a stage starts the next one (`proceed_after` in `api/routes/orchestrator.py`). With `auto_proceed` on (state.json, the Auto proceed box in the header), the background job approves each stage that finishes (logged as `approved` with `auto: true`) and goes on to the next, until the last stage, a failure, a denied permission, the step cap or a stop; with it off the chain ends at the first document waiting for approval. Turning it on releases a document that is already waiting. The job reloads state.json before each stage and writes through `Store.mutate`, so settings changed while it runs are not overwritten. Gates: a stage starts only when the one before is approved; three failures in a row block it until reset. Models per role (planning, coding, review) are in state.json. The chat path does not import this package (checked by `tests/test_architecture.py`).

File tree actions and automatic browsing (`api/routes/files.py`, `system/fileops.py`, `frontend/src/features/file-explorer/`): `GET /api/sessions/{id}/serve/{path}` serves a file of the conversation's project (or of a no-folder chat's own folder) to the Browser tool, with a `Content-Security-Policy: sandbox` header and no `allow-same-origin`, so a page runs as a separate opaque origin and cannot call Zeus-Agent's API; only the app itself may ask. `POST /api/projects/{id}/os` opens an item in the file manager, with the default application or with one listed by `gio mime` (never a free-form command), and `POST /api/projects/{id}/fs` creates, renames and deletes (to the trash through `gio trash`, else removed) inside the project, never `.zeus` or `.git`, not in read-only mode. The store opens the Browser tool by itself (the `Auto` toggle in the tool turns it off) when a `create_file`/`edit_file` result is an HTML page, or when command output says a web service started (`serviceUrl` in `features/tools/browser/url.ts`: a localhost address on a line that talks about running or listening, or `Serving HTTP on ... port N`; Zeus-Agent's own addresses are skipped).

Token usage export and import: `GET /api/usage/export[?session=id]` (`UsageLog.export`, local callers only) returns one JSON document, `{format: "zeus-usage", version: 1, exported, app_version, scope, sessions: [{id, title, model, num_ctx, created, updated, input_tokens, output_tokens, project, has_folder, turns: [...]}]}`, with every model call (newest 20,000 per conversation, no ids, no folder paths). The window's Export button downloads it (the copy button puts it on the clipboard); Import (button, or drop a file) reads it in the browser (`features/usage/usageFile.ts`: checks the format and version, coerces every value, limits 60 MB / 1,000 conversations / 50,000 calls per conversation), computes the same summary the backend does and draws the same charts. An imported file is only looked at: nothing is written to the database, live polling stops, and a banner offers "Back to live data".

The Browser tool (`frontend/src/features/tools/browser`, right-pane tab): web links in chat answers, command output and the terminal open in a sandboxed iframe on the right. Before showing an address the UI asks `GET /api/browser/probe` (`system/web.py`): does it answer, its title, and whether `X-Frame-Options` / `frame-ancestors` forbid framing; a page that does is not shown unless the user insists, and `POST /api/browser/open-external` opens it in the system browser. Both answer only to the app itself (`api/guards.py`, the same check as the reset endpoints) because they make this computer fetch an address; only http(s) is accepted and the app's own origin is refused. The desktop app's CSP allows frames (`frame-src http: https:`).

`workspace/state.py` writes `~/.zeus/state.json` (a sanitised JSON pointer, mode 0600) on session create/open/run, from either client;
`/api/state` resolves it and `zeus --cli --continue` uses it.

## Removing the package (`packaging/debian/prerm`, `postrm`, `app/cleanup.py`)

`prerm remove` (dpkg also runs it for `apt purge`) first stops the program: processes whose command line starts with `/usr/lib/zeus/venv/bin/python -m app` or `/usr/bin/zeus`, (TERM, then KILL after 5 s), because a running
backend would write its data again after the cleanup. Then for every account with uid 0 or 1000 to 65533 that has Zeus-Agent folders it runs `runuser -u <user> -- env -i HOME=... python -m app.maintenance.cleanup` (the venv's python, else `python3`; standard library only), so deletion
happens with the user's own permissions. `app.maintenance.cleanup` removes `~/.zeus`, `~/.local/share/zeus` (database, logs, history, shim) and the `ai.zeus.desktop` folders of the desktop window under `.local/share`, `.cache`, `.config`, with the same rules as the Reset dialog (`maintenance/reset.py`: known names only, no symlink followed). It deliberately does
not read the project list and never touches a project's `.zeus` folder (project data travels with the project, and paths read from user-writable files are never deleted). It never fails the removal. `postrm purge` removes the virtualenv. `~/.zeus/keep-data` (or `ZEUS_KEEP_USER_DATA=1`) opts a user out. `prerm upgrade` and the other actions (a reinstall is an upgrade to dpkg) delete nothing. Tests: `tests/test_cleanup.py` and `tests/test_maintainer_scripts.py` (the real scripts under `sh` with stand-ins for getent/runuser and real throw-away processes).

## Reset to a fresh installation

`maintenance/reset.py` plans and performs a reset in four independently chosen items: `conversations` (every table emptied, ids restart, file compacted, so a running app keeps working), `project_data`
(the known files of each project's `.zeus`: sessions, memory.md, project.json, README.md, a `.gitignore` that is exactly `*`; empty folders are then removed, unknown files stay), `home` (`~/.zeus/settings.json`,
`state.json`), `logs` (log files, terminal history, the python shim link, never its target). Nothing follows a symlink; a
`.zeus` that is a link or not directly inside its project is ignored. `GET /api/reset` previews (sizes, counts, paths) and changes nothing; `POST /api/reset` needs the word `RESET` and known item ids, stops running
conversations and downloads, drops queued session writes, runs the items and clears in-memory caches. Both endpoints accept only local callers: a browser `Origin` must be the app's own (tauri, localhost, 127.0.0.1) and
`Host` must be local (a web page on the internet, or DNS rebinding, gets 403). The dialog is `ResetDialog.tsx`; it reloads the interface afterwards. `/reset` exists in the app and the terminal.

## Memory: project notes and rolling summary

`memory/project_memory.py` keeps `<project>/.zeus/memory.md` (16 KB on disk, 6,000 characters in the prompt, control characters stripped, mode 0600, `.zeus/.gitignore` is `*`).
`AgentEngine._history` appends it to the system prompt as background notes, then, when the session has a summary, the summary block, and sends only the messages after
`sessions.summary_msgs`. The `remember` tool appends one line via `memory.append` after a normal permission request (action `edit_file`, target `.zeus/memory.md`); the file tools
still cannot write inside `.zeus/`. `memory/summary.py` holds the pure parts: the boundary (always a user message, so a tool call is never split from its result, keeping the last
two user turns, one for `/compact`), the 75% trigger (`est_tokens` plus a 2,048 reserve against the session's window), transcript rendering with tool output clipped, chunking and
the prompt. `AgentEngine.compact` summarises in pieces with the conversation's own model (each piece folds into the running summary), stores `summary`, `summary_msgs`,
`summary_updated` and mirrors them to the session file; failures never break a run (one attempt per run, the old fallbacks still apply). The transcript in the database is never
modified. API: `/api/projects/{id}/memory` (GET, PUT, POST `/note`), `/api/sessions/{id}/context`, `/api/sessions/{id}/compact`, DELETE `/api/sessions/{id}/summary`.
The desktop prompt box's command menu is `frontend/src/features/chat/commands.ts`; results are `local` timeline items.

## Model rankings and hardware fit

`modelhub/arena.py` holds Arena's human-preference leaderboard for open models (bundled snapshot `modelhub/data/arena_snapshot.json`, rebuilt by
`scripts/data/update_arena_snapshot.py`, refreshed on request from freellmarena.com/data.json and cached in the settings table) and ports the site's published
memory and speed model: weights at 0.606 bytes per parameter (Q4_K_M), KV cache from each model's architecture, 0.6 GB runtime, speed = memory bandwidth x 0.78 / bytes read
per token (mixture-of-experts read only their active parameters). `hardware_profile` maps the detected GPU to the card catalogue (laptop parts discounted) and uses GiB.
`overview` returns, per activity, models sorted by score with a verdict, the matching Ollama tag (family and size must both match; entries without sizes are cloud-only) and
`best_here`: the highest score at 8 tokens/s or more, plus `best_quality` when a stronger model runs but slowly. Served by `/api/arena`, `/api/arena/family/{family}` and
`/api/arena/detail`; shown in the Models window and by `/best`. Attribution (CC BY 4.0, Arena Intelligence, via freellmarena.com) is shown wherever scores appear.

## Persistence: SQLite + `.zeus/` mirror

`backend/app/workspace/zeusdir.py` (`ZeusFiles`) keeps a durable, human-readable copy of state: `<project>/.zeus/sessions/<uid>.json`
(conversation context, written debounced after each message/usage update and flushed at shutdown) and `~/.zeus/settings.json`
(Ollama endpoint, default model/context, project list). `restore_home()` runs at startup and whenever the database is recreated;
`restore_project()` runs when a project is added or opened. Sessions have a stable `uid` so restore is idempotent across databases.
Trust boundary: files under `.zeus/` are untrusted input - permission modes are never read from them, session JSON is validated
(roles, types, size), and `ToolEngine` refuses agent writes to `.zeus/` and hides it from list/search.


## Auto model routing

`backend/app/agents/router.py`. When a session's model is `auto`, `AgentEngine.run` asks `AutoRouter.route(prompt, last_model)` once per prompt:
`classify()` (rule-based; explainable reasons) -> `decide()` scores installed chat models per role (`code` needs tool calling; `think` prefers reasoning/thinking
models) from catalog knowledge + `/api/show` capabilities + GPU/RAM placement + loaded state, with hysteresis to avoid reloads. The chosen model is used for every step
of that run; a reasoning-only model runs with tools disabled and a system note. Pins (`auto_code_model`, `auto_think_model`) override scoring. Nothing in routing loads or
changes models by itself: it only chooses the name passed to Ollama's chat call.


## Getting files onto disk when the model does not call tools

Small local models sometimes print a whole file in chat instead of calling `create_file`, or emit a tool call as text with slightly invalid JSON.
Three layers handle this (in `backend/app/agents/` and `toolchain/`):
1. `toolparse.lenient_file_call` recovers a `create_file` call whose JSON is almost valid (e.g. one unescaped quote in a 16 KB string).
2. `engine.py` retries up to twice when a reply *looks like* a tool call but cannot be parsed, telling the model what was wrong (the garbage is not kept in history).
3. `rescue.find_printed_file` - if the user clearly asked for a file and the reply is exactly one large code block with no file written, Zeus-Agent issues a normal
   `create_file` call for it. It goes through the permission engine like any write (approval card with diff, never overwrites).
In the UI every finished code block also has a "Save as file" button (`POST /api/projects/{id}/files`): the click is the user's explicit action; the same path
rules apply (inside the project, not `.zeus`, blocked in read-only mode, no silent overwrite).


## Missions and model-aware prompting

`backend/app/agents/mission.py` (`MissionRunner`) turns an attached Markdown document into a verified objective. The WebSocket message
`{"type":"mission","name","content","note","max_rounds","verifier"}` starts it (`start_mission` in `api/routes/live.py`; `.md` only, <= 200 KB).
Per round: `AgentEngine.loop()` (the same tool loop used for normal prompts, now reusable and returning a status) -> `build_evidence()` -> a reviewer call
(`provider.chat_once`, model chosen like the worker unless the user asks for the reasoning model) returning per-criterion JSON -> `read_verdict()` (Zeus-Agent computes
`accepted` itself) -> `hard_checks()` (exit codes and files on disk overrule the reviewer) -> feedback appended as a user message and the next round.
Stop conditions: accepted, user stop, stalled (same unmet criteria and no new file/command activity), round limit. State lives in the `missions` table
(mirrored into the session's `.zeus` file); events: `mission_start/round/verifying/check/end`.
Loop guards for weak models (all in `engine.loop`): plan-only replies are sent back to act (missions), printed `# file.py` blocks are saved through `create_file`
(approval flow), fabricated `<tool_response>` text is rejected, malformed tool JSON is retried.

`backend/app/agents/modelprefs.py` builds a `Prefs` per model and role (`agent | plan | verify | think`) from `/api/show` (capabilities, `parameters`) and family rules,
and `prepare_messages()` shapes the conversation (text tool protocol for models without native tools, system folded into the user turn where recommended, stale
`<think>` blocks removed); `plan_context()` raises `num_ctx` when a large document needs it.


## Document conversion (MarkItDown)

`backend/app/documents/service.py` validates (extension allow-list, size, file signature) and runs `app.documents.worker` as a subprocess; `worker.py` builds a MarkItDown
instance with `enable_builtins=False` and registers only the allowed converters (plain text only for txt/json/xml/zip/md), sets rlimits, imports the heavy libraries,
THEN blocks sockets (replacing `socket.socket` before importing would break `ssl`), and prints one JSON object. The API returns Markdown to the caller and stores nothing.
The frontend treats the result as an ordinary attachment (`name = <file>.md`), so missions, previews and the `.md`-only WebSocket check need no special cases.


## Model library (every model on ollama.com)

`backend/app/modelconnectors/ollama/library.py`. The curated catalogue (`catalog.py`) describes about 30 families in depth; everything else in the public Ollama library is listed
from ollama.com itself so new models appear without a Zeus-Agent update. `fetch_library()` parses https://ollama.com/library (name, description, capability badges, sizes,
pulls, tags, updated), caches it for 6 hours and keeps the last good copy in the settings table for offline use; a page that yields fewer than 20 entries is treated as
unreadable. `search()` parses https://ollama.com/search?q= (official models and community `user/model` entries) with a 10 minute memory cache and sends only the typed text
(no cookies, project or path data; the request has a test). `modelinfo.fetch()` serves details for a family (`/library/<name>`) or a community model (`/<user>/<name>`) and
parses its version list. The UI builds one item list from the catalogue, the library and the search results (`frontend/src/lib/modelGroups.ts`), attaches installed models
to their family and orders the library by popularity (by relevance while searching). Download uses the existing pull endpoint with the exact tag, so the same progress and
fit logic applies. Community models are marked and carry a warning because neither Ollama nor Zeus-Agent reviews them.

