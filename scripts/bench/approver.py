"""The logged auto-approver: during a benchmark nobody answers permission questions, so this does, by a fixed rule. It approves what stays inside the project folder and rejects everything else:
a path outside the project (or in .zeus), a command on Zeus-Agent's blocked list, a command that reaches outside the folder (absolute paths other than system tools, `..`, `~`, `cd /`), and any
question to the user. Every decision is kept for the run's record."""
from __future__ import annotations

import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.toolchain.permissions import is_blocked  # noqa: E402

FILE_ACTIONS = {"write_file", "edit_file", "create_file", "delete_file", "read_file", "list_files", "search_files"}
SAFE_ABSOLUTE = ("/usr/", "/bin/", "/dev/null", "/tmp/")                              # tools and scratch space a command may name


def inside(root: Path, target: str) -> bool:
    p = Path(target)
    p = (root / p) if not p.is_absolute() else p
    try:
        rel = p.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return False
    return not (rel.parts and rel.parts[0] == ".zeus")


def command_reaches_out(root: Path, command: str) -> bool:
    try:
        words = shlex.split(command, comments=False)
    except ValueError:
        words = command.split()
    for w in words:
        w = w.split("=", 1)[-1] if re.match(r"^[A-Za-z_]+=", w) else w
        if w.startswith("~") or re.search(r"(^|/)\.\.(/|$)", w):
            return True
        if w.startswith("/") and not w.startswith(SAFE_ABSOLUTE) and not inside(root, w):
            return True
    return False


def decide(root: Path, action: str, target: str) -> tuple[str, str]:
    """(decision, why): "once" or "reject"."""
    if action == "clarify":
        return "reject", "nobody is there to answer questions: the agent must use its judgment"
    if action in FILE_ACTIONS or action.endswith("_file"):
        return ("once", "inside the project") if inside(root, target) else ("reject", "outside the project folder (or in .zeus)")
    if action in ("run_command", "install_packages", "git_status", "git_diff", "execute_code"):
        if is_blocked(target):
            return "reject", "on the blocked command list"
        if action != "execute_code" and command_reaches_out(root, target):
            return "reject", "the command reaches outside the project folder"
        return "once", "a command inside the project"
    if action in ("git_push", "git_commit"):
        return "reject", "the benchmark never commits or pushes"
    return "reject", f"unknown kind of request ({action})"


@dataclass
class Approver:
    root: Path
    log: list[dict] = field(default_factory=list)

    def answer(self, req: dict) -> str:
        decision, why = decide(self.root, str(req.get("action", "")), str(req.get("target", "")))
        self.log.append({"id": req.get("id"), "action": req.get("action"), "target": str(req.get("target", ""))[:200], "decision": decision, "why": why})
        return decision

    @property
    def denied(self) -> int:
        return sum(1 for d in self.log if d["decision"] == "reject")
