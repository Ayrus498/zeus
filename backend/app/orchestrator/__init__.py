"""The Orchestrator: a project-scoped development pipeline (requirements -> system design -> architecture -> detailed design -> implementation -> testing ->
verification). Each stage is one run of the normal agent engine with its own instructions; documents in `<project>/docs/` are the handoff between stages, and
the user approves or edits each one before the next stage may start. The chat path does not depend on this package."""
