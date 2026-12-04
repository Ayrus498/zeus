"""The benchmark's specs: each is a folder under specs/ with spec.json, request.md (what the user asks for), template/ (the project it starts from) and hidden/ (the tests the agent never sees)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SPEC_DIR = Path(__file__).parent / "specs"


@dataclass(frozen=True)
class Spec:
    id: str
    title: str
    kind: str                                  # "python" or "node"
    root: Path
    required_files: tuple[str, ...]
    requirements: tuple[str, ...] = ()
    lint: bool = False
    typecheck: bool = False
    min_passed: int = 1
    test_command: str = ""
    hidden_dest: str = "hidden_tests"
    protected_files: tuple[str, ...] = ()
    extra: dict = field(default_factory=dict)

    @property
    def request(self) -> str:
        return (self.root / "request.md").read_text().strip()

    @property
    def template(self) -> Path:
        return self.root / "template"

    @property
    def hidden(self) -> Path:
        return self.root / "hidden"


def load(spec_id: str, base: Path = SPEC_DIR) -> Spec:
    root = base / spec_id
    d = json.loads((root / "spec.json").read_text())
    return Spec(id=d["id"], title=d["title"], kind=d["kind"], root=root, required_files=tuple(d["required_files"]), requirements=tuple(d.get("requirements", ())), lint=bool(d.get("lint")),
                typecheck=bool(d.get("typecheck")), min_passed=int(d.get("min_passed", 1)), test_command=d.get("test_command", ""), hidden_dest=d.get("hidden_dest", "hidden_tests"),
                protected_files=tuple(d.get("protected_files", ())))


def all_ids(base: Path = SPEC_DIR) -> list[str]:
    return sorted(p.name for p in base.iterdir() if (p / "spec.json").is_file())
