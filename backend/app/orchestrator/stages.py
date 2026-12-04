"""The seven stages: what each one reads, produces and is told. Pure data, no I/O."""
from __future__ import annotations

from dataclasses import dataclass

READ_TOOLS = ("list_files", "read_file", "search_files")
DOC_TOOLS = (*READ_TOOLS, "create_file", "edit_file", "todo")                       # (todo: the plan for the stage, shown on its card)
PLAN_TOOLS = (*DOC_TOOLS, "clarify")                                                # the design stages may ask the user what the request leaves open
CODE_TOOLS = (*DOC_TOOLS, "run_command", "git_status", "git_diff", "execute_code", "delegate_task")   # a script that calls the tools in a loop, and subagents for independent pieces
SPAWN_TOOLS = ("spawn_pipeline", "children_status")                              # the Orchestrator's own agent only: it may split a request into child pipelines

# role -> which model setting a stage uses ("one settings place": state.json `models`)
ROLES = ("planning", "coding", "review")


@dataclass(frozen=True)
class Stage:
    n: int
    key: str
    name: str
    agent: str                        # the agent's name in the timeline
    role: str                         # planning | coding | review
    doc: str                          # the document it produces, in <project>/docs/
    reads: tuple[str, ...]            # the documents it is given (and no others)
    tools: tuple[str, ...]
    goal: str
    template: str = ""
    code_dir: str | None = None       # a folder that must hold files when the stage is done (src, tests)


SRS = """# Software Requirements Specification

## 1. Purpose and scope
## 2. Users and use cases
## 3. Functional requirements
(one per line, each beginning with its ID: `FR-1: When <event>, the system shall <response>.` and under it `Acceptance: Given <state>, when <action>, then <observable result>.` Keep the list as short as the request: a small request has a few requirements)
## 4. Non-functional requirements
(`NFR-1: ...` performance, security, usability: every one with a number or a check a test can make, never "fast" or "user-friendly" alone)
## 5. Constraints and assumptions
## 6. Out of scope
"""
SYSTEM_SPEC = """# System Specification

## 1. System context and boundaries
## 2. Components and their responsibilities
## 3. External interfaces (inputs, outputs, files, network)
## 4. Data and its lifecycle
## 5. Requirement traceability (one line per requirement ID: `FR-1 -> <component>`; every FR and NFR of the requirements appears here)
## 6. Risks and open questions
"""
HLD = """# High-Level Design

## 1. Architecture overview (a short diagram in text or mermaid)
## 2. Modules and responsibilities
## 3. Key decisions and why (alternatives considered)
## 4. Data model and storage
## 5. Interfaces between modules
## 6. Error handling and logging
## 7. Folder layout of the code (src/, tests/)
"""
LLD = """# Low-Level Design

## 1. For each module: files, public functions/classes, signatures
## 2. Algorithms and data structures
## 3. Error cases and how each is handled
## 4. Sequence of the main flows
## 5. Test hooks (what each unit exposes so it can be tested)
## 6. Work packages (the plan for parallel work): list each independent part of the build as `WP-n: name | paths it owns (folders or files, no overlap with another package) | depends on`. Write a single package `WP-1: everything` when the project is small or the parts share files; this plan is what the Orchestrator uses to decide whether parts are built at the same time.
## 7. Test case plan (designed now from the requirements, before any code): one line per case `TC-n | the FR/NFR it covers | steps | expected result`; at least one case for every functional requirement, plus the error cases and edge cases of section 3. The tests are written from this plan.
"""
NOTES = """# Coding Notes

## What was built (file by file)
## Deviations from the detailed design, and why
## How to run it
## Known gaps
"""
TEST_PLAN = """# Test Plan

## 1. Strategy and tools (the test runner used and how to run it)
## 2. Test cases (every case planned in the detailed design under its own TC-n ID with the requirement covered, steps and expected result; add new cases as the next free TC-n; a case you drop says `dropped: <reason>`)
## 3. Coverage matrix (one row per functional requirement FR-n with the TC-n IDs that test it)
## 4. Test data
"""

# What "finished" means for what the user will launch: one program that works as a whole, not parts that do not meet. (Launch can only start what runs by one command.)
ONE_APP = ("The result must run as ONE application started by one command from the project root (an `npm start` script in the root package.json, or `python3 -m <package>` / `python3 app.py`), "
           "documented in the coding notes. A program shipped as a .deb gets the architecture of its build (`dpkg --print-architecture`, not `all`), its runtime libraries in Depends, and an application menu entry (.desktop file) when it has a window. A web application serves its own pages: the server returns the HTML front end at `/` (static files or templates from its own folder) and the API under `/api`, "
           "and the front end calls that API with relative URLs; do not build an API-only server next to separate, unconnected HTML files. The server reads its port from the PORT environment variable.")

STAGES: tuple[Stage, ...] = (
    Stage(1, "requirements", "Requirements", "requirements-analyst", "planning", "01-srs.md", (), PLAN_TOOLS,
          "When the request mentions a UI, interface or screen, say which KIND in the requirement (a graphical window with its toolkit, a terminal menu, a web page): a request to \"provide a UI\" for a program that only has a terminal menu means a graphical window, not a nicer menu. Turn the user's request into a Software Requirements Specification whose requirements have stable IDs (FR-n, NFR-n) and testable acceptance criteria; scale it to the request. Where the request is vague, "
          "state a sensible assumption in section 5 and keep going (or ask once, see below).", SRS),
    Stage(2, "system-design", "System design", "system-designer", "planning", "02-system-spec.md", ("01-srs.md",), PLAN_TOOLS,
          "Write the system specification: the boundaries, components, interfaces and data, and trace every requirement to a component.", SYSTEM_SPEC),
    Stage(3, "architecture", "Architecture (HLD)", "architect", "planning", "03-hld.md", ("01-srs.md", "02-system-spec.md"), PLAN_TOOLS,
          "Write the high-level design: the architecture, modules, key decisions with reasons, data model and the folder layout of the code. " + ONE_APP, HLD),
    Stage(4, "detailed-design", "Detailed design (LLD)", "detailed-designer", "planning", "04-lld.md", ("03-hld.md", "02-system-spec.md", "01-srs.md"), PLAN_TOOLS,
          "Write the low-level design: per module the files, signatures, algorithms and error handling, concrete enough to implement without guessing, and the test case plan (section 7: TC-n for every FR-n, with expected results) that the implementation will be built to pass. " + ONE_APP, LLD),
    Stage(5, "implementation", "Implementation", "engineer", "coding", "05-coding-notes.md", ("04-lld.md", "03-hld.md"), (*CODE_TOOLS, *SPAWN_TOOLS),
          "Implement the detailed design as real, runnable code in src/ (create the files; do not print code in the reply), so that the planned test cases (TC-n in the detailed design) would pass. " + ONE_APP + " Run it to check that it starts"
          " (and, for a web app, that the page at / loads). Then write the coding notes.", NOTES, "src"),
    Stage(6, "testing", "Testing", "tester", "coding", "06-test-plan.md", ("01-srs.md", "04-lld.md", "05-coding-notes.md"), CODE_TOOLS,
          "Write the test plan from the planned test cases (TC-n of the detailed design, same IDs), and write the automated tests as real files in tests/ that cover every functional requirement; name each test or cite its TC-n in a comment. Run them and fix mistakes in the tests; "
          "if you find a defect in src/, note it in the test plan under 'Defects' rather than hiding it. The tests MUST be runnable with one command from the project root: for Node add a package.json with a \"test\" script and the test runner (mocha, jest or vitest) in devDependencies and run `npm install`; for Python make `python -m pytest` work. Run that command yourself, fix what is broken, and write it in the test plan under 'How to run' as the line: Run: `<command>`.", TEST_PLAN, "tests"),
    Stage(7, "verification", "Verification", "verifier", "review", "07-test-results.md", ("01-srs.md", "06-test-plan.md"), READ_TOOLS,
          "Zeus-Agent runs the project's real test runner itself and records the result in 07-test-results.md; this stage needs no model.", ""),
)
DEPLOY_TEMPLATE = """# Deployment

## 1. What is deployed (the service, its port, what it needs)
## 2. Files (Dockerfile, compose file, environment example, scripts)
## 3. Build and run
## 4. Configuration (environment variables)
## 5. Health check and logs
## 6. Updating and rolling back

Deploy: `<the exact command that deploys it>`
"""
# Deployment is not one of the seven gated stages: it is an optional step after the last one (Prepare deployment / Deploy in the pipeline page), run by the same machinery.
DEPLOY = Stage(8, "deployment", "Deployment", "deployer", "coding", "deployment.md", ("01-srs.md", "03-hld.md", "05-coding-notes.md"), (*DOC_TOOLS, "run_command", "git_status", "git_diff"),
               "Prepare the finished project for deployment: a Dockerfile and .dockerignore, a docker-compose.yml when there is more than one service or a database, an .env.example, a health check, and the "
               "deployment document. If Docker is installed, build the image once and say what happened. Write the exact deploy command in the document as the line: Deploy: `<command>`.", DEPLOY_TEMPLATE)
# Debugging is not a gated stage either: the user's own prompt in the Orchestrator ("Debug" tab), at any time after there is code, run by `Pipeline.run_debug` as often as needed.
DEBUG = Stage(9, "debug", "Debug", "debugger", "coding", "debug-log.md", ("01-srs.md", "04-lld.md", "05-coding-notes.md"), CODE_TOOLS,
              "Find the cause of the problem the user reports and fix it with the smallest change that keeps everything else working.", "")
BY_N = {s.n: s for s in STAGES}
DOCS_DIR = "docs"
CHANGELOG = "CHANGELOG.md"


def stage(n: int) -> Stage:
    if n not in BY_N:
        raise KeyError(n)
    return BY_N[n]


DEFAULT_CODER = "qwen3-coder:30b"              # the model coding and review use when the user has not chosen one and it is installed (otherwise the default model)


def suggest_from_stage(change: str) -> int:
    """Which stage a change request starts at, when the user does not say: bug fixes and refactors touch the code, test wishes the tests, design words the design,
    anything else is a new requirement (every document is affected, from the first)."""
    t = change.lower()
    has = lambda *w: any(x in t for x in w)  # noqa: E731
    if has("fix", "bug", "typo", "refactor", "rename", "performance", "optimi", "error message", "crash", "wrong result"):
        return 5
    if has("more tests", "test coverage", "add a test", "add tests", "flaky", "test case"):
        return 6
    if has("architecture", "module", "layer", "database", "framework", "split into", "microservice"):
        return 3
    if has("endpoint", "signature", "interface", "function ", "algorithm", "data structure"):
        return 4
    return 1


# What each phase is about, in the words the skills' triggers and tags use: added to the request when Zeus-Agent chooses the skills for a phase, so a design phase and a testing phase of the
# same project get different skills (a change request adds its own words, a repair round the words of fixing).
STAGE_FOCUS = {9: "debug fix error failing test bug broken crash",
               1: "requirements", 2: "system design", 3: "architecture design", 4: "detailed design", 5: "implement build code source code document comments doxygen", 6: "write tests unit test pytest", 7: "fix failing test error debug",
               8: "deploy deployment docker release"}
CHANGE_FOCUS = "change request update refactor fix"

PERSONA = ("\n\nYou are the {agent} in a staged development process run by Zeus-Agent's Orchestrator. You do ONE stage. Write your document with create_file at the exact path given, using the template headings; "
           "when the document already exists, rewrite it COMPLETELY with create_file and overwrite true (keep everything that does not change; do not guess snippets for edit_file). Be concrete and short; no filler. "
           "Use RELATIVE paths. Finish with one sentence saying what you wrote.")


def obsidian_note(st: Stage, docs_dir: str = DOCS_DIR) -> str:
    """How the document is written so that Obsidian shows it well (see orchestrator/obsidian.py, which adds what is missing afterwards)."""
    example = (st.reads[0] if st.reads else "01-srs").removesuffix(".md")
    return ("Write the document in Obsidian-flavoured Markdown: begin with YAML properties between `---` lines (title, tags), link to the project's other documents with wikilinks such as "
            f"[[{example}]] (the file name without .md), mark assumptions, risks and decisions with callouts (`> [!warning] Risk`, `> [!note] Assumption`, `> [!tip] Decision`), "
            "and draw diagrams as ```mermaid code blocks. No HTML.")


def tool_notes(st: Stage) -> list[str]:
    """How the stage should use the orchestration tools it has (todo, clarify, execute_code, delegate_task): short, and only for the tools it was given."""
    notes = []
    if st.code_dir == "src":
        notes.append("Document the code as you write it with Doxygen comments (the Doxygen comments skill): a `@file`/`@brief` block per file, and `@brief`, `@param` and `@return` on every class and function; "
                     "add a Doxyfile (INPUT = src, OUTPUT_DIRECTORY = docs/api) and mention `doxygen Doxyfile` in the coding notes.")
    if "clarify" in st.tools:
        notes.append("If the request leaves something open that changes this document (the platform, the language, who uses it, a limit), ask the user once with `clarify` (up to 5 short questions, each with up to 4 "
                     "choices, the best first) BEFORE writing. If the request and the earlier documents are clear enough, do not ask: write the document and state your assumptions in it.")
    if "todo" in st.tools and st.code_dir:
        notes.append("Start by writing your plan with `todo` (one item per file or step), keep one item in_progress, and mark each completed as you finish it.")
    if "delegate_task" in st.tools:
        notes.append("Files that do not depend on each other can be written in parallel: give each to a subagent with `delegate_task` (role write, a goal naming the file and what it must contain, and the part of the design it "
                     "needs as context). Read what they report and fix gaps yourself. Do not delegate work that needs the others' results.")
    if "spawn_pipeline" in st.tools:
        notes.append("The detailed design ends with a plan of work packages (section 6). Build the shared base yourself first (what every package imports: models, config, interfaces). Then, ONLY if the plan has two or more packages "
                     "whose paths do not overlap and that do not depend on each other, start one child pipeline per package with `spawn_pipeline` (a short name, a complete request that quotes the package and the part of the design it needs, "
                     "and the paths it may write: its own folders plus its tests); they are built at the same time, a child cannot write outside its paths, and one whose paths overlap a running child waits for it. Packages that depend on "
                     "another are started after it with `children_status` showing it done. Children cannot start children. If the plan has one package, or a limit is reached (the owner is told automatically), build it all yourself.")
    if "execute_code" in st.tools:
        notes.append("`execute_code` runs a Python script that can call read_file, create_file, edit_file, search_files and run_command: use it when a job is a loop (many similar files, checks across all files) instead of many separate calls.")
    return notes


def build_prompt(st: Stage, request: str, docs: dict[str, str], previous: str = "", change: str = "", feedback: str = "", docs_dir: str = DOCS_DIR) -> str:
    """The task for one stage: the request, only the documents it needs, the template, and (when redoing) the change or feedback."""
    parts = [f"STAGE {st.n} of 7: {st.name}", f"Goal: {st.goal}"]
    if request.strip():
        parts.append("Project request from the user:\n" + request.strip()[:6000])
    for name in st.reads:
        text = docs.get(name)
        if text:
            parts.append(f"=== {docs_dir}/{name} (approved) ===\n{text[:20000]}")
    out = f"{docs_dir}/{st.doc}"
    if previous:
        parts.append(f"=== current {out} (to be updated, keep what is still right) ===\n{previous[:20000]}")
    if change:
        parts.append("CHANGE REQUEST to apply (change ONLY what this request requires and keep every other line of the document exactly as it is; no unrelated edits):\n" + change.strip()[:4000])
    if feedback:
        parts.append("The reviewer asked for these changes to this document:\n" + feedback.strip()[:4000])
    if st.template:
        parts.append(f"Document template ({out}):\n{st.template}")
    parts.append(f"Write the document at {out}." + (f" Put the code under {st.code_dir}/." if st.code_dir else ""))
    parts.append(obsidian_note(st, docs_dir))
    parts.extend(tool_notes(st))
    return "\n\n".join(parts)


DEBUG_PERSONA = ("\n\nYou are the debugger of a staged development process run by Zeus-Agent's Orchestrator. The user reports an error or a concern about the project they are building. "
                 "Work like this: (1) read the report and the context given; (2) find the cause: read the files involved, run the failing command or the tests with run_command to see the real error "
                 "(never guess from the message alone); (3) make the smallest change that fixes the cause, with edit_file for existing files (RELATIVE paths); (4) run it again to confirm; "
                 "(5) if the cause is a gap in the design (for example the server does not serve the front end), fix the code and say which document is now out of date. "
                 "If the report is a question or a concern and not an error, investigate and answer it; change code only when it is needed. End with a short report: the cause, what you changed (file names), "
                 "how you checked it, and anything the user should do or decide. If you could not fix it, say what you found and what you would try next. "
                 "Never answer with steps for the user to run: you run the command yourself (create the virtual environment and install the requirements when the project needs them), and Zeus-Agent will start the project once more after you finish to confirm it comes up.")


def debug_prompt(report: str, context: dict[str, str], history: list[dict]) -> str:
    """The task for a debug run: the user's report first, then what Zeus-Agent already knows (the request, the last test results, the launch and run logs) and what earlier reports found."""
    parts = ["DEBUG REQUEST from the user (an error, a log, or a concern about the project):\n" + report.strip()[:8000]]
    if context.get("request"):
        parts.append("The project the user asked for:\n" + context["request"][:2000])
    for title in ("launch_log", "test_results", "run_log"):
        if context.get(title):
            parts.append({"launch_log": "Last output of Launch (the program the user started):", "test_results": "Last test results:", "run_log": "Last lines of the pipeline log:"}[title] + "\n" + context[title])
    if context.get("files"):
        parts.append("Files in the project (top level):\n" + context["files"])
    if history:
        parts.append("Earlier debug reports in this project, newest last (do not repeat a fix that did not work):\n" + "\n".join(
            f"- [{h['status']}] {h['text'][:200].replace(chr(10), ' ')} => {h.get('summary', '')[:300].replace(chr(10), ' ')}" for h in history[-4:]))
    parts.append("Find the cause, fix it, check it, and report. Use the tools; do not just describe what could be wrong.")
    return "\n\n".join(parts)
