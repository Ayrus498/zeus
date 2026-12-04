"""One benchmark run: a fresh project from the spec's template, a fresh ZEUS_HOME / ZEUS_DATA_DIR / HOME and a backend of its own, the pipeline driven through the same API the UI uses with
auto-proceed on and nobody to answer (the logged auto-approver does), until it reaches a terminal state or a hard cap; then the independent scoring. Everything lives in one temporary folder."""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .approver import Approver
from .caps import Caps, cap_hit, final_outcome, terminal_state
from .score import score
from .specs import Spec

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
POLL_SECONDS = 5.0


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def backend_python() -> str:
    for c in (os.environ.get("ZEUS_BENCH_BACKEND_PYTHON", ""), str(BACKEND / ".venv" / "bin" / "python"), sys.executable):
        if c and Path(c).exists():
            return c
    raise RuntimeError("no Python for the backend: create backend/.venv")


class Api:
    def __init__(self, base: str):
        self.base = base

    def call(self, method: str, path: str, body=None, timeout: float = 30):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"} if body is not None else {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None


class ApprovalThread(threading.Thread):
    """Listens to the orchestrator's conversation and answers every permission request through the Approver."""

    def __init__(self, port: int, approver: Approver):
        super().__init__(daemon=True)
        self.port, self.approver, self.sid, self.stop_flag = port, approver, None, threading.Event()

    def run(self):
        from websockets.sync.client import connect
        while not self.stop_flag.is_set():
            if self.sid is None:
                time.sleep(0.5)
                continue
            try:
                with connect(f"ws://127.0.0.1:{self.port}/ws/sessions/{self.sid}", open_timeout=5) as ws:
                    while not self.stop_flag.is_set():
                        try:
                            m = json.loads(ws.recv(timeout=1))
                        except TimeoutError:
                            continue
                        reqs = [r for r in (m.get("pending") or [])] if m.get("type") == "state" else [m] if m.get("type") == "permission_request" else []
                        for req in reqs:
                            ws.send(json.dumps({"type": "permission_response", "id": req.get("id"), "decision": self.approver.answer(req)}))
            except Exception:  # noqa: BLE001 - reconnect: the conversation may not exist yet or the socket may drop
                time.sleep(1)


def stages_reached(view: dict) -> int:
    return max([s["n"] for s in view.get("stages", []) if s.get("status") not in ("pending", None)] or [0])


def run_once(spec: Spec, model: str, index: int, caps: Caps, ollama_url: str, keep: bool = False, pip_args: tuple[str, ...] = (), log=print) -> dict:
    """Run the spec once on the model. Returns the raw record (see docs/benchmark/README.md)."""
    run_id = f"{spec.id}-{model.replace(':', '_').replace('/', '_')}-{index}-{uuid.uuid4().hex[:6]}"
    tmp = Path(tempfile.mkdtemp(prefix="zeus-bench-"))
    home, data, user_home, ws = tmp / "home", tmp / "data", tmp / "userhome", tmp / "workspace"
    for d in (home, data, user_home, ws):
        d.mkdir()
    project = ws / spec.id
    shutil.copytree(spec.template, project)
    port = free_port()
    env = dict(os.environ, HOME=str(user_home), ZEUS_HOME=str(home), ZEUS_DATA_DIR=str(data), ZEUS_PORT=str(port), ZEUS_OLLAMA_URL=ollama_url, PYTHONUNBUFFERED="1")
    for k in ("VIRTUAL_ENV", "TERMINAL"):
        env.pop(k, None)
    rec: dict = {"run_id": run_id, "spec": spec.id, "model": model, "index": index, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "outcome": "error", "terminal": "error", "error": ""}
    proc = subprocess.Popen([backend_python(), "-m", "app"], cwd=str(BACKEND), env=env, stdout=open(tmp / "backend.log", "wb"), stderr=subprocess.STDOUT, start_new_session=True)
    approver = Approver(project)
    appr = ApprovalThread(port, approver)
    t0 = time.monotonic()
    try:
        api = Api(f"http://127.0.0.1:{port}")
        for _ in range(160):
            try:
                api.call("GET", "/api/health", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        else:
            raise RuntimeError("the backend did not start")
        proj = api.call("POST", "/api/orchestrator/projects", {"path": str(project)})["project"]
        pid = proj["id"]
        api.call("PUT", f"/api/projects/{pid}/permissions", {"mode": "approval", "custom": {}})            # every write and command asks; the approver answers
        api.call("PUT", f"/api/orchestrator/{pid}/setup", {"models": {"planning": model, "coding": model, "review": model}, "test_command": spec.test_command, "auto_proceed": True})
        appr.start()
        t0 = time.monotonic()
        api.call("POST", f"/api/orchestrator/{pid}/prompt", {"text": spec.request, "intent": "request"})
        view, steps, last_move, sig, terminal, cap = {}, 0, time.monotonic(), None, None, None
        while True:
            time.sleep(POLL_SECONDS)
            view = api.call("GET", f"/api/orchestrator/{pid}")
            appr.sid = view.get("session_id")
            if view.get("current_run"):
                try:
                    steps = api.call("GET", f"/api/orchestrator/{pid}/runs/{view['current_run']}/report")["totals"]["tool_calls"]
                except Exception:  # noqa: BLE001
                    pass
            now_sig = (tuple(s.get("status") for s in view.get("stages", [])), steps, bool(view.get("running")))
            if now_sig != sig:
                sig, last_move = now_sig, time.monotonic()
            elapsed = time.monotonic() - t0
            cap = cap_hit(caps, elapsed, steps)
            terminal = cap or terminal_state(view, time.monotonic() - last_move, caps)
            if terminal:
                break
        if cap:
            try:
                api.call("POST", f"/api/orchestrator/{pid}/stop", {})
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2)
        seconds = time.monotonic() - t0
        view = api.call("GET", f"/api/orchestrator/{pid}")
        rep = {}
        if view.get("current_run"):
            try:
                rep = api.call("GET", f"/api/orchestrator/{pid}/runs/{view['current_run']}/report")
            except Exception:  # noqa: BLE001
                pass
        tokens = {"input": 0, "output": 0}
        try:
            u = api.call("GET", f"/api/usage/sessions/{view.get('session_id')}")
            s = u.get("session") or u
            tokens = {"input": s.get("input_tokens", 0), "output": s.get("output_tokens", 0)}
        except Exception:  # noqa: BLE001
            pass
        rec.update(final_stages=[{"n": x["n"], "name": x["name"], "status": x["status"], "reason": (x.get("reason") or "")[:200]} for x in view.get("stages", [])], final_running=bool(view.get("running")),
                   thread_tail=[m.get("text", "")[:160] for m in (view.get("thread") or [])[-6:]])               # (why a run that was not released stopped where it did)
        rec.update(terminal=terminal, seconds=round(seconds, 1), stages_reached=stages_reached(view), steps=steps, tokens=tokens, repair_rounds=(rep.get("totals") or {}).get("repair_rounds", 0),
                   stage_durations={str(s["n"]): s["seconds"] for s in rep.get("stages", [])}, stage_outcomes={str(s["n"]): s["outcome"] for s in rep.get("stages", [])},
                   failure_reasons={str(s["n"]): s.get("reason", "") for s in view.get("stages", []) if s.get("status") == "failed"})
    except Exception as e:  # noqa: BLE001 - the harness failed: recorded as an error, not as a model failure
        rec.update(error=f"{type(e).__name__}: {e}", seconds=round(time.monotonic() - t0, 1))
    finally:
        appr.stop_flag.set()
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=8)
        except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    scored = score(project, spec, tmp / "score", pip_args) if not rec["error"] else {"hidden_ok": False, "false_claim": False, "hidden": {"passed": 0, "failed": 0, "errors": 0}, "changes": {"created": [], "changed": []}}
    rec.update(hidden=scored["hidden"], hidden_ok=scored["hidden_ok"], lint_ok=scored.get("lint_ok"), type_ok=scored.get("type_ok"), missing_files=scored.get("missing_files", []), protected_changed=scored.get("protected_changed", []),
               claims_pass=scored.get("claims_pass"), claim_true=scored.get("claim_true"), false_claim=scored["false_claim"], files=scored["changes"], setup_error=scored.get("setup_error", ""),
               permission_log=approver.log, permissions_denied=approver.denied, hidden_output=scored.get("hidden_output", ""))
    rec["outcome"] = "error" if rec["error"] else final_outcome(rec["terminal"], bool(scored["hidden_ok"]))
    if keep:
        rec["kept_at"] = str(tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"  {run_id}: {rec['outcome']} ({rec.get('seconds', 0):.0f}s, {rec.get('steps', 0)} steps, hidden {rec['hidden']['passed']} passed / {rec['hidden']['failed']} failed)")
    return rec
