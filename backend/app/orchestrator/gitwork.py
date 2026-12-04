"""The git work of parallel children: worktrees, snapshots and merges. Everything happens on branches and worktrees that Zeus-Agent makes under `zeus/` and `<project>/.zeus/worktrees/`; the
owner's branch, index and working tree are never committed to, reset or pushed (a snapshot uses a temporary index file)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

IDENT = ["-c", "user.name=Zeus-Agent", "-c", "user.email=zeus-agent@localhost", "-c", "commit.gpgsign=false"]


class GitError(Exception):
    pass


def git(path: str | Path, *args: str, env: dict | None = None, check: bool = True, timeout: int = 120) -> str:
    p = subprocess.run(["git", *IDENT, *args], cwd=str(path), capture_output=True, text=True, timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    if check and p.returncode != 0:
        raise GitError((p.stderr or p.stdout).strip()[-600:] or f"git {' '.join(args[:2])} failed")
    return (p.stdout or "").strip() if p.returncode == 0 else ""


def available() -> bool:
    try:
        return subprocess.run(["git", "--version"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def is_repo(path: str | Path) -> bool:
    """A git repository with at least one commit (a worktree needs something to start from)."""
    try:
        return available() and git(path, "rev-parse", "--is-inside-work-tree", check=False) == "true" and bool(git(path, "rev-parse", "--verify", "HEAD", check=False))
    except (OSError, subprocess.TimeoutExpired):
        return False


GENERATED = [":(exclude).zeus", ":(exclude)docs/index.md", ":(exclude)docs/.obsidian", ":(exclude)**/__pycache__", ":(exclude)**/*.pyc", ":(exclude).pytest_cache", ":(exclude)node_modules"]


def _pathspecs(entries: list[str]) -> list[str]:
    """Write-set entries as git pathspecs (a glob as a glob, a folder or file as itself)."""
    return [f":(glob){e}" if any(c in e for c in "*?[") else (e or ".") for e in entries]


def snapshot(path: str | Path, message: str = "Zeus-Agent snapshot") -> str:
    """A commit with the project's files as they are now (uncommitted work included; `.zeus` and generated files such as docs/index.md and caches left out), made with a temporary index so the owner's
    branch, index and files are untouched. Returns its sha."""
    with tempfile.TemporaryDirectory() as td:
        env = {"GIT_INDEX_FILE": str(Path(td) / "index")}
        git(path, "read-tree", "HEAD", env=env)
        git(path, "add", "-A", "--", ".", *GENERATED, env=env)
        tree = git(path, "write-tree", env=env)
        return git(path, "commit-tree", tree, "-p", "HEAD", "-m", message, env=env)


def scope_commit(path: str | Path, source: str | Path, scope: list[str], message: str) -> str:
    """A commit on top of the project's HEAD that holds exactly what a child changed inside its scope (its write set and its documents), taken from `source` (the project folder or the child's
    worktree). Nothing else is in it, so two children never carry the same file and a merge conflicts only when they really touched the same one. Uses a temporary index: the owner's branch,
    index and files are untouched. Returns its sha."""
    with tempfile.TemporaryDirectory() as td:
        env = {"GIT_INDEX_FILE": str(Path(td) / "index"), "GIT_WORK_TREE": str(source)}
        git(path, "read-tree", "HEAD", env=env)
        for spec in _pathspecs(scope):
            git(path, "add", "-A", "--", spec, *GENERATED, env=env, check=False)
        tree = git(path, "write-tree", env=env)
        return git(path, "commit-tree", tree, "-p", "HEAD", "-m", message, env=env)


def set_branch(path: str | Path, branch: str, sha: str) -> None:
    """Point `branch` at a commit (also when a worktree has it checked out)."""
    git(path, "update-ref", f"refs/heads/{branch}", sha)


def add_worktree(path: str | Path, worktree: Path, branch: str, base: str) -> None:
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git(path, "worktree", "add", "-b", branch, str(worktree), base)


def changed_files(path: str | Path, base: str, tip: str) -> list[str]:
    out = git(path, "diff", "--name-only", base, tip, check=False)
    return [l for l in out.splitlines() if l and not l.startswith(".zeus/")][:200]


def remove_worktree(path: str | Path, worktree: Path) -> None:
    git(path, "worktree", "remove", "--force", str(worktree), check=False)
    git(path, "worktree", "prune", check=False)


def merge_branches(path: str | Path, worktree: Path, target: str, base: str, branches: list[str]) -> dict:
    """Merge the branches, in order, into `target` (a new branch at `base`, checked out in its own worktree). Stops at the first conflict: that merge is aborted, nothing after it is merged.
    Returns {"merged": [...], "conflict": None | {"branch", "files"}}."""
    if worktree.exists():
        remove_worktree(path, worktree)
    git(path, "branch", "-f", target, base)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git(path, "worktree", "add", str(worktree), target)
    merged: list[str] = []
    for b in branches:
        p = subprocess.run(["git", *IDENT, "merge", "--no-ff", "-m", f"Zeus-Agent: merge {b}", b], cwd=str(worktree), capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            files = git(worktree, "diff", "--name-only", "--diff-filter=U", check=False).splitlines()
            git(worktree, "merge", "--abort", check=False)
            return {"merged": merged, "conflict": {"branch": b, "files": files or ["(see the merge output)"], "output": (p.stdout + p.stderr).strip()[-400:]}}
        merged.append(b)
    return {"merged": merged, "conflict": None}
