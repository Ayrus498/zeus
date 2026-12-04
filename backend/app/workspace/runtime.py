"""Live (in-memory) state of a session: websocket subscribers, running task, pending approvals."""
from __future__ import annotations

import asyncio

from ..toolchain.permissions import PermissionManager


class SessionRuntime:
    def __init__(self, session_id: int, perms: PermissionManager):
        self.session_id = session_id
        self.perms = perms
        self.subscribers: set = set()
        self.task: asyncio.Task | None = None
        self.pending: dict[str, tuple[asyncio.Future, dict]] = {}
        self.log = None                          # the conversation's EventLog (workspace/eventlog.py), set by the app context
        self.log_warned = False

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    async def emit(self, event: dict):
        """The one place events are written (the event log) and sent (every window listening): `seq` is the event's number in the conversation's log, so a client can resume from it."""
        event = {**event, "session_id": self.session_id}
        if self.log:
            before = self.log.dropped
            env = self.log.stamp(event)
            if env:
                event["seq"] = env["seq"]
            if self.log.dropped > before and not self.log_warned:
                self.log_warned = True
                for ws in list(self.subscribers):
                    try:
                        await ws.send_json({"type": "notice", "level": "warn", "text": "The event log could not be written, so this part of the conversation is not recorded (the conversation itself is unaffected).", "session_id": self.session_id})
                    except Exception:
                        self.subscribers.discard(ws)
        for ws in list(self.subscribers):
            try:
                await ws.send_json(event)
            except Exception:
                self.subscribers.discard(ws)

    async def request_permission(self, req: dict) -> str:
        fut = asyncio.get_running_loop().create_future()
        self.pending[req["id"]] = (fut, req)
        await self.emit({"type": "permission_request", **req})
        try:
            return await fut
        finally:
            self.pending.pop(req["id"], None)

    async def ask(self, questions: list[dict], agent: str = "agent", project: str = "") -> tuple[str, list[dict]]:
        """clarify: put questions to the user and wait for the answers. (outcome, responses); `timed_out` when nobody answers in time, `cancelled` when the user declines."""
        import uuid
        from ..toolchain import orchestration as orch
        req = {"id": uuid.uuid4().hex, "agent": agent, "project": project, "action": "clarify", "target": questions[0]["question"][:200], "reason": "",
               "detail": {"questions": questions}}
        fut = asyncio.get_running_loop().create_future()
        self.pending[req["id"]] = (fut, req)
        await self.emit({"type": "permission_request", **req})
        try:
            decision = await asyncio.wait_for(fut, orch.CLARIFY_TIMEOUT)
        except asyncio.TimeoutError:
            return "timed_out", []
        finally:
            self.pending.pop(req["id"], None)
        return orch.parse_answers(questions, decision)

    def respond(self, req_id: str, decision: str) -> bool:
        item = self.pending.get(req_id)
        if not item or item[0].done():
            return False
        if item[1].get("action") == "clarify":                  # the answers (JSON), not an approval
            item[0].set_result(str(decision)[:8000] if decision not in ("once", "session") else "reject")
            return True
        item[0].set_result(decision if decision in ("once", "session") else "reject")
        return True

    def reject_all(self):
        for fut, _ in list(self.pending.values()):
            if not fut.done():
                fut.set_result("reject")
