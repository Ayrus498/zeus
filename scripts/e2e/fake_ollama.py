#!/usr/bin/env python3
"""A stand-in for Ollama used by the end-to-end suite: the endpoints Zeus-Agent calls, with scripted answers (no model, no GPU).

Chosen by the last user message: "CREATE" streams a create_file tool call (hello.py), "LINK <address>" answers with a Markdown link to it, anything else streams "Hello from fake ollama".
After a tool result it answers "Done." Usage: fake_ollama.py PORT
"""
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "fake-coder:1b"
SLOW = "fake-slow:1b"                                          # takes FAKE_OLLAMA_SLOW_LOAD seconds (default 2) to load, like a big model
DETAILS = {"family": "qwen2", "parameter_size": "1B", "quantization_level": "Q4_K_M"}
TAGS = {"models": [{"name": n, "size": 800_000_000, "modified_at": "2026-01-01T00:00:00Z", "details": DETAILS} for n in (MODEL, SLOW)]}
LOADED: dict[str, int] = {}                                     # what is "in memory" (name -> num_ctx), served by /api/ps
LOCK = threading.Lock()
SHOW = {"model_info": {"general.architecture": "qwen2", "qwen2.context_length": 32768, "qwen2.block_count": 24, "qwen2.attention.head_count": 14,
                       "qwen2.attention.head_count_kv": 2, "qwen2.embedding_length": 896, "qwen2.attention.key_length": 64},
        "capabilities": ["completion", "tools"], "template": "{{ .Prompt }}", "parameters": "", "details": TAGS["models"][0]["details"]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/version":
            return self._json({"version": "0.0.0-fake"})
        if self.path == "/api/tags":
            return self._json(TAGS)
        if self.path == "/api/ps":
            with LOCK:
                return self._json({"models": [{"name": n, "model": n, "size": 800_000_000, "size_vram": 800_000_000 if n != SLOW else 400_000_000,
                                               "expires_at": "2099-01-01T00:00:00Z", "context_length": c} for n, c in LOADED.items()]})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/show":
            return self._json(SHOW)
        if self.path == "/api/generate":                              # load (empty prompt) or unload (keep_alive 0), as Ollama does
            name = body.get("model", "")
            if name not in (MODEL, SLOW):
                return self._json({"error": f"model '{name}' not found"}, 404)
            unload = body.get("keep_alive") == 0
            if not unload:
                time.sleep(float(os.environ.get("FAKE_OLLAMA_SLOW_LOAD", "2")) if name == SLOW else 0.0)
            with LOCK:
                if unload:
                    LOADED.pop(name, None)
                else:
                    LOADED[name] = (body.get("options") or {}).get("num_ctx") or 4096
            if os.environ.get("FAKE_OLLAMA_EVENTS"):
                with open(os.environ["FAKE_OLLAMA_EVENTS"], "a") as f:
                    f.write(json.dumps({"op": "unload" if unload else "load", "model": name, "num_ctx": (body.get("options") or {}).get("num_ctx")}) + "\n")
            return self._json({"model": name, "done": True, **({"done_reason": "unload"} if unload else {})})
        if self.path != "/api/chat":
            return self._json({"error": "not found"}, 404)
        msgs = body.get("messages", [])
        if os.environ.get("FAKE_OLLAMA_LOG"):                       # one line per request: lets a test check what the model was really sent
            with open(os.environ["FAKE_OLLAMA_LOG"], "a") as f:
                f.write(json.dumps({"messages": msgs}) + "\n")
        last = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        out = lambda o: (self.wfile.write(json.dumps(o).encode() + b"\n"), self.wfile.flush())  # noqa: E731
        if msgs and msgs[-1]["role"] == "tool":
            out({"message": {"role": "assistant", "content": "Done."}, "done": False})
        elif last.startswith("LINK "):                               # an answer that contains a link, for the Browser tool's case
            for t in ("See ", f"[the page]({last[5:].strip()})", " for details"):
                out({"message": {"role": "assistant", "content": t}, "done": False})
        elif "REPAIR round" in last and body.get("tools"):                  # the debugger: the test expected the wrong number
            out({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "edit_file", "arguments": {
                "path": "tests/test_app.py", "old_str": "== 3", "new_str": "== 2", "reason": "e2e repair"}}}]}, "done": False})
        elif re.search(r"STAGE (\d) of 7", last) and body.get("tools"):        # the Orchestrator: write this stage's document (and code or tests)
            n = int(re.search(r"STAGE (\d) of 7", last).group(1))
            files = [(re.search(r"Write the document at (docs/[\w./-]+?\.md)", last).group(1), "# Stage %d\n\nWritten by the fake model for the e2e run, long enough to count as a document.\n" % n)]
            if n == 5:
                files.append(("src/app.py", "def add(a, b):\n    return a + b\n"))
            if n == 6:
                files.append(("tests/test_app.py", "from src.app import add\n\n\ndef test_add():\n    assert add(1, 1) == 3\n"))
            out({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {"path": p, "content": c, "reason": "e2e"}}} for p, c in files]}, "done": False})
        elif "WRITE_PAGE" in last and body.get("tools"):                    # an HTML page the agent wrote (it should open in the Browser tool)
            out({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {
                "path": "page.html", "content": "<!doctype html><title>Agent page</title><h1 id=hi>Hello from the agent page</h1>", "reason": "e2e"}}}]}, "done": False})
        elif "START_SERVER" in last and body.get("tools"):                  # a web service started by a command (it should open in the Browser tool)
            out({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "run_command", "arguments": {
                "command": "python3 -u -m http.server 18731 --bind 127.0.0.1", "reason": "e2e"}}}]}, "done": False})
        elif "CREATE" in last and body.get("tools"):
            out({"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {
                "path": "hello.py", "content": "print('hi from e2e')\n", "reason": "e2e"}}}]}, "done": False})
        else:
            for t in ("Hello", " from", " fake ollama"):
                out({"message": {"role": "assistant", "content": t}, "done": False})
        out({"message": {"role": "assistant", "content": ""}, "done": True, "prompt_eval_count": 11, "eval_count": 7, "eval_duration": 70_000_000})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
