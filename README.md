# Zeus-Agent ⚡

<p align="center"><img src="docs/screenshots/00-hero.png" alt="Zeus-Agent: local AI coding agent for your desktop" width="720"></p>

<p align="center">
  <a href="https://zeus-agent.web.app/"><b>🌐 Website</b></a> ·
  <a href="https://github.com/Ayrus498/zeus/releases/latest"><b>⬇️ Download (.deb)</b></a> ·
  <a href="RELEASE_NOTES.md">Release notes</a> ·
  <a href="DEVELOPMENT_STATUS.md">Status</a> ·
  <a href="docs/guide/README.md">Guide</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/STRUCTURE.md">Structure</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/COMMANDS.md">Terminal commands</a> ·
  <a href="docs/agentic/README.md">Agentic development docs</a>
</p>

**A local, Claude-Code-style coding agent for your desktop, powered by [Ollama](https://ollama.com).**
Pick a project folder, pick a local model, describe what you want. Zeus-Agent reads, creates, edits and runs code in
your folder, and every write or command passes through a permission engine you control. Nothing leaves your machine.

> **Status: Phase 1 (single agent).** Working on Ubuntu/Debian as an installable `.deb`. See
> [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for exactly what is verified and what is not.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/01-mission-accepted.png" alt="A mission accepted: each acceptance criterion marked as met, with evidence"><br><sub><b>Missions.</b> Attach a spec; Zeus-Agent works in rounds until every acceptance criterion is verified, with evidence for each.</sub></td>
    <td width="50%"><img src="docs/screenshots/02-inline-approval.png" alt="Inline approval card showing a diff with Reject, Approve for Session and Approve Once buttons"><br><sub><b>You stay in control.</b> Every write and command shows the diff or exact command inline, and waits for your decision.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/03-live-usage.png" alt="Streaming code in the chat next to live GPU, VRAM and CPU charts"><br><sub><b>Live usage.</b> GPU, VRAM and CPU while a local model generates.</sub></td>
    <td width="50%"><img src="docs/screenshots/04-models-auto-mode.png" alt="Models window: searchable, collapsible model families on the left and the Auto mode card on the right"><br><sub><b>Models window</b> (Settings → Models). Search and browse model families, download or unload models; Auto picks a coding or a reasoning model per prompt.</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/screenshots/05-attach-convert.png" alt="A Word document attached and converted to Markdown, ready to run as a mission"><br><sub><b>Attach any document.</b> PDF, Word, PowerPoint, Excel and more are converted to Markdown locally (MarkItDown) and run as a mission.</sub></td>
  </tr>
</table>

### Terminal UI (`zeus --cli`)

<table>
  <tr>
    <td colspan="2"><img src="docs/screenshots/cli-01-banner.png" alt="zeus --cli welcome screen: thunder-bolt icon, session and device information, input box"><br><sub><b>Welcome screen.</b> The Zeus-Agent icon as terminal pixels, with model, context, permissions, project, Ollama status and your CPU, GPU/VRAM, RAM and OS beside it. The input box stays pinned to the bottom.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/cli-03-shell-output.png" alt="/shell output in a green box for a successful command and a red box for a failing one"><br><sub><b>/shell.</b> Every command is one box with its output, exit status and time; green on success, red on failure.</sub></td>
    <td width="50%"><img src="docs/screenshots/cli-09-agent-run.png" alt="Agent run: permission request, command output box and the answer"><br><sub><b>Agent runs.</b> Approve a command, see its output in a box, then read the answer.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/cli-07-answer-card.png" alt="Answer rendered as a Zeus-Agent card with a highlighted code block"><br><sub><b>Answer cards.</b> The reply is parsed as Markdown; code gets its own box.</sub></td>
    <td width="50%"><img src="docs/screenshots/cli-05-model-picker.png" alt="/ollama-model: installed models grouped by family with search"><br><sub><b>/ollama-model.</b> Searchable list of installed models.</sub></td>
  </tr>
</table>

More screens and every command: [docs/COMMANDS.md](docs/COMMANDS.md).

*Screenshots are from real runs on a demo project (model: `qwen3.5:9b` for the mission, `qwen2.5-coder:7b` for the others). The terminal screenshots are the real `zeus --cli` screen captured through a pseudo-terminal and drawn in a window frame.*

## Features

- **Native desktop app** (Tauri 2) with a Claude-Code-Desktop-inspired UI: projects sidebar, chat timeline, Monaco file/diff viewer, terminal panel.
- **Any local Ollama model**: models are discovered dynamically (nothing hard-coded); choose context size (8K / 16K / 32K / 64K / model max) with a memory warning.
- **Tool-using agent**: `list_files`, `read_file`, `search_files`, `create_file`, `edit_file`, `delete_file`, `run_command`, `git_status`, `git_diff`. Works with native tool calls and falls back to parsing JSON / `<function=...>` tool calls printed as text by weaker models.
- **Agent orchestration (after Hermes Agent)**: `todo` (the agent's plan, shown as a card that fills in as it works), `clarify` (questions with up to four choices and a free answer), `execute_code` (a Python script that calls the project tools as functions, each call still permission-checked) and `delegate_task` (up to three parallel subagents, each with only the tools of its role; only their reports come back).
- **Learning loop**: after real work, a solved error or a correction, Zeus-Agent reviews the conversation in the background and keeps notes, a new skill or a fix to a skill, saying so in the chat. Turn it off in the Skills tab or with `/skills learning off`.
- **Skills and memory**: persistent memory across projects (`~/.zeus/memories`), built-in and your own skills chosen by the engine for each request, a Skills tab with a local-model skill creator.
- **Orchestrator**: a staged development pipeline (requirements, design, architecture, detailed design, implementation, tests, verification) with approval gates, a Files tab, a Launch button once everything is approved, and a Deployment step that prepares and runs a Docker deployment.
- **Backend-enforced permissions**: read-only / approval / trusted / custom, inline approval cards in the conversation (diffs and the exact command, Approve Once / Approve for Session / Reject), path and symlink validation.
- **Attach documents (MarkItDown)**: besides `.md`, attach PDF, Word, PowerPoint, Excel, CSV, HTML, JSON, XML, EPUB, Jupyter notebooks, ZIP or text files. Zeus-Agent converts them to Markdown with Microsoft's [MarkItDown](https://github.com/microsoft/markitdown) (locally, in an isolated process with no network) and uses the result like any attached `.md`.
- **Missions (attach a `.md` file)**: click the paperclip (or drop a Markdown file on the prompt box) and Zeus-Agent reads it as the task, then works in rounds until the result is *verified*: the agent does the work, a strict review pass checks every acceptance criterion against evidence (files written, commands run, exit codes), and anything unmet goes back to the agent. It stops when everything is accepted, when you press Stop, when a round makes no progress, or at the round limit. See [Missions](#missions-attach-a-md-file).
- **Model-aware prompting**: requests are shaped per model from Ollama's own metadata (tool/thinking capability, the creators' recommended sampling parameters) plus family rules (e.g. DeepSeek-R1 gets instructions in the user turn, thinking is off for fast tool steps on hybrid Qwen3 models, a text tool protocol for models without native tool calling) and the context window is sized to the document.
- **Auto model mode**: choose "✨ Auto" in the model dropdown and Zeus-Agent picks a coding or a reasoning model for each prompt from the models you have installed (using what it knows about each model, your GPU/RAM and what is already loaded). The pick is explained in the chat; pin your own choice per role in the Models tab, or start a prompt with `/think` or `/code` to force one.
- **Terminal UI (`zeus --cli`)**: a Claude-Code-style coding agent right in your terminal. It opens in the folder you start it from, shows the thunder-bolt with your session and device information beside it, and takes prompts with a live slash-command menu: `/settings` (Models, Ollama endpoint, Current model, Installed models, About), `/ollama-model`, `/ollama-ctx`, `/permissions` (read only / approval / trusted), `/project <path>`, `/mission <file>`, `/new`, `/resume`, `/changes`, `/doctor` and more. File changes and commands are approved inline. It shares projects, conversations and permissions with the desktop app. See [Terminal UI](#terminal-ui-zeus--code).
- **Settings drop-up menu**: Models, Ollama endpoint, Current model, Installed models and About (version, founder, GitHub, platform, CPU, GPU/VRAM, RAM and swap, read from the real machine).
- **Models window (Settings → Models)**: a searchable window with collapsible families (Qwen, DeepSeek, Llama, Gemma, Mistral…) on the left and details on the right; a curated guide to ~30 well-known Ollama models (what each is best for, how well it suits the Zeus-Agent agent, approximate sizes, whether it fits your GPU/RAM) with a detailed write-up and example prompts for each, the **latest details fetched live from ollama.com** (summary, README, available versions), **Download**, **Unload** and **Uninstall** buttons, live download progress, persisted download history and in-page error messages. If Ollama is missing, it shows an install/start guide with links. **The whole public Ollama library is listed too**: every other model on ollama.com/library (about 270 families, most popular first) appears under "Ollama library" with its description, capabilities, sizes and a one-click Download per version, and what you type in the search box is also searched on ollama.com, including community models (marked, with a warning that they are not reviewed). A new model such as `ornith` shows up without waiting for a Zeus-Agent update.
- **Token usage window** (status bar tokens, the Usage tab, or `/tokens`): a window of its own, so it never slows the conversation. For any conversation you pick it shows the tokens in and out, time to first token, response time, generation speed and where the time went (loading, reading the prompt, writing), per response as charts with hover values, live while you work; "All conversations" compares them. Per-response details are recorded from now on; older conversations show their totals.
- **Browser tool** (right pane): click a link in a chat answer or in command/terminal output (for example the `http://localhost:5173` a dev server prints), or type an address (`localhost:3000`, `example.com`), and the page or web service opens inside Zeus-Agent. Pages that refuse to be embedded say why and offer your own browser; Ctrl/⌘-click opens your browser directly. See [features/tools](frontend/src/features/tools/README.md).
- **Live Usage tab**: `ollama ps` (loaded models, GPU/CPU split, keep-alive), GPU utilization / VRAM (NVIDIA, AMD), Ollama and system CPU/RAM, with interactive hover charts, plus real token counts from Ollama.
- **Everything of a folder lives in that folder**: its chat in `<project>/.zeus/chat/`, its Orchestrator in `<project>/.zeus/orchestrator/`, a chat with no folder in `~/.zeus/chat/<id>/`, the tool's own settings and skills in `~/.zeus`. Conversations are reloaded when the folder is opened (even after the internal database is lost) and go with the folder. See [Where your data lives](#where-your-data-lives).
- **Persistent sessions** in SQLite, copy buttons on code blocks, streaming terminal with cancel and timeout.
- **Offline install**: the `.deb` bundles its Python dependencies; installing needs no network.

## Architecture

```
Tauri 2 shell ──► React + TS UI ──REST/WebSocket──► Python FastAPI backend ──► Ollama
 (window, backend      (Tailwind, Monaco,             ├ projects   ├ providers (Ollama)
  lifecycle)            zustand)                      ├ sessions   ├ agent loop
                                                      ├ tools      ├ permissions
                                                      ├ terminal   └ SQLite
                                                      ▼
                                              your project folder (edited in place)
```

The **backend owns every file operation and every authorization decision**. The UI only renders requests
and sends the user's answer; a rejected or unanswered request never executes. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run from source (development)

On Ubuntu/Debian, `./setup.sh` installs every tool below (`--check` only reports, `--dry-run` previews, it also creates `backend/.venv`, runs `npm ci` and installs Chromium for the e2e tests; `--tools-only` skips that).

Requirements: Python 3.10+, Node 20+, [Ollama](https://ollama.com) running with at least one model (tool-capable models such as `qwen3-coder` work best), and `zenity` (native folder picker).

```bash
scripts/run-backend.sh                 # FastAPI on 127.0.0.1:8765 (creates backend/.venv on first run)
cd frontend && npm install && npm run dev   # UI on http://localhost:1420 (works in any browser)
```

Desktop shell (needs the Tauri system libraries, see below):

```bash
sudo apt install libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev \
  libsoup-3.0-dev libjavascriptcoregtk-4.1-dev libssl-dev patchelf build-essential pkg-config
cd frontend && npm install && cd ..
# in another terminal: scripts/run-backend.sh   and   (cd frontend && npm run dev)
frontend/node_modules/.bin/tauri dev
```

## Build the .deb

Just want to use it? Download the ready-made package from the [website](https://zeus-agent.web.app/) or the [latest release](https://github.com/Ayrus498/zeus/releases/latest). To build it yourself:

```bash
packaging/build-deb.sh                      # builds the stored version (file VERSION): backend tests, end-to-end tests, UI, `tauri build --bundles deb`
packaging/build-deb.sh --tag subrelease     # x.y.z -> x.y.(z+1), then builds it
packaging/build-deb.sh --tag mainrelease    # x.y.z -> x.(y+1).0, then builds it
sudo apt install ./dist/zeus_$(cat VERSION)_amd64.deb
```

**Releases and versions.** `VERSION` is the only place a version is decided. `--tag` bumps it (a main release raises the middle number and resets the last, a sub release raises the last) and
writes it into every file that carries it: the app (`backend/app/core/config.py`), Cargo, Tauri and npm (and their lock files). From then on every plain build produces exactly that version, and
`dist/` holds only that one package with its `.sha256` and `RELEASE.json` (version, git tag name such as `v02_03`, checksum, commit). Packages of other versions, and an earlier build of the same version, are moved to `dist/archive/` (a rebuild never overwrites a package you may have installed or shared; `packaging/publish.py`) and are not
built again. A build refuses to start if any file disagrees with `VERSION`, and a failed `--tag` build restores the previous version. The script prints the tag to create (`git tag v02_03`); pushing
it is left to you. `packaging/version.py show|check|sync` inspects or repairs the version files. `make deb` runs the same build.

Building needs network once (Rust crates, npm packages, and the Python wheels, which `packaging/make-wheelhouse.sh`
downloads into `build/wheelhouse/`). The resulting package is self-contained: its `postinst` creates a virtualenv in
`/usr/lib/zeus/venv` and installs the bundled wheels **offline**. The wheels target the build machine's Python
(e.g. cp312, x86_64); on a different Python, `postinst` falls back to PyPI.
Ollama and models are not bundled. Install them separately.

**Run / uninstall**

```bash
zeus                       # opens the app and gives the terminal back (it runs in its own session, so closing the terminal does not close it)
zeus --foreground          # keep the app attached to this terminal (its output is otherwise appended to ~/.local/share/zeus/zeus.log)
zeus --cli                 # the terminal UI instead of the window
sudo apt remove zeus       # stops Zeus-Agent and removes what it kept in every user's home folder: settings, history, logs and the desktop window's data (a project's own .zeus folder and your project files are never touched). Models Zeus-Agent downloaded are kept, and the message says where
sudo apt purge zeus        # the same, and the downloaded models too
```

## Missions (attach a `.md` file)

Write what you want in Markdown and attach it (paperclip, or drag the file onto the prompt box; up to 200 KB). A good document has an
**Objective** and an **Acceptance criteria** checklist (checkboxes, or a section named *Acceptance criteria / Requirements / Definition of done /
Deliverables / Verification*) - see [docs/examples/mission-example.md](docs/examples/mission-example.md). Without criteria, Zeus-Agent asks the model to extract
verifiable ones. You can add extra instructions in the prompt box and pick the maximum number of rounds.

What happens: the agent works with its normal tools -> **evidence** is collected (files written, commands run with exit codes, files named in the
criteria checked on disk) -> a reviewer pass judges each criterion from that evidence only; objective facts override it (a "tests pass" criterion needs the
latest test command to have exited 0; a named file must exist) -> unmet criteria and the failing output go back to the agent -> next round. The card in the chat
shows round, per-criterion status and evidence, the reviewer's feedback and how Zeus-Agent prepared its requests for the model.

Notes: every write and command still goes through your permission mode (in *Approval* mode a long mission asks a lot - *Trusted* mode suits it);
a document is treated as your instructions, so attach only files you trust; small models may need several rounds or stall, which Zeus-Agent reports instead of looping forever.

### Attaching other document types

The paperclip also accepts **.pdf, .docx, .pptx, .xlsx, .xls, .csv, .html, .json, .xml, .epub, .ipynb, .zip, .txt**. Zeus-Agent converts the file to Markdown with
[MarkItDown](https://github.com/microsoft/markitdown) (the result is named `report.pdf.md`, shown with a preview so you can check it) and then it behaves exactly
like an attached `.md`: it becomes the mission document. Limits: 25 MB per file; converted text is cut at 200 KB (you are told when that happens).

What is deliberately **not** supported: images and audio (MarkItDown needs online services or an LLM for them), URLs, plugins, and scanned PDFs without a text layer
(run OCR first - you get a clear error). The conversion runs in a separate process with a hard timeout, CPU/memory limits and **network access blocked**; only the
converters Zeus-Agent lists are loaded (no audio/YouTube/Bing/Azure converters), a corrupt file fails instead of being read as raw bytes, and nothing is written into your project.

Install note: the `.deb` bundles MarkItDown with its PDF/Word/PowerPoint/Excel extras so installing stays offline. That is about **100 MB of wheels** (the package is
~100 MB and ~500 MB on disk after install), mostly `onnxruntime`/`magika` (file-type detection), `numpy`/`pandas` (Excel) and `pillow`. To slim it down, edit the
`markitdown[...]` line in `backend/requirements.txt` (for example drop `xlsx,xls` to avoid pandas/numpy) before building. From source: `pip install -r backend/requirements.txt`.

## Uninstalling cleanly

`sudo apt remove zeus` closes the app and then removes, **for every user who used it**, the folders `~/.zeus` and `~/.local/share/zeus` (database, settings, history, logs),
and the desktop window's own storage (`~/.local/share`, `~/.cache`, `~/.config` of `ai.zeus.desktop`). Nothing else is touched: not your project files and **not the `.zeus` folder inside your projects**
(their saved conversations and project memory belong to the project and come back when you open it again), not Ollama or its models. The cleanup runs as each user (never as root), deletes only files it knows, and never follows a symlink. To keep your data when uninstalling, create an empty file `~/.zeus/keep-data` first. Upgrades and `apt install --reinstall` never remove anything.
If Zeus-Agent was already removed by an older version, `cd backend && .venv/bin/python -m app.maintenance.cleanup --dry-run` (from a source checkout) lists what is left and, without `--dry-run`, removes it.

## Starting over: reset to a fresh installation

**Settings → Reset Zeus-Agent…** (or `/reset`, in the app and in the terminal) shows exactly what Zeus-Agent has saved and removes only what you tick, after you type `RESET`:
conversations, projects and settings (the database), the `.zeus` history and memory folder of each project, `~/.zeus/settings.json` and `state.json`, logs and terminal history. It never touches your own project files, Ollama and its models, or the
installed program (`sudo apt remove zeus`). It only deletes files it knows by name, never follows a symlink, and refuses requests that come from a web page. Afterwards the app starts as on a first run.

## Memory and skills

- **Memory that follows you.** Besides the project's notes there are two small stores in `~/.zeus/memories/`: `USER.md` (who you are: preferences, how you like answers; 1,375 characters)
  and `MEMORY.md` (Zeus-Agent's own notes across projects: facts about this computer, conventions, lessons; 2,200 characters). They start every conversation, with their usage shown
  ("[67% — 1,474/2,200 chars]") so the agent knows when to tidy up. The agent changes them with its `memory` tool (add, patch, remove; it asks like any write; entries that look like
  instructions or hide text are refused), you edit them in the Memory window (`/memory`, tabs About you / Zeus-Agent's notes) or by hand. The `search_history` tool finds things said
  in earlier conversations of the project.
- **Skills, chosen by the engine.** A skill is a short procedure in `SKILL.md` (built in: Python and Node projects, tests, debugging, review, git, docs, refactoring, web pages, REST APIs;
  yours in `~/.zeus/skills/`; the project's in `.zeus/skills/`; a skill with the same name replaces the one below it). Small local models rarely call a "use skill" tool at the right moment, so
  for each request Zeus-Agent looks at the project (files: python, node, web...) and at the request (words: fix, test, docs, git...), scores every skill by its `triggers`, `tags`,
  `applies_to` and description, and puts the best three into the prompt for that turn; the chat says which and why ("Using the skill Writing tests (“tests”, tag test)"). Turn this off with
  `Choose skills automatically` in the Skills tab or `/skills auto off`; `/<name> request` still applies one by hand; the Orchestrator's stages use them too.
- **Skills tab and `/skills`.** The Skills tab (right pane; the sidebar's Skills button) lists them with where they come from, which were used for the last request, a "try a request" box that
  shows what a request would get, and the creator: describe a skill (or learn it from the conversation) and a **local model writes it**; you read and edit the draft and save it for the
  project or for every project. In the terminal: `/skills`, `/skills try`, `/skills new`, `/skills learn`. The agent can also save a skill itself (`save_skill`, after you approve) when a
  workflow worked.

## The learning loop and the orchestration tools

- **Learning loop** (`backend/app/agents/learning.py`). After a request that completed with tools, a background review decides whether anything is worth keeping. It is due every 8 turns,
  after 6 tool calls, after an error that was then solved, or after a correction from you. One model call sees the recent conversation, what is already remembered and the skills that exist,
  and answers with memory changes (add, patch, remove), at most one new skill and fixes to skills that were used. Everything written passes the same checks as the tools (size limits,
  injection scan, no duplicates), the chat says what was kept ("Learned: …"), and nothing is written in read-only mode. The agent can also improve a skill it used with `skill_patch`.
  Off with the Skills tab checkbox or `/skills learning off`; the thresholds are the settings `learn_memory_every` and `learn_skill_calls`.
- **`todo`**: the plan for a job of three or more steps (id, content, status, optional parent; one item in progress). It is shown as a plan card and in the terminal, and kept with the conversation.
- **`clarify`**: one to five questions with up to four choices each (and always free text) when the request is ambiguous. The answers come back to the agent; skipping or no answer in 15 minutes
  tells it to use its judgment. A subagent cannot ask.
- **`execute_code`**: a Python script that calls `read_file`, `list_files`, `search_files`, `create_file`, `edit_file`, `run_command`, `git_status` and `git_diff` as functions, for jobs with loops.
  The script itself needs the run-command permission and each call it makes is checked like a direct one; at most 50 calls, 300 seconds and 50,000 characters of output; it does not see the app's
  environment secrets.
- **`delegate_task`**: up to three subagents at once, each with a goal, context and a role (`explore` read-only, `write` files, `full` also commands) limited to what the parent may do. They work
  in temporary conversations, cannot ask, plan, remember or delegate, and only their reports return. Permission requests name the subagent.
- **In the Orchestrator** the design stages can use `todo` and `clarify` (ask once, before writing, only when the request leaves something open) and the building stages `todo`, `execute_code` and
  `delegate_task`; every stage and repair round also gets the skills that fit it, and after the last stage the **Deployment** step has an agent with the deployment skill write a Dockerfile,
  a compose file and `docs/deployment.md` and name the command that **Deploy** then runs in a terminal window.

## Memory: project notes and long conversations

- **Project memory** (`<project>/.zeus/memory.md`) is a short Markdown file of lasting facts: the stack, conventions, the test command, your preferences. Every turn of
  every conversation in the project starts with it, so a new session is no longer a blank slate. Edit it in the desktop app (`/memory`, or Settings → Project memory),
  by hand, or say "remember that tests run with pytest -q": the agent calls its `remember` tool, which asks for your approval like any other change. It stays on your
  computer, is never committed, is size-limited and is given to the model as background notes that never override your request or the permission rules.
- **Rolling summary.** The full transcript is always kept. When what would be sent to the model reaches 75% of the context window, the older part is summarised by the
  same model (goal, decisions, files, state, next steps, preferences) and only that summary plus the newest messages are sent. Later summaries fold in the previous one.
  `/compact` does it now, `/summary` shows it, `/summary reset` undoes it, `/context` and the meter beside the prompt box show how full the window is.
- **Commands in the prompt box.** Type `/` in the desktop app: a menu lists every command (↑↓ choose, Tab completes, Enter runs). Commands either open the matching part of the
  interface (`/memory`, `/models`, `/best`, `/tokens`, `/changes`…) or show their result in the conversation (`/context`, `/compact`, `/help`…).

## Which model for which job (Models window → "Best for your hardware")

Zeus-Agent reads your GPU and RAM and ranks open models for **coding, agentic coding, agents, chat and reasoning, vision and documents** using
[Arena](https://arena.ai)'s blind human votes (CC BY 4.0), as compiled by [FreeLLMArena](https://freellmarena.com). Each model gets a verdict for *your* computer
(runs on the GPU, GPU plus RAM, CPU only, too large), an estimated speed, a table of every quantization (file size, where it runs, quality loss), the
matching `ollama pull` command and a link to Hugging Face. A family's page in the Models window also shows its Arena score and rank.
In the terminal: `/best`, `/best coding`, `/best agents all`. A snapshot ships with the app; **Refresh** fetches the newest rankings (one plain request to
freellmarena.com, nothing about you is sent). Scores say which answers people prefer, not that a model passes a test suite; speeds are estimates (about ±30%).
Not affiliated with Arena or FreeLLMArena.

## Ollama

Zeus-Agent runs its models with [Ollama](https://ollama.com) and is built around it: the Models window browses the whole Ollama library, downloads, unloads and uninstalls models
(`ollama pull`, `ollama rm`), and **Auto** mode picks a coding or a reasoning model from what is installed. The chosen model is loaded as soon as you pick it (the status under the
model dropdown shows the progress, and Enter waits for it). If Ollama is missing or not running, Zeus-Agent says so and points to the setup steps at
[zeus-agent.web.app](https://zeus-agent.web.app). In the terminal, `zeus --cli --continue` resumes the conversation you had in the desktop app, model included.


A model that is slow to answer (a large model on a CPU or a small GPU reading a long prompt) is waited for up to 30 minutes; set `ZEUS_MODEL_TIMEOUT` (seconds) to change that.

## Where your data lives

Everything about a folder is kept **in that folder** and everything about the tool is kept **in the tool's home**, so projects are portable between Zeus-Agent installations and nothing of a project is left behind when its folder is deleted.

| Location | Contents |
|---|---|
| `<project>/.zeus/chat/sessions/<id>.json`, `chat/usage/<id>.jsonl` | The folder's **chat**: one file per conversation (messages, tool calls, model, context size, token counts) and its token usage (one line per model call, written as each call ends; the Token usage window's graphs are rebuilt from these) |
| `<project>/.zeus/orchestrator/` | The folder's **Orchestrator**: `state.json`, `console.jsonl`, run logs, `pipelines/<id>/` for more pipelines, and its own conversations in `orchestrator/sessions/` and `orchestrator/usage/` |
| `<project>/.zeus/memory.md`, `skills/`, `agents/`, `project.json`, `README.md`, `.gitignore` | Notes about the project, its own skills and agents, project info; `.gitignore` contains `*` so history is **never committed** by accident |
| `~/.zeus/settings.json`, `state.json` | The **tool's** settings (Ollama endpoint, default model and context, switches) and where you were (written by the desktop app and by `zeus --cli`, which resumes it with `--continue`). No list of projects, no conversations of a folder |
| `~/.zeus/skills/`, `agents/`, `memories/` | Your skills and agents for every project, and the notes about you and Zeus-Agent's own notes (`USER.md`, `MEMORY.md`) |
| `~/.zeus/chat/<id>/session.json`, `usage.jsonl` | A conversation that has **no folder** (yet). When you give it a folder its files move into that folder's `.zeus/chat/` |
| `~/.local/share/zeus/zeus.db` | An **index** of the folders (so lists and searches are fast), logs and terminal history. It is a cache: it can be lost and is rebuilt as folders are opened |

`<id>` is the conversation's own id, the same on every computer (not a counting number), so a folder copied to another computer finds its conversations, token usage and Orchestrator pipelines there. When you open a folder,
Zeus-Agent reads its `.zeus` and brings its conversations back; a folder whose files were deleted, moved or lost is **forgotten** (with its conversations in the index) instead of lingering in the lists, so deleting a project folder in your file manager removes the project and its history from the Orchestrator and the chat.
Removing a project in Zeus-Agent never deletes its `.zeus`. Older versions kept `.zeus/sessions` and `.zeus/usage`: these are moved to the new layout the first time the folder is opened.
Uninstalling (`sudo apt remove zeus`) deletes the whole of `~/.zeus` and the database for every user, and never anything inside a project (create `~/.zeus/keep-data` to keep them). Safety: **permissions are never read from `.zeus/`** (a cloned repo cannot pre-grant
itself "trusted" mode), imported sessions are schema-validated and size-limited, and the agent's file tools cannot write to `.zeus/`.

## Permissions

| Mode | Behaviour |
|---|---|
| Read only | Agent can read; every write/command is denied (no prompt) |
| Approval | Reads allowed; everything else asks (default) |
| Trusted | File create/edit and ordinary commands allowed **inside the workspace**; delete, package install, git commit/push still ask |
| Custom | Per-operation allow / ask / deny |

Always enforced, in every mode: paths must resolve inside the project (`..` and symlink escapes rejected);
existing files are never overwritten by `create_file`; `sudo`, `su`, `rm -rf /`, pipe-to-shell and similar
commands are blocked outright. "Approve for Session" is scoped to the exact operation (same action + same
file/command), not to a whole category.

> Limitation: commands run as your user in a normal shell. Zeus-Agent shows you the exact command and gates it, but it
> does not sandbox it — approve commands the way you would paste them into your own terminal.

## Tests

```bash
cd backend && .venv/bin/python -m pytest      # permissions, path safety, tools, runner, agent loop, learning, orchestrator, API (808 tests)
cd frontend && npm test && npm run build      # unit tests (189) + typecheck + production bundle
backend/.venv/bin/python scripts/e2e/run.py   # end-to-end: real GUI and terminal app against a fake Ollama (40 cases)
python3 scripts/manual/real_model_demo.py --parent /tmp/zeus-demo --name zeus-notes   # REAL-model demo (needs running backend + Ollama)
```

## Repository layout

```
backend/      FastAPI backend and terminal app, organised by feature: core, system, modelconnectors, modelhub, toolchain, agents, orchestrator, memory, workspace, documents, maintenance, mcp, api, cli (+ tests that mirror them)
frontend/     React + TypeScript + Tailwind UI (feature folders under src/features)
src-tauri/    Tauri 2 desktop shell (spawns/stops the backend) and app icons
packaging/    build-deb.sh, version.py, make-wheelhouse.sh, Debian postinst/prerm
scripts/      e2e/ (end-to-end suite), manual/ (one-off real-model and browser checks), data/ (data updaters), run-backend.sh (dev)
docs/         ARCHITECTURE.md, STRUCTURE.md (the map and the layering rules), COMMANDS.md (zeus --cli reference), agentic/ (requirements, design, development, testing and agent orchestration), screenshots
```

## Orchestrator

**Orchestrator** (the card beside New chat, Open folder and New project on the start page): a project-scoped development pipeline, not a chat. The **Studio** page shows every pipeline of every project at once (progress, the agent working now, approvals waiting, failures, the flow of each pipeline, an activity log and a creation log of the files the agents made); a project can have several pipelines side by side. Its projects are kept apart from the normal ones: there is nothing to set up first, you open any folder from any location, or create a new project folder in a location you choose, and any normal project can be moved into the Orchestrator (and back). Seven stages, each one an
agent run that writes one document in `<project>/docs/`: requirements (`01-srs.md`), system design (`02-system-spec.md`), architecture (`03-hld.md`), detailed design
(`04-lld.md`), implementation (code in `src/`, `05-coding-notes.md`), testing (`06-test-plan.md`, tests in `tests/`) and verification (`07-test-results.md`, written from the
project's real test runner). You approve or edit each document before the next stage can start (approving starts the next stage; tick **Auto proceed** to approve and continue automatically, stopping at a failure); progress and approvals are in `<project>/.zeus/orchestrator/state.json` and every
run adds a line to `runs.log` there. A stage stops, with the reason shown, on a denied permission, the step cap, a loop or an error, and after three failures in a row until you reset it.
A change request is recorded in `docs/CHANGELOG.md` and marks the stages it touches as needing to be redone and approved again. Code: `backend/app/orchestrator/`,
`api/routes/orchestrator/`, `frontend/src/features/orchestrator/`. This is the product feature; `docs/agentic/` describes how Zeus itself is built.

**Documents for Obsidian.** Every pipeline document is written in Obsidian's Markdown: YAML properties (title, tags, stage, project, dates), `[[wikilinks]]` between the documents (by their path from `docs/`, so pipelines do not clash), callouts for assumptions, risks and decisions, and Mermaid diagrams. Zeus-Agent adds what the model leaves out and keeps an `index.md` note (the request, a table of the phases with links and status, a status-coloured Mermaid map). The Document tab's **Open in Obsidian** button opens the `docs/` folder as a vault (or the document you picked); the first time, `docs/.obsidian/app.json` is written so links use full paths, and an existing one is never changed. Obsidian itself is not needed for the documents to read well as plain Markdown.

**Code comments.** The built-in **Doxygen comments** skill is always given to the implementation phase and to the debugger: a `@file`/`@brief` block per file, `@brief`, `@param` and `@return` on every class and function (the comment style of the language: `/** */` for C, C++, Java and JavaScript, docstrings with Doxygen tags for Python, `///` for Rust), and a `Doxyfile` (`INPUT = src`, `OUTPUT_DIRECTORY = docs/api`). In chats it is chosen like any skill when you ask for Doxygen or for documented code.

**One prompt, a pipeline beside it.** The Orchestrator's centre is split in two: the **conversation** on the left with a single prompt box and the **pipeline** on the right (the phase rail, one card per phase with its live steps, Approve and Run, then Launch and Deployment). There are no modes to pick: Zeus-Agent works out whether what you typed is a **new request**, **feedback** on a phase, a **change request** or an **error to debug**. A small model decides (the smallest installed chat model, or the one set as `intent_model`; if it cannot, simple rules do: no request yet is the request, error text is for the debugger, a phase waiting for review means feedback, a finished project means a change), or you say it yourself by starting with `/request`, `/feedback`, `/change` or `/debug`. A new request in a project that already has one starts another pipeline. The message appears in the conversation labelled with what it was taken as, and what comes back (a phase is ready for review, an approval, what the debugger found and changed) arrives as replies in the same conversation, which is kept with the pipeline. Each phase card has a **console**: every line the agent prints, the tools it calls and the output of the commands it runs, added at the bottom as it happens, following the newest line while you are at the bottom and scrollable to the top (earlier lines load as you scroll up). The lines are stored in the project (`.zeus/orchestrator/console.jsonl`, about 6,000 lines at most), so they are there after a reload or a restart. While a pipeline is running (a phase, the debugger or the deployment) its panel shows a **Stop** bar, and the running phase has a Stop of its own: a stopped phase is marked "You stopped it.", is not counted as a failure, does not start the next phase, and has a **Retry** button. The right pane keeps Files, Document, Run (the report of the run on top and its timeline below, which can be maximized), Usage and Settings. The left panel has a **Skills** tab like the chat's: the skills available, which of them the Orchestrator's agents used and in which phases, a box to try a request, and the creator.

**Debug prompt.** Errors and concerns typed into the prompt box are for continuous development: paste an error or a log, or describe a concern, and a debugger agent reads it together with what Zeus-Agent already knows (the project request, the last Launch output, the last test results, the earlier reports), runs the program or the tests to see the real error, fixes the code with the smallest change, runs the tests again and reports the cause, the files it changed and the test result. It asks permission like any stage, uses the skills for fixing, and can ask you a question. Every report and result is kept in `docs/debug-log.md` and the changelog, and each new report is sent with what the earlier ones found, so you can keep going until it works. A failed **Launch** puts its error into the prompt box, to be sent to the debugger.
Zeus-Agent also **learns from its own work** (after Hermes Agent's learning loop): after a request that took real work, an error that was solved or a correction from you, it looks back in the background and keeps what is worth keeping, a note about you or the project, a new skill, a fix to a skill it used, and says so in the chat ("Learned: ..."); turn it off in the Skills tab or with `/skills learning off`. Agents plan with **todo** (a plan card that fills in as they work), ask you with **clarify** (questions with choices), run a script that calls the tools in a loop with **execute_code**, and hand independent pieces to up to three subagents with **delegate_task**; the Orchestrator's stages use them too (the design stages ask once when the request leaves something open). Verification repairs until it passes: when the real tests fail, the coding model fixes the code and the tests run again, round after round (at most 12), each repair told what the earlier ones tried; it stops for a human only when repairs stop changing the result or the limit is reached. Obsidian documents and Doxygen comments are built-in skills the Orchestrator always applies to the phases that write a document or code. Each Orchestrator project under a workspace has a trash icon to delete it (the folder is kept unless you tick "Also delete the project folder"). The Orchestrator uses skills too: each phase, repair round and change request gets the skills that fit it (testing gets the testing skill, a failure the debugging skill, a change request the change-request skill; the phase card shows which), and after the last stage **Prepare deployment** has an agent with the deployment skill write a Dockerfile, a compose file, an environment example and `docs/deployment.md` and name the command that deploys it, and **Deploy** runs that command in a terminal window. "Make a skill from this run" keeps what worked for next time. The Orchestrator's right pane starts with a **Files** tab (the project folder, with a right-click menu for files and folders), and when every stage is approved a **Launch** button runs the finished project by what it is: a web server is started and opened in your browser, a web page is opened, a terminal program runs in a terminal window, a window program is started (the gear changes the kind, command or port; Stop ends a server it started).

## Roadmap

Planned: MCP servers (`backend/app/mcp/`). Out of scope for now: retrieval over projects (RAG) and dashboards.

## License

[MIT](LICENSE) © 2026 Ayrus498

## Terminal UI (`zeus --cli`)

```bash
cd ~/my-project
zeus --cli                  # opens in the current folder (also: zeus-cli; plain `zeus` opens the desktop app)
zeus --cli ~/other-project  # or give a folder
zeus --cli -m auto --permission-mode trusted
zeus --cli -c               # continue the latest conversation of this folder
zeus --cli -p "explain src/main.py"   # one prompt, print the answer, exit
```

The welcome screen shows the Zeus-Agent app icon (drawn as terminal pixels, in true colour) on the left and, on the right, the model, context window, permissions, project folder, Ollama status and your CPU, GPU/VRAM, RAM and OS. Type to chat; type `/` for the command menu (arrow keys and Tab). The full command reference with screenshots is in [docs/COMMANDS.md](docs/COMMANDS.md).

<p align="center"><img src="docs/screenshots/cli-01-banner.png" alt="zeus --cli welcome screen" width="760"></p>

| Command | What it does |
| --- | --- |
| `/settings` | Menu: **Models** (use, download by family with search, manage: use / unload / uninstall, Auto mode), **Ollama endpoint**, **Current model**, **Installed models**, context window, permissions, **About** |
| `/ollama-model` | Pick from your installed models, grouped by family; type to search (also `/ollama-model qwen3:8b`) |
| `/ollama-ctx` (alias `/ollama-ctxt`) | Context window: 8K to 128K, the model's maximum, or a custom size (also `/ollama-ctx 32k`) |
| `/permissions` | **Read only**, **Approval mode** or **Trusted workspace** |
| `/project [path]` | Change the project folder (default: where you started `zeus --cli`); with no path, pick a recent one or type a path with Tab completion |
| `/mission <file>` | Run a Markdown, Word, PDF... document as a goal-driven mission (non-Markdown is converted with MarkItDown) |
| `/new`, `/resume` | New conversation, or continue an earlier one |
| `/changes [file]` | Files Zeus-Agent changed, or the diff of one |
| `/usage`, `/status`, `/doctor`, `/about`, `/clear`, `/help`, `/exit` | Utilities |
| `/shell <command>` (or `!command`) | Run a shell command in the project folder and print its output in the message window, e.g. `/shell ls -la` or `/shell git status` (each command runs in its own shell, so `cd` does not stick: use `/project`; Ctrl+C stops it; 2-minute limit) |
| `/copy` | Copy the last answer or command output to the clipboard |
| `/fold`, `/unfold` | Fold every earlier prompt to one row / open them all (or click a `▾` / `▸` row to fold just that prompt and its output) |

<p align="center"><img src="docs/screenshots/cli-02-slash-menu.png" alt="The slash-command menu" width="380"> <img src="docs/screenshots/cli-04-permissions.png" alt="/permissions" width="380"></p>

The screen is a chat layout: the message window on top (it scrolls; PageUp/PageDown or the mouse wheel) and the rounded input box pinned to the bottom row, with a status line under it. Everything Zeus-Agent prints appears above the box as organised cards instead of raw text: the model's answer is parsed as Markdown into a titled **Zeus-Agent** card (headings, lists, tables, and code blocks in their own box with the language on the edge; tool-call JSON the model printed is dropped), every command, whether you ran it with `/shell` or the agent did, becomes one box with the command on top, all of its output inside, and the exit status and time on the bottom edge (green on success, red on failure; `git diff` output is colour-highlighted), reads and file edits are one-line rows, and your own messages are shaded bubbles. While something runs you see a live preview above the box; selection lists and the `/` command menu open inside the screen without moving it. You can keep typing while Zeus-Agent works; messages are queued. Because the app captures the mouse for scrolling, select text with Shift+drag or use `/copy`. Keys: Enter sends, Alt+Enter (or a trailing `\`) adds a line, Ctrl+C stops a running answer, Ctrl+D exits. While Zeus-Agent works it shows "Thunderstorm is approaching…"; permission requests appear inline with the diff or command and the choices Yes / Yes for this session / No.
