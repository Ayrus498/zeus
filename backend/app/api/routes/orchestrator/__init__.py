"""The Orchestrator's API: a project's staged development pipeline. State and approvals live in <project>/.zeus/orchestrator/state.json, the documents in <project>/docs/. A stage runs as a normal agent
run in the project's "Orchestrator" conversation, so its progress streams over the usual session WebSocket.

One module per concern (the order matters: FastAPI matches routes in the order they are added, and `/api/orchestrator/studio` must come before `/api/orchestrator/{pid}`):
  core         what the others share: finding a project and its pipeline, the view, models per phase, the sandbox, running a phase
  projects     opening, creating, moving, deleting projects; removing a pipeline
  studio       every pipeline at a glance, the activity log, what waits for approval
  pipelines    one pipeline: view, setup, the one prompt, documents, run / stop / approve / reset, change requests
  parallel     child pipelines and their merge
  launching    Launch (in the sandbox)
  deployment   deployment
  debugging    the Debug prompt
  reports      the run log and the analyzer
  history      the steps (file changes) of a pipeline and going back to a checkpoint
"""
from __future__ import annotations

from fastapi import APIRouter

from . import core, debugging, deployment, history, launching, parallel, pipelines, projects, reports, studio


def router(ctx) -> APIRouter:
    r = APIRouter()
    o = core.build(ctx)
    for module in (projects, studio, pipelines, parallel, launching, deployment, debugging, reports, history):
        module.mount(r, o)
    return r
