---
title: "Zeus-Agent guide"
aliases: []
tags: [zeus, zeus/guide, zeus/index]
updated: 2026-12-04
---

# Zeus-Agent guide

A reading path for understanding the tool from the problem it solves to how each part works. Each chapter stands alone; read them in order the first time.

| # | Chapter | You will learn |
|---|---|---|
| 1 | [Problem, idea and use cases](01-problem-and-use-cases.md) | why Zeus-Agent exists, what it is and is not, who it is for, eight use cases and a worked example |
| 2 | [Technology stack](02-technology-stack.md) | Tauri, React, FastAPI, Ollama, SQLite, bubblewrap, MarkItDown, the test layers and the `.deb`; why each is there |
| 3 | [Logical structure](03-logical-structure.md) | the three tiers, the backend packages and their enforced layering, the front end, where state lives |
| 4 | [The agent flow](04-agent-flow.md) | one chat turn end to end, the tools, permissions, the guards that make weak models usable, missions |
| 5 | [The Orchestrator flow](05-orchestrator-flow.md) | seven phases, plan before build, the self-healing loop, verification and repair, change requests, launch, deployment, child pipelines |
| 6 | [Data, safety and observability](06-data-safety-and-observability.md) | the folder layout, the security model, the event log and the other records |

> [!tip] Reading in Obsidian
> Open the repository's `docs/` folder as a vault. The notes have properties (title, aliases, tags), callouts and Mermaid diagrams, and link to each other with ordinary relative Markdown links, which Obsidian follows (graph view and backlinks work) and GitHub renders too. The tag pane (`#zeus/guide`, `#zeus/architecture`, `#zeus/benchmark`) works from the properties. Links to files outside `docs/` (the README, release notes) are ordinary links as well.

```mermaid
flowchart LR
    A["1 Problem and use cases"] --> B["2 Technology stack"] --> C["3 Logical structure"] --> D["4 Agent flow"] --> E["5 Orchestrator flow"] --> F["6 Data, safety, observability"]
```

Related, more detailed references: [Zeus-Agent architecture](../ARCHITECTURE.md) (component by component), [Project structure](../STRUCTURE.md) (file by file), [`zeus --cli`: terminal UI and command reference](../COMMANDS.md) (terminal commands), [Requirements](../agentic/REQUIREMENTS.md) (numbered requirements), [Orchestrator benchmark (FR-19)](../benchmark/README.md) (real-model results).
