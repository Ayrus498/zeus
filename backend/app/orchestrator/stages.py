"""The seven stages: what each one reads, produces and is told. Pure data, no I/O."""
from __future__ import annotations

from dataclasses import dataclass

READ_TOOLS = ("list_files", "read_file", "search_files")
DOC_TOOLS = (*READ_TOOLS, "create_file", "edit_file")
CODE_TOOLS = (*DOC_TOOLS, "run_command", "git_status", "git_diff")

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
(numbered FR-1, FR-2 ... each with acceptance criteria)
## 4. Non-functional requirements
(NFR-1 ... performance, security, usability)
## 5. Constraints and assumptions
## 6. Out of scope
"""
SYSTEM_SPEC = """# System Specification

## 1. System context and boundaries
## 2. Components and their responsibilities
## 3. External interfaces (inputs, outputs, files, network)
## 4. Data and its lifecycle
## 5. Requirement traceability (FR/NFR -> component)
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
"""
NOTES = """# Coding Notes

## What was built (file by file)
## Deviations from the detailed design, and why
## How to run it
## Known gaps
"""
TEST_PLAN = """# Test Plan

## 1. Strategy and tools (the test runner used and how to run it)
## 2. Test cases (ID, requirement covered, steps, expected result)
## 3. Coverage matrix (every FR/NFR -> test IDs)
## 4. Test data
"""

STAGES: tuple[Stage, ...] = (
    Stage(1, "requirements", "Requirements", "requirements-analyst", "planning", "01-srs.md", (), DOC_TOOLS,
          "Turn the user's request into a numbered Software Requirements Specification with testable acceptance criteria. Ask nothing: where the request is vague, "
          "state a sensible assumption in section 5 and keep going.", SRS),
    Stage(2, "system-design", "System design", "system-designer", "planning", "02-system-spec.md", ("01-srs.md",), DOC_TOOLS,
          "Write the system specification: the boundaries, components, interfaces and data, and trace every requirement to a component.", SYSTEM_SPEC),
    Stage(3, "architecture", "Architecture (HLD)", "architect", "planning", "03-hld.md", ("01-srs.md", "02-system-spec.md"), DOC_TOOLS,
          "Write the high-level design: the architecture, modules, key decisions with reasons, data model and the folder layout of the code.", HLD),
    Stage(4, "detailed-design", "Detailed design (LLD)", "detailed-designer", "planning", "04-lld.md", ("03-hld.md", "02-system-spec.md"), DOC_TOOLS,
          "Write the low-level design: per module the files, signatures, algorithms and error handling, concrete enough to implement without guessing.", LLD),
    Stage(5, "implementation", "Implementation", "engineer", "coding", "05-coding-notes.md", ("04-lld.md", "03-hld.md"), CODE_TOOLS,
          "Implement the detailed design as real, runnable code in src/ (create the files; do not print code in the reply). Run what you can to check it starts. "
          "Then write the coding notes.", NOTES, "src"),
    Stage(6, "testing", "Testing", "tester", "coding", "06-test-plan.md", ("01-srs.md", "04-lld.md", "05-coding-notes.md"), CODE_TOOLS,
          "Write the test plan, and write the automated tests as real files in tests/ that cover every functional requirement. Run them and fix mistakes in the tests; "
          "if you find a defect in src/, note it in the test plan under 'Defects' rather than hiding it. The tests MUST be runnable with one command from the project root: for Node add a package.json with a \"test\" script and the test runner (mocha, jest or vitest) in devDependencies and run `npm install`; for Python make `python -m pytest` work. Run that command yourself, fix what is broken, and write it in the test plan under 'How to run' as the line: Run: `<command>`.", TEST_PLAN, "tests"),
    Stage(7, "verification", "Verification", "verifier", "review", "07-test-results.md", ("01-srs.md", "06-test-plan.md"), READ_TOOLS,
          "Zeus-Agent runs the project's real test runner itself and records the result in 07-test-results.md; this stage needs no model.", ""),
)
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


PERSONA = ("\n\nYou are the {agent} in a staged development process run by Zeus-Agent's Orchestrator. You do ONE stage. Write your document with create_file "
           "(or edit_file when the document already exists) at the exact path given, using the template headings. Be concrete and short; no filler. "
           "Use RELATIVE paths. Finish with one sentence saying what you wrote.")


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
    return "\n\n".join(parts)
