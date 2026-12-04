---
title: "1. The problem, the idea and the use cases"
aliases: ["The problem, the idea and the use cases", "01-problem-and-use-cases"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 1. The problem, the idea and the use cases

> [!abstract] In short
> Cloud coding assistants send your code away, cost per token, and trust a model blindly. Zeus-Agent is a local, Ollama-powered agent with one permission engine, engineering guards for weak models, and a staged process (the Orchestrator) that leaves documents in your project.

## The problem

Coding assistants that work well today are mostly cloud services. For many people and teams that is a problem:

| Problem | What it means in practice |
|---|---|
| **Privacy** | Source code, documents and prompts leave the machine. Some code (client work, unreleased products, regulated data) must not. |
| **Cost and availability** | Per-token billing, rate limits, outages, no internet on a train or a plane. |
| **Trust** | An agent that can write files and run commands can also damage a project or the machine. Most tools ask for blanket trust or interrupt constantly. |
| **Small models are unreliable** | Local models (7B to 30B) forget instructions, print a plan instead of code, loop on the same mistake, or claim "done" when nothing changed. A thin wrapper around such a model produces broken results. |
| **No process** | "Build me an app" in one prompt gives code with no requirements, no design, no tests and no record of why it looks the way it does. |
| **No visibility** | When an agent run goes wrong it is hard to see what happened, replay it, or undo it. |

## The idea

Zeus-Agent is a **local coding agent for the desktop, powered by Ollama**. It reads, creates, edits and runs code in a folder you choose, with models that run on your own machine. Three ideas carry the whole design:

1. **The backend is the only authority.** Every file write and every command goes through one permission engine that you control (read-only, ask, trusted, custom). The window only shows requests and sends your answer. A request that is rejected or never answered does not run.
2. **Wrap the weak model in strong engineering.** Argument repair, loop guards, write guards (valid code cannot become a plan), token-budget trimming, automatic fix loops, escalation to a stronger installed model, checkpoints that undo bad attempts, and mechanical checks that do not depend on the model's honesty.
3. **Process before code.** The Orchestrator turns a request into seven gated phases (requirements, system design, architecture, detailed design, implementation, tests, verification). The plan carries IDs and is checked by code before anything is built, and every phase leaves a document in your project.

## What Zeus-Agent is, and is not

| It is | It is not |
|---|---|
| A desktop app (Tauri window) plus a terminal app (`zeus --cli`) on one backend | A cloud service, or a thin chat window |
| Ollama-only: every model runs locally | A multi-provider gateway (other engines would be a new connector) |
| Folder-first: a project's chats, plans and logs live inside the project folder | A database-first tool: SQLite is only an index and can be lost |
| Strict about permissions and honest about what was checked | A tool that trusts what the model says about itself |
| Installable as a self-contained `.deb` for Ubuntu/Debian | Packaged for Windows or macOS (not verified) |

## Who it is for

- **A developer who wants a private coding assistant** that edits a real project folder, shows diffs before writing, and runs the project's own commands.
- **A developer or small team who wants a build process, not a code dump**: documents for each phase, approval gates, tests that run, a record of changes.
- **A learner or tinkerer** who wants to try local models and see which one fits their hardware (the Models window ranks them against the machine).
- **Someone working offline or with sensitive code.**

## Use cases

### U1. Ask questions and make small edits in a project (chat)
Open a folder, pick a model, ask "why does login fail?" or "rename this function everywhere". The agent reads and searches files, proposes a diff, you approve once or for the session, it writes and may run the tests. Fits: daily coding help.

### U2. Build a whole application with a process (Orchestrator)
Describe the application. Zeus produces the requirements, system specification, high-level and detailed design (with a test case plan), the code, the tests and a real test run, one approved phase at a time, or all at once with Auto proceed. Then **Launch** starts the result in a sandbox and **Prepare deployment** writes a Dockerfile and a deploy command. Fits: a new tool, service or website from an idea.

### U3. Change an existing result (change request)
"Make the website purple with a Bootstrap header." The change request restarts from the phase it touches, updates documents, must change the code (checked by comparing files, not by trusting the model), is reviewed once by a second model call, and the project is tested again. Fits: iterating on what was built.

### U4. Fix an error (Debug)
Paste an error or a log. The debugger agent reads the files, runs the failing command, makes the smallest fix, and runs the tests again.

### U5. Work from a specification (Missions)
Attach a Markdown (or a PDF, Word, Excel ... converted by MarkItDown) as the task. The agent works in rounds until a strict review pass finds every acceptance criterion met with evidence.

### U6. Choose and run models on your hardware
The Models window lists the whole Ollama library, ranks models by Arena scores for a job, and judges what fits your GPU and RAM. **Auto** picks a coding or a reasoning model per prompt. Usage windows show GPU, VRAM, CPU and token speed live.

### U7. Work in the terminal
`zeus --cli` is a Claude-Code-style terminal app on the same backend: slash commands, the same permission cards, resume of the desktop conversation.

### U8. Audit and undo
Every conversation has an event log; every file write is a checkpoint you can go back to; permission decisions are recorded.

## A worked example (from this repository's own runs)

*Request:* "Create a calculator tool called fu with basic calculations, build for Ubuntu and generate a deb; the UI can be simple and should have memory."

1. Requirements: FR-1 ... FR-n with acceptance lines, NFR-1 ... (plan check passes).
2. System design traces every FR/NFR to a component; architecture lists modules and the folder layout; detailed design lists files, signatures and a test case plan (TC-1 ...).
3. Implementation writes `src/`, a Makefile, a packaging script; the design-fidelity check fails the phase if the design planned GTK and no source uses it.
4. Testing writes the test plan from the planned cases and real tests; Verification runs them, and repair rounds fix failures (a repair that makes more tests fail is undone).
5. Launch runs the program in a sandbox; the project folder holds docs, code, tests and `.zeus/` records.

Next: [02. Technology stack](02-technology-stack.md).
