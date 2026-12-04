"""Path locks: two pipelines of one project never write the same file at the same time. Pure code, no model.

Each project keeps `<project>/.zeus/orchestrator/locks.json`: the write sets that are held ("active", keyed by pipeline id, with the backend process that holds them) and the ones that wait
("waiting", with the pipeline they wait for). A write set is a list of paths or globs relative to the project. Overlap is decided on normalised paths by directory prefix: a lock on `src/api/`
conflicts with `src/api/routes.py`, and `src/api` with both, but not with `src/api2.py`. A glob counts as its literal prefix up to the first segment with a wildcard (`src/**/*.py` locks `src/`).

The file is untrusted input (.zeus may be edited or copied from elsewhere): it is read defensively, sizes are capped, and a lock is only believed while the process that holds it is this one or is alive.
A lock whose holder is gone (a crash, a kill) is stale and is released by `sweep`."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path

from ..toolchain.writeset import MAX_PATHS, WILDCARDS, allowed, conflicts, normalize, normalize_set, overlaps, prefix  # noqa: F401  (the path rules live in toolchain/writeset.py)

BOOT = uuid.uuid4().hex                                  # this backend process: a lock with another boot id whose pid is not alive is stale
MAX_ENTRIES = 40
_mutex = threading.RLock()


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class LockManager:
    """The lock table of one project."""

    def __init__(self, project_path: str | Path):
        self.file = Path(project_path) / ".zeus" / "orchestrator" / "locks.json"

    # ---- the file, read defensively
    def _read(self) -> dict:
        out = {"active": {}, "waiting": {}}
        try:
            data = json.loads(self.file.read_text())
        except (OSError, ValueError):
            return out
        if not isinstance(data, dict):
            return out
        for key in ("active", "waiting"):
            items = data.get(key)
            if not isinstance(items, dict):
                continue
            for pl, e in list(items.items())[:MAX_ENTRIES]:
                if not (isinstance(pl, str) and len(pl) <= 40 and isinstance(e, dict)):
                    continue
                try:
                    ws = normalize_set(e.get("write_set"))
                except ValueError:
                    continue
                clean = {"write_set": ws, "since": e.get("since") if isinstance(e.get("since"), (int, float)) else 0}
                if key == "active":
                    o = e.get("owner") if isinstance(e.get("owner"), dict) else {}
                    clean["owner"] = {"pid": o.get("pid") if isinstance(o.get("pid"), int) else 0, "boot": str(o.get("boot", ""))[:40]}
                else:
                    clean["waiting_for"] = str(e.get("waiting_for", ""))[:40]
                    clean["on"] = str(e.get("on", ""))[:200]
                out[key][pl] = clean
        return out

    def _write(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.file.parent, prefix=".locks-")
        with os.fdopen(fd, "w") as f:
            json.dump({"version": 1, **data}, f, indent=1)
        os.replace(tmp, self.file)

    @staticmethod
    def _stale(entry: dict) -> bool:
        o = entry.get("owner") or {}
        return o.get("boot") != BOOT and not pid_alive(o.get("pid") or 0)

    # ---- the table
    def active(self) -> dict[str, dict]:
        with _mutex:
            return {k: v for k, v in self._read()["active"].items()}

    def waiting(self) -> dict[str, dict]:
        with _mutex:
            return self._read()["waiting"]

    def sweep(self) -> list[str]:
        """Release the locks whose holder is gone (the backend was killed or crashed). Returns the pipeline ids that held them."""
        with _mutex:
            data = self._read()
            gone = [k for k, v in data["active"].items() if self._stale(v)]
            for k in gone:
                del data["active"][k]
            if gone:
                self._write(data)
            return gone

    def acquire(self, pipeline: str, write_set: list[str]) -> tuple[bool, str | None, str]:
        """(True, None, "") when the write set is free and now held by `pipeline`; else (False, the pipeline it waits for, "waiting for pipeline X on src/api/") and it is put in the queue."""
        write_set = normalize_set(write_set)
        with _mutex:
            data = self._read()
            for k in [k for k, v in data["active"].items() if self._stale(v)]:
                del data["active"][k]
            data["active"].pop(pipeline, None)
            for other, e in data["active"].items():
                hit = conflicts(write_set, e["write_set"])
                if hit:
                    why = f"waiting for pipeline {other} on {hit[1] or '(the whole project)'}"
                    data["waiting"][pipeline] = {"write_set": write_set, "waiting_for": other, "on": hit[1], "since": data["waiting"].get(pipeline, {}).get("since", time.time())}
                    self._write(data)
                    return False, other, why
            data["waiting"].pop(pipeline, None)
            data["active"][pipeline] = {"write_set": write_set, "owner": {"pid": os.getpid(), "boot": BOOT}, "since": time.time()}
            self._write(data)
            return True, None, ""

    def release(self, pipeline: str) -> bool:
        """Let go of the pipeline's lock (it finished, failed or was stopped) and drop it from the queue."""
        with _mutex:
            data = self._read()
            had = pipeline in data["active"] or pipeline in data["waiting"]
            data["active"].pop(pipeline, None)
            data["waiting"].pop(pipeline, None)
            if had:
                self._write(data)
            return had
