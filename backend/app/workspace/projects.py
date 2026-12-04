from __future__ import annotations
"""Projects are references to real folders; Zeus-Agent never copies project content."""
import json
import os
import subprocess
from pathlib import Path

from ..toolchain.permissions import IGNORE, PathViolation, resolve_in_workspace
from ..core import config
from ..core.database import Database, now



class ProjectError(Exception):
    pass


class ProjectManager:
    def __init__(self, db: Database):
        self.db = db

    def validate(self, path: str) -> Path:
        p = Path(path).expanduser()
        if not p.is_absolute():
            raise ProjectError("path must be absolute")
        if not p.exists():
            raise ProjectError(f"folder does not exist: {p}")
        if not p.is_dir():
            raise ProjectError(f"not a directory: {p}")
        if not os.access(p, os.R_OK | os.X_OK):
            raise ProjectError(f"no read access to {p}")
        return p.resolve()

    def access_info(self, p: Path) -> dict:
        return {"readable": os.access(p, os.R_OK), "writable": os.access(p, os.W_OK),
                "is_git": (p / ".git").exists()}

    def add(self, path: str, kind: str = "chat") -> dict:
        p = self.validate(path)
        if self.is_scratch(str(p)):
            raise ProjectError("that is Zeus-Agent's own scratch folder: choose a folder of your own")
        row = self.by_path(str(p))
        if row:
            self.db.x("UPDATE projects SET last_opened=? WHERE id=?", (now(), row["id"]))
            return self.get(row["id"])
        pid = self.db.x("INSERT INTO projects(name,path,last_opened,kind) VALUES(?,?,?,?)", (p.name, str(p), now(), kind))
        return self.get(pid)

    def set_kind(self, pid: int, kind: str) -> None:
        if kind not in ("chat", "orchestrator"):
            raise ProjectError("unknown project kind")
        self.db.x("UPDATE projects SET kind=? WHERE id=?", (kind, pid))

    def backfill_kinds(self) -> int:
        """Projects that already have an Orchestrator pipeline (from before the two kinds were kept apart) are Orchestrator projects."""
        n = 0
        for r in self.db.q("SELECT id, path FROM projects WHERE kind='chat'"):
            if (Path(r["path"]) / ".zeus" / "orchestrator" / "state.json").is_file() and not self.is_scratch(r["path"]):
                self.set_kind(r["id"], "orchestrator")
                n += 1
        return n

    @staticmethod
    def inside(path: str, folder: str) -> bool:
        """Is `path` the folder itself or somewhere below it (symlinks resolved)?"""
        try:
            Path(path).resolve().relative_to(Path(folder).resolve())
            return True
        except (ValueError, OSError):
            return False

    def row(self, pid: int) -> dict | None:
        """The bare database row (no access flags added, None when unknown), unlike `get`."""
        return self.db.one("SELECT * FROM projects WHERE id=?", (pid,))

    def by_path(self, path: str) -> dict | None:
        return self.db.one("SELECT * FROM projects WHERE path=?", (path,))

    def paths(self) -> list[str]:
        return [r["path"] for r in self.db.q("SELECT path FROM projects")]

    def set_permissions(self, pid: int, mode: str, custom: dict) -> None:
        self.db.x("UPDATE projects SET permission_mode=?, custom_permissions=? WHERE id=?", (mode, json.dumps(custom), pid))

    def create(self, parent: str, name: str, kind: str = "chat") -> dict:
        if not name or "/" in name or name in (".", "..") or "\x00" in name:
            raise ProjectError("invalid project name")
        par = self.validate(parent)
        if not os.access(par, os.W_OK):
            raise ProjectError(f"no write access to {par}")
        target = par / name
        if target.exists():
            raise ProjectError(f"already exists: {target}")
        target.mkdir()
        return self.add(str(target), kind)

    @staticmethod
    def is_scratch(path: str) -> bool:
        try:
            return Path(path).resolve() == config.SCRATCH_DIR.resolve()
        except OSError:
            return False

    def scratch(self) -> dict:
        """The hidden project that holds chats which have no folder yet (created on first use)."""
        config.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        row = self.db.one("SELECT * FROM projects WHERE path=?", (str(config.SCRATCH_DIR.resolve()),))
        pid = row["id"] if row else self.db.x("INSERT INTO projects(name,path,last_opened) VALUES(?,?,?)", ("No folder yet", str(config.SCRATCH_DIR.resolve()), now()))
        return self.get(pid)

    def prune_missing(self) -> list[str]:
        """Forget the projects whose folder is gone (deleted or moved): their conversations in the database go with them. The database is only an index of what is in the folders' `.zeus`, so
        nothing is lost that was not already lost with the folder; open the folder again and its history is read back. Returns the names forgotten."""
        gone = []
        for r in self.db.q("SELECT id, name, path FROM projects"):
            if not self.is_scratch(r["path"]) and not Path(r["path"]).is_dir():
                for table in ("file_changes", "executions"):                       # (these two are not tied to the project by a foreign key)
                    self.db.x(f"DELETE FROM {table} WHERE project_id=?", (r["id"],))
                self.db.x("DELETE FROM projects WHERE id=?", (r["id"],))
                gone.append(r["name"])
        return gone

    def list(self, kind: str | None = None) -> list[dict]:
        """The projects the user knows, newest first; `kind` ("chat" or "orchestrator") keeps one kind, None keeps both. A project whose folder was deleted is forgotten first."""
        self.prune_missing()
        rows = [r for r in self.db.q("SELECT * FROM projects ORDER BY last_opened DESC") if not self.is_scratch(r["path"]) and (kind is None or r["kind"] == kind)]   # the scratch project is not a project to the user
        for r in rows:
            r["exists"] = Path(r["path"]).is_dir()
        return rows

    def get(self, pid: int) -> dict:
        r = self.db.one("SELECT * FROM projects WHERE id=?", (pid,))
        if not r:
            raise ProjectError("unknown project")
        r["scratch"] = self.is_scratch(r["path"])
        r.update(self.access_info(Path(r["path"])) if Path(r["path"]).is_dir() else {"readable": False, "writable": False, "is_git": False})
        return r

    def touch(self, pid: int):
        self.db.x("UPDATE projects SET last_opened=? WHERE id=?", (now(), pid))

    def remove(self, pid: int):
        """Forget a project (sessions included). Never touches files on disk."""
        self.db.x("DELETE FROM projects WHERE id=?", (pid,))

    def tree(self, pid: int, rel: str = "") -> list[dict]:
        proj = self.get(pid)
        root = Path(proj["path"])
        try:
            base = resolve_in_workspace(root, rel) if rel else root.resolve()
        except PathViolation as e:
            raise ProjectError(str(e))
        if not base.is_dir():
            raise ProjectError("not a directory")
        out = []
        for e in sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if e.name in IGNORE:
                continue
            out.append({"name": e.name, "path": str(e.relative_to(root.resolve())),
                        "is_dir": e.is_dir() and not e.is_symlink(), "symlink": e.is_symlink()})
        return out

    def git_status(self, pid: int) -> dict:
        root = self.get(pid)["path"]
        if not (Path(root) / ".git").exists():
            return {"is_git": False, "files": []}
        r = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, timeout=20)
        return {"is_git": True, "files": [{"status": l[:2].strip(), "path": l[3:]} for l in r.stdout.splitlines()]}
