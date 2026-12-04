---
title: "Documentation"
aliases: []
tags: [zeus, zeus/index]
updated: 2026-12-04
---

# Documentation

Start here. The three documents at the repository root say what Zeus-Agent is ([README](../README.md)), what changed ([RELEASE_NOTES](../RELEASE_NOTES.md)) and what was verified ([DEVELOPMENT_STATUS](../DEVELOPMENT_STATUS.md)).

| Read this | to learn |
|---|---|
| [Zeus-Agent guide](guide/README.md) | **new here? start with the guide**: the problem and use cases, the technology stack, the logical structure, the agent flow, the Orchestrator flow, data, safety and observability (six short chapters) |
| [Project structure](STRUCTURE.md) | how the repository is organised, which package may import which (checked by a test), and where new work goes |
| [Zeus-Agent architecture](ARCHITECTURE.md) | how it works: the agent turn, security, persistence (folders are the source of truth), the Orchestrator (pipeline, child pipelines and path locks, sandbox, models per phase, file tools), models, missions, packaging |
| [Event log: design](EVENT_LOG_DESIGN.md) | proposal: one append-only, typed event log per conversation (envelope, names, storage, resume, replay and golden traces, phases) |
| [`zeus --cli`: terminal UI and command reference](COMMANDS.md) | the terminal app's slash commands |
| [Requirements](agentic/REQUIREMENTS.md) | the numbered functional and non-functional requirements and the check that covers each |
| [Design](agentic/DESIGN.md) | the design behind them: layers, contracts, safety |
| [Testing](agentic/TESTING.md) | the test layers (backend, frontend, end-to-end, real-model), what each must cover, the sandbox and benchmark checks |
| [Development](agentic/DEVELOPMENT.md), [Agent orchestration](agentic/ORCHESTRATION.md), [Zeus-Agent: multi-agent development structure](agentic/README.md) | how the repository is built, changed, tested and released by a team of agents, and the rules for it |
| [Orchestrator benchmark (FR-19)](benchmark/README.md) | the Orchestrator benchmark: the specs, how a run is scored, the results and the sandbox overhead |
| [Baseline (measured 2026-11-28, version 0.2.1, Python 3.12, Linux x86_64)](BASELINE.md), [Zeus-Agent: architecture, performance and build consolidation plan](OPTIMIZATION_PLAN.md) | the measured start of the optimisation work and its plan (history) |
| [examples/](examples/) | a mission document to try |
| [screenshots/](screenshots/) | the pictures the README shows |

Commands: `make help` lists them (setup, test, e2e, bench-orchestrator, deb, release).
