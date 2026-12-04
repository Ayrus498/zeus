"""A model that is too slow to answer fails with a message that says so (not a bare "ReadTimeout:"), and the wait can be set."""
import http.server
import threading
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaError, OllamaProvider, read_timeout


def test_the_wait_is_thirty_minutes_unless_set(monkeypatch):
    monkeypatch.delenv("ZEUS_MODEL_TIMEOUT", raising=False)
    assert read_timeout() == 1800.0
    monkeypatch.setenv("ZEUS_MODEL_TIMEOUT", "3600")
    assert read_timeout() == 3600.0
    monkeypatch.setenv("ZEUS_MODEL_TIMEOUT", "5")
    assert read_timeout() == 30.0                       # never so short that a model that is only loading fails
    monkeypatch.setenv("ZEUS_MODEL_TIMEOUT", "soon")
    assert read_timeout() == 1800.0


@pytest.fixture
def slow_server():
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            time.sleep(3)
            try:
                self.send_response(200)
                self.end_headers()
            except OSError:
                pass

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


async def test_a_model_that_does_not_answer_in_time_gets_an_explaining_error(slow_server, monkeypatch):
    monkeypatch.setattr("app.modelconnectors.ollama.provider.read_timeout", lambda: 1.0)
    with pytest.raises(OllamaError) as e:
        async for _ in OllamaProvider(slow_server).chat_stream("m", [{"role": "user", "content": "hi"}], None, 2048):
            pass
    msg = str(e.value)
    assert "did not answer within" in msg and "ReadTimeout" in msg and "ZEUS_MODEL_TIMEOUT" in msg and "smaller model" in msg


async def test_an_unreachable_ollama_says_so():
    with pytest.raises(OllamaError, match="not reachable"):
        async for _ in OllamaProvider("http://127.0.0.1:1").chat_stream("m", [{"role": "user", "content": "hi"}], None, 2048):
            pass
