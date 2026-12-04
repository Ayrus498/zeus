"""Tests make a second pipeline the way the Orchestrator does (the API has no way to make one by hand any more)."""
from app.orchestrator.state import Store, add_pipeline


def add(project_path, name: str, parent: str = "main") -> dict:
    entry = add_pipeline(str(project_path), name, parent=parent)
    store = Store(str(project_path), entry["id"])
    store.save(store.load())
    return entry
