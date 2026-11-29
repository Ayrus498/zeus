# Zeus-Agent release notes

## 0.2.2: UNRELEASED, project memory, rolling summary, command menu, model benchmarks (2026-11-23)

### New
- **Approval markers on workspaces too.** The yellow exclamation mark now also appears on a workspace folder and on the Studio button (with the number of documents waiting), and on a workspace group in the Studio, besides the project and pipeline rows.
- **Orchestrator Studio, several workspaces and several pipelines.** The Orchestrator can have several workspace folders, and a project can have several pipelines (each with its own request, stages, approvals, documents in `docs/<name>/`, state and logs) that run side by side. The new Studio page shows every pipeline of every workspace: progress, the agent working now with its model and last step, approvals waiting, failures, the flow of each pipeline (with repair loops), an activity log and a creation log of the files the agents made. New pipelines are made from the project's list in the left column.
- **Orchestrator projects are kept apart from normal projects.** The Orchestrator now has its own workspace folder and its own project list; its projects no longer appear in the chat sidebar or on the start page, and its conversations are not in the recent chats. A normal project that lies below the workspace folder shows a "Make Orchestrator project" button in the chat sidebar (and "Use in Orchestrator" in the Orchestrator's list); an Orchestrator project can be moved back. Projects that already had a pipeline move to the Orchestrator automatically.
- **Fix: the Orchestrator no longer jumps to a chat session** when you add a project from inside it. Open folder and the new New project button in the Orchestrator's project list add the project and select it there, instead of opening it as a chat.
- **Orchestrator: tests are found wherever the generated project keeps them, and the Document tab lists the documents.** Verification now looks for a runnable test command in package.json files in sub-folders (code in `src/`), mocha/jest/vitest tests that live outside the folder with the runner, Go, Cargo, Python and a `Run:` line in the test plan, instead of only the project root; stage 6 fails early with a fix when tests were written but cannot be run, and the tester is told to leave tests runnable with one command. A missing test runner no longer counts as a failed attempt. The Document tab shows the documents created (top) and the selected document (below).
- **Orchestrator: approvals alert, Kanban board, resizable panes.** A yellow exclamation mark appears next to a project in the Orchestrator's list (and "N approvals needed" in the header) while a document waits for approval. The new Board layout shows the phases in To do, In progress, Needs approval, Failed and Done columns; drag a card to In progress to run it or to Done to approve it. The left and right panes can be dragged wider or narrower with the mouse, and the widths are remembered. Errors in the Orchestrator now show as pop-up messages instead of going unseen.
- **Orchestrator: Auto proceed.** Approving a document now starts the next stage by itself. A new **Auto proceed** box in the header makes the pipeline approve each finished stage and continue without waiting, until the last stage or a failure (a failed stage, a denied permission, the step cap or Stop ends it, and everything approved so far stays approved). Turning it on while a document waits releases it. The choice is saved with the project.
- **Token usage Export and Import.** The Token usage window has Export (the conversation on screen, or all conversations, as a JSON file; a copy button puts it on the clipboard) and Import (open or drop an exported file) to look at the same charts from a file, on this or another computer. An imported file is checked, never written to the database, and shown with a banner until you go back to live data.
- **Zeus-Agentic Orchestrator** now opens in a layout like a chat session (projects and runs on the left, the pipeline as a conversation with a prompt box in the middle, Document / Timeline / Report / Usage / Settings on the right) and names itself in the window heading. Each run is logged step by step; failing tests get up to two repair rounds; a read-only report per run can be exported to `docs/08-run-report.md`; change requests pick the stage they start at and re-run the tests.
- **Pages and services open in the Browser tool by themselves.** An HTML page the agent writes, or a web service a command starts (a dev server, `python -m http.server`, Flask...), opens in the Browser tool on the right; the `Auto` button in the tool turns that off. Pages are served from the project with a sandbox, so they cannot reach Zeus-Agent's API. HTML files in the file tree get an open-in-browser button at the right end of the row.
- **Right-click menu in the file tree**: Open, Open in browser, Open in file explorer, Open with (the applications installed for that file type), Copy path, Copy relative path, New file, New folder, Rename (F2) and Delete (Del, moved to the trash).
- **Orchestrator.** A fourth card on the start page opens a project's development pipeline: requirements, system design, architecture, detailed design, implementation, testing and verification. Each stage is an agent run that writes one document in `<project>/docs/`; you approve or edit it before the next stage starts, verification records the output of the project's real tests, and a change request marks the stages it touches to be redone. Progress and the run log are in `<project>/.zeus/orchestrator/`.
- **Closing frees resources.** When Zeus-Agent closes (window or `zeus --cli`), it stops running answers and commands and unloads the models it loaded from GPU/VRAM/RAM (never a model another program loaded). The desktop shell calls `POST /api/system/release`, then ends the backend with SIGTERM (kill only after 5 s).
- **New chat, New agent, Skills** above the conversations in the sidebar. A **chat** needs no folder: it starts with no project. The first time the agent needs files it saves them in a folder of the chat's own (`~/.local/share/zeus/workspace/chat-<id>/src`), says where in the chat, and the **folder button under the prompt box** (like Claude's) shows it and moves the conversation to a folder of your own, or back to none. An **agent** is a persona a chat can start with: its own instructions, and optionally a model and a limit on the tools it may use; choose it in the New chat window. A **skill** is a pack of instructions: the agent sees the skills' names and descriptions and loads one (`use_skill`) when a task matches, or you apply one with `/<skill> <request>` in the prompt box. Agents and skills are plain Markdown files you can edit and share: `<project>/.zeus/agents/<name>.md` and `<project>/.zeus/skills/<name>/SKILL.md` for one project, `~/.zeus/agents` and `~/.zeus/skills` for every project (a project's entry wins over a user-wide one with the same name). Reset keeps them: they are yours, not saved state.
- **Start page.** The desktop app opens on a start page instead of straight into the last project: **+ New chat** (a new conversation in your most recent project), **Open folder…**, **New project…**, and a **Recent** list of projects with their folders. Click a recent project to resume its latest conversation; click the Zeus-Agent title in the sidebar to come back to the start page.
- **The package is about 10 MiB instead of 108 MiB.** The document converter (MarkItDown with its pandas, numpy and onnxruntime stack, about 350 MB on disk) is no longer in the package. Attaching a PDF, Word, PowerPoint or Excel file for the first time asks once, then downloads it into `~/.local/share/zeus/docs-packages` (desktop and terminal). Needs the network once; Markdown and text attachments never need it. `lxml` is pinned below 6.2 because 6.2.0 breaks every `.docx` conversion.
- **Faster start of the desktop window.** The code editor (Monaco) now loads only when you open a file or a diff: the main script went from 3.6 MB to 0.9 MB. Closing a diff no longer raises a "TextModel got disposed" error.
- **One build command.** `make deb` (also `make setup`, `make test`, `make e2e`, `make release TAG=...`, `make clean`). The build now stops instead of silently skipping the tests when `backend/.venv` is missing (`ZEUS_ALLOW_NO_TESTS=1` overrides, loudly). The wheelhouse moved to `build/wheelhouse`; `packaging/build_deb.sh` is gone, use `build-deb.sh` or `make deb`.
- **Reset to a fresh installation.** Settings → Reset Zeus-Agent… (or `/reset`, also in the terminal) lists what Zeus-Agent has saved with sizes and removes only what you choose, after you type `RESET`: conversations and settings, each project's `.zeus` history and memory, the `~/.zeus` copies and logs. Your project files, Ollama and its models are never touched.
- **Project memory.** Every project has a short notes file (`.zeus/memory.md`) that every conversation starts with, so a new session no longer forgets the stack, conventions and your preferences. Edit it in the app (`/memory`), by hand, or ask Zeus-Agent to "remember" something (it asks for approval first). Private to your computer and never committed.
- **Rolling summary.** Long conversations are summarised automatically at 75% of the context window: the older part becomes a short structured summary and only that plus the newest messages are sent, so the model keeps the thread instead of silently losing the start. `/compact`, `/summary`, `/context` and a context meter beside the prompt box. The full transcript is always kept.
- **Commands in the desktop prompt box.** Type `/` for a menu of commands (↑↓, Tab, Enter) that open the matching window or show their result in the conversation: `/context`, `/compact`, `/memory`, `/remember`, `/engine`, `/best`, `/permissions`, `/help` and more. The same memory and context commands exist in the terminal.
- **Best models for your hardware.** The Models window has a new view with Arena's human-vote rankings for coding, agentic coding, agents, chat, vision and documents. Zeus-Agent reads your GPU and RAM and tells you, for every model, whether it runs on the GPU, spills into RAM, runs on the CPU or is too large, with an estimated speed and a table of every quantization (size, where it runs, quality loss). It picks the best model that is comfortable to use, the highest-quality one that runs slowly, and the matching `ollama pull` command. Each model family's page shows its scores too. Terminal: `/best`. Source: Arena (CC BY 4.0) via freellmarena.com; a snapshot ships with the app and Refresh fetches the newest.
- **End-to-end test agent** (`scripts/e2e/`): drives the real GUI in Chromium and the real terminal app in a pseudo-terminal, including the GUI-to-CLI `--continue` hand-over, and gates `build-deb.sh`.
- **`~/.zeus/state.json`** records the project, conversation, model and context you were using, from either client. `zeus --cli --continue` resumes the conversation you had in the desktop app.

### Changed
- **Zeus-Agent is focused on Ollama.** There is no engine to choose any more: no Engine dropdown, no "Help me choose", no llama.cpp window, no GGUF downloads from Hugging Face, no `/engine`, `/llamacpp` or `--engine`. The Models window, Auto mode, model loading and the benchmarks are built around Ollama; a missing Ollama is detected and the setup steps are at https://zeus-agent.web.app. Models downloaded earlier into `~/.local/share/zeus/models` are no longer used or managed; delete that folder by hand if you do not need them.
- **`sudo apt remove zeus` now cleans up after itself.** It closes Zeus-Agent (which used to keep running from deleted files and write its data again), then removes, from every user's home folder, the settings, conversation history, logs and desktop window data. A project's own `.zeus` folder (saved conversations and project memory), your project files, Ollama and its models are never touched. Create `~/.zeus/keep-data` to opt out; upgrades and reinstalls remove nothing.

### Fixed
- **"HI" made small models call tools and loop.** A model such as Gemma 1B answered a greeting with `list_files`, repeated it on the empty folder, and the run ended with "the model kept repeating the same action". Now: messages that are only conversation (hi, thanks, how are you, what can you do) are answered without tools and with a short chat prompt that does not list any tool; a model that repeats a tool call is first told what the tool answered and asked to take another step or answer; and before giving up it gets one last turn that must answer in plain words. The error appears only if even that fails.
- **Choosing a model with no project open did nothing.** On a fresh install or right after a reset, picking a model in the dropdown was silently ignored. The choice is now remembered for your first conversation, the dropdown shows it, and a message says so; a new conversation without a project explains that a project is needed.
- Links to Hugging Face, FreeLLMArena and the Zeus-Agent project now open in your browser; only Ollama links did before ("Could not open the browser").


## 0.2.1: Zeus-Agent name, Ollama library in the Models window, detached launch and scrolling (2026-11-23)

### New
- **The Models window shows the whole Ollama library.** Models that are not in Zeus-Agent's built-in guide, for example `ornith`, are now listed under "Ollama library" (about 270 families from ollama.com, most popular first, refreshable) with their description, capabilities, parameter sizes, pull count, `ollama pull` command and a Download button for each version with its size and whether it fits your machine.
- **Search reaches ollama.com.** Typing in the Models search box also searches the Ollama library for official and community models (community models are marked and carry a warning). Only the text you type is sent. The list works offline from the last copy.
- Installed models are attached to their library family instead of appearing separately.

### Changed
- **`zeus` frees the terminal.** Typing `zeus` opens the app in its own session and returns the prompt at once. Closing the terminal no longer closes the app, and its output goes to `~/.local/share/zeus/zeus.log`. `zeus --foreground` keeps it attached; launching from the application menu is unchanged.
- **Scrolling while Zeus-Agent writes.** You can scroll up in the conversation, in a command's output and in a streaming code block, and the view stays where you put it. It follows the newest text again when you scroll back to the end, or press the new "Jump to latest" button.
- **The product is named Zeus-Agent** in the app, the terminal UI and the docs, and `zeus --cli` opens the terminal UI. The command is still `zeus`; `zeus -code` keeps working.
- Run, execute and launch now mean executing a file for the agent (it runs `./swap.out` instead of reading it).

### Download and upgrade
`zeus_0.2.1_amd64.deb` (about 107 MiB, Ubuntu/Debian amd64)  
SHA-256: `19ca559948b857560947681edef3df6f0df42a34658e2edd63e2905ecc9898ce`
```bash
sudo apt install --reinstall ./zeus_0.2.1_amd64.deb
```
Your projects, conversations and settings are kept.

### Docs
- New `docs/agentic/`: requirements, design, development, testing and agent orchestration for developing Zeus-Agent with a team of specialised agents.

## 0.2.0: terminal UI, model management and settings (2026-11-18)

The headline of this release is **`zeus --cli`**, a full terminal version of Zeus-Agent, plus a much better Models window
and a new Settings menu in the desktop app.

### New: `zeus --cli` (terminal UI)
- Run `zeus --cli` in any folder to open Zeus-Agent in your terminal. That folder is the project; `/project` changes it.
- Welcome screen with the Zeus-Agent thunder-bolt drawn as terminal pixels, with session and device information
  (model, context, permissions, project, Ollama, CPU, GPU/VRAM, RAM, OS) beside it.
- Full-screen chat layout: scrolling message window on top, the input box pinned to the bottom with a placeholder.
- Slash commands with a live menu: `/settings`, `/ollama-model`, `/ollama-ctx`, `/permissions`, `/project`,
  `/mission`, `/new`, `/resume`, `/changes`, `/usage`, `/status`, `/doctor`, `/about`, `/copy`, `/clear`, `/help`, `/exit`.
- **`/shell <command>`** (or `!command`): run a shell command in the project folder and see its output in a box with
  the exit status and time (green when it worked, red when it failed), with a live preview while it runs.
- **Organised output:** the model's reply is parsed as Markdown into a titled answer card, code blocks get their own
  box, tool-call JSON is hidden, reads and edits are one-line rows, and your messages are shaded bubbles.
- **Fold and unfold:** click the arrow row of a prompt to hide or show that prompt's output; `/fold` and `/unfold`
  do all of them at once.
- Inline approvals for file changes and commands (Yes / Yes for this session / No), shared permissions with the desktop app.
- Options: `-m`, `--ctx`, `--permission-mode`, `-c` (continue), `-p` (one prompt, print the answer, exit).
- Full reference with screenshots: [docs/COMMANDS.md](docs/COMMANDS.md).

### Improved: Models window and Settings
- **Models window** (Settings → Models): searchable, with collapsible families (Qwen, DeepSeek, Llama, Gemma…).
- **Details for every model:** what it is for, example prompts, and the latest details fetched live from ollama.com.
- **Uninstall** button next to Use, to remove models you no longer need (with a confirm step).
- **Settings drop-up menu** with Models, Ollama endpoint, Current model, Installed models and **About**
  (version, founder, GitHub, platform, CPU, GPU and VRAM, RAM and swap, read from the real machine).

### Fixed
- "Run `swap.out` and print the output" made small models `cat` the file instead of running it. The agent's
  instructions now say that run/execute/launch means executing the file (`./swap.out`), while "show" still reads it.
- Command output (from `/shell` and from the agent) is shown in boxes in the terminal app.

### Download
`zeus_0.2.0_amd64.deb` (about 107 MiB, Ubuntu/Debian amd64)  
SHA-256: `6d64063df1ed6c83b18b067250a6f191a2c3597748ae1b6c1780a8dc09ff60c6`

### Upgrade
```bash
sudo apt install --reinstall ./zeus_0.2.0_amd64.deb
```
Your projects, conversations and settings are kept. Installing needs no network.

### Known limits
- `zeus --cli` mouse clicks need a terminal with mouse reporting; hold Shift to select text, or use `/copy`.
- Small models (about 7B) can still pick the wrong tool now and then; a larger tool-calling model such as `qwen3-coder` is more reliable.
- Tested on Ubuntu 24.04 (amd64) with Ollama 0.34.

## 0.1.0: first release
Desktop app (Tauri 2 + React) with a local FastAPI backend and Ollama: projects, chat timeline, inline approval of every
write and command, missions from a Markdown spec, document attachments converted with MarkItDown, live GPU/VRAM/CPU
usage, session memory in `.zeus/` folders, and an offline-installable `.deb`.
