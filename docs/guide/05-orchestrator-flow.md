---
title: "5. The Orchestrator flow (plan, build, verify, change)"
aliases: ["The Orchestrator flow (plan, build, verify, change)", "05-orchestrator-flow"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 5. The Orchestrator flow (plan, build, verify, change)

> [!abstract] In short
> Seven gated phases. The plan has IDs and is checked by code before anything is built; each phase heals itself, escalates to a stronger model, undoes bad attempts; Verification runs the real tests and repairs.

The Orchestrator turns one request into a controlled development process. It runs seven gated phases, each with its own agent, tools and document, in the same conversation and with the same permission engine as chat.

## The seven phases

```mermaid
flowchart LR
    R["1 Requirements<br/>01-srs.md"] --> S["2 System design<br/>02-system-spec.md"]
    S --> H["3 Architecture HLD<br/>03-hld.md"]
    H --> L["4 Detailed design LLD<br/>04-lld.md<br/>(+ test case plan)"]
    L --> I["5 Implementation<br/>src/ + 05-coding-notes.md"]
    I --> T["6 Testing<br/>tests/ + 06-test-plan.md"]
    T --> V["7 Verification<br/>runs the real tests<br/>07-test-results.md"]
    V --> LA["Launch (sandbox)"]
    V --> D["Deployment (optional)"]
    V -. "any time" .-> DB["Debug"]
```

| Phase | Role of model | Produces | Checked by |
|---|---|---|---|
| Requirements | planning | numbered `FR-n` / `NFR-n` with acceptance criteria | plan check |
| System design | planning | components, interfaces, data; traces every requirement | plan check |
| Architecture (HLD) | planning | modules, decisions with reasons, folder layout | file written |
| Detailed design (LLD) | planning | files, signatures, algorithms, work packages, **test case plan `TC-n`** | plan check |
| Implementation | coding | real code in `src/`, runs it, coding notes | code exists, compiles, design-fidelity check |
| Testing | coding | test plan from the planned cases, automated tests in `tests/` | plan check, tests runnable by one command |
| Verification | review | no model: Zeus runs the project's real test runner | the tests themselves, repair rounds |

Deployment and Debug are not gated phases: Deployment is an optional step after the last one; Debug is a prompt you can use at any time once there is code.

Each phase has an **approval gate**: you read the document (and can edit it), then approve. With **Auto proceed** the gates open by themselves, and the chain runs until a phase needs you.

## Plan before build

The traditional order (requirements, design, test design, then code) is enforced, and the plan is checked **by code, not by a model**:

1. **IDs everywhere.** Requirements are `FR-n` (functional) and `NFR-n` (non-functional) with an `Acceptance: Given ..., when ..., then ...` line; non-functional ones need a number ("under 2 seconds", not "fast"). When a request mentions a UI, the requirement must say which kind (a graphical window with its toolkit, a terminal menu, a web page).
2. **Traceability.** The system specification lists `FR-1 -> component` for every requirement.
3. **Test cases planned before code.** The detailed design has section 7, `TC-n | requirement | steps | expected result`, with at least one case per functional requirement.
4. **Built to the plan.** Implementation reads the design and builds so the planned cases would pass; the design-fidelity check fails the phase if the design plans a toolkit (GTK, Qt, Tkinter, React ...) and no source or build file uses it.
5. **Tests from the plan.** The test plan carries every planned `TC-n` under the same ID and a coverage matrix listing every `FR-n`.

`orchestrator/plancheck.py` finds the orphans (a requirement without a criterion or test case, a test case that covers nothing or cites a requirement that does not exist, a planned case the test plan dropped) and sends the agent back with the exact gaps. Documents of older projects without IDs are not failed for what they never promised. The **Plan** tab shows the same table.

## What happens inside one phase (the self-healing loop)

```mermaid
flowchart TB
    A["Run the agent<br/>(skills, tools, prompt for this phase)"] --> C{"Check the result"}
    C -- ok --> OK["Phase done: ready for review / approved"]
    C -- failed --> F{"Needs a human?<br/>(permission denied, setting)"}
    F -- yes --> H["Stop: handed to you, with the reason"]
    F -- no --> U{"Left code that does not compile?"}
    U -- yes --> UN["Undo the attempt (checkpoint)"]
    U -- no --> E
    UN --> E{"Same failure twice,<br/>or three failures?"}
    E -- yes --> ST["Switch to a stronger installed model<br/>(not if you pinned one)"]
    E -- no --> N
    ST --> N["Fix round: send the exact failure<br/>and what was tried; must act, not talk"]
    N --> A
```

- **Up to six attempts** per phase (five automatic fixes). The same failure three times in a row, or a denied permission, hands the phase to you.
- **The check** (`_check`) is code: the agent finished, the document exists and changed, code exists under `src/` or `tests/`, the tests can be run by one command, the plan check passes, the code compiles, the design's toolkit is used, and for a change request **the code fingerprint changed** (a change request that only edited notes is rejected).
- **A second opinion**, once per change request: another model call reads the request and the diff and says whether the change does what was asked. It can send the work back once; it is never the only gate.
- **Escalation** to a stronger installed model (at least about 25% bigger, tool-capable, fits memory) after the same failure twice or three failures; the stall count restarts for the new model. A phase whose model you pinned is never switched.
- **Checkpoints.** Every write is a checkpoint. An attempt that leaves code that does not compile is undone before the next one; a repair round that makes more tests fail is undone. Conflicts (a file you changed since) are left alone. You can go back to any step from **Files > History**.

## Verification and repair

Verification needs no model: Zeus runs the project's own test runner (detected, or the command you set) in the sandbox and writes `07-test-results.md`. If tests fail, the coder gets the failing tests and the relevant code and repairs, up to **12 rounds**, stopping early when two rounds in a row change nothing about what fails. Before the tests run, the project must start (a web app must answer at `/`), and a service of the project's own still holding its port from an earlier run is stopped first.

## Change requests

A change request ("make the website purple") picks the first phase it touches (a bug is phase 5, a design word phase 3 or 4, anything else phase 1), re-runs from there changing only what the request needs, keeps the request on the phase until it succeeds, and logs it in `docs/CHANGELOG.md`. Implementation checks that the code really changed; the document of a changed phase goes back to review, and later phases are stale until re-run.

## Launch, Deployment, Debug

- **Launch** (after every phase is approved): starts the result with one command in the sandbox, in a terminal; restarts if the code changed since the running copy started.
- **Deployment**: an agent writes a Dockerfile, compose file, `.env.example`, health check and a `deployment.md` ending with `Deploy: <command>`; builds the image if Docker exists.
- **Debug**: paste an error; the debugger reads the files, reproduces, fixes with the smallest change, and the tests run again.

## Several pipelines at once (child pipelines)

The detailed design can list work packages (`WP-n: name | paths it owns | depends on`). A parent pipeline can spawn child pipelines that work on separate paths in parallel; **path locks** prevent two children from owning overlapping paths, and a merge step (which you approve) brings the results back.

## Models per phase

Zeus picks the best installed model for each role (planning, coding, review) from what is installed, Arena scores and the hardware, and keeps choosing as models come and go. You can pin a phase in Settings; the pinned choice is never overridden by escalation.

## What you see in the window

| Where | What |
|---|---|
| Centre | phase rail with status, stage cards (open a card to see the document), Launch and Deployment, the conversation (every action as it happens) |
| Header controls | Conversation/Board switch, permissions, Sandboxed, Auto proceed, the next phase |
| Right: Files | the project tree; File, Changes (diff), **History** (checkpoints, "Go back here") |
| Right: Document | the documents created, editable before approval |
| Right: Plan | requirements, trace, test cases and gaps on top; the event log below |
| Right: Run | report, **models and context per phase** (models, prompt size against the window, trimming, escalations, fix rounds, second opinion), timeline |
| Left | Studio and pipelines, projects, runs, **Skills** |

## Limits worth knowing

> [!warning] Know these limits
> - The plan check finds what is missing, not whether the content is good; a wrong requirement with an ID and a criterion passes.
- The design-fidelity check covers a fixed list of toolkits.
- Real-model behaviour of the newest guards (escalation, second opinion, plan check) is verified by scripted tests and one benchmark run; see [Orchestrator benchmark (FR-19)](../benchmark/README.md) for what the benchmark measures and its results.

Next: [06. Data, safety and observability](06-data-safety-and-observability.md).
