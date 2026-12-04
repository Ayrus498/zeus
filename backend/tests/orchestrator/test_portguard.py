"""The project's own earlier service on its port is stopped before the next start; somebody else's is never touched."""
import socket
import subprocess
import sys
import time

from app.orchestrator import portguard


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(cwd, port):
    p = subprocess.Popen([sys.executable, "-c", f"import socket,time\ns=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,0);s.bind(('127.0.0.1',{port}));s.listen();time.sleep(60)"], cwd=cwd, start_new_session=True)
    for _ in range(50):
        if portguard._in_use(port):
            return p
        time.sleep(0.1)
    raise AssertionError("did not listen")


async def test_the_projects_own_orphan_is_stopped_and_the_port_freed(tmp_path):
    port, p = free_port(), None
    p = serve(tmp_path, port)
    try:
        note = await portguard.free(tmp_path, port)
        assert note.startswith("Stopped the earlier service") and not portguard._in_use(port)
        assert p.wait(timeout=5) is not None
    finally:
        p.kill()


async def test_another_programs_listener_is_left_alone(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    mine = tmp_path / "mine"
    mine.mkdir()
    port, p = free_port(), None
    p = serve(other, port)
    try:
        note = await portguard.free(mine, port)
        assert note.startswith(f"Port {port} is still held by") and "not this project's" in note and p.poll() is None
    finally:
        p.kill()


async def test_a_free_port_is_a_no_op(tmp_path):
    assert await portguard.free(tmp_path, free_port()) == ""
