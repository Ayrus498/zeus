#!/usr/bin/env python3
"""What the sandbox costs per command: the same commands run bare and in the sandbox, N times each, in a throw-away project. Writes docs/benchmark/sandbox-overhead.md. Needs bubblewrap."""
from __future__ import annotations

import asyncio
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.toolchain.runner import Runner  # noqa: E402
from app.toolchain.sandbox import Sandbox  # noqa: E402

N = 20
CASES = {"true (the bare cost of starting a sandbox)": "true", "python3 -c pass": "python3 -c pass", "a pytest run of 3 tests": f"{sys.executable} -m pytest -q -p no:cacheprovider t.py"}


async def timed(cmd: str, cwd: str, sb: Sandbox | None) -> float:
    t = time.perf_counter()
    r = await Runner().run("o", cmd, cwd, 120, sandbox=sb)
    assert r["exit_code"] == 0, r["output"][-300:]
    return (time.perf_counter() - t) * 1000


async def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="zeus-overhead-", dir=Path.home() / ".cache"))
    (work / "t.py").write_text("def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2 > 1\n\n\ndef test_c():\n    assert 'a' in 'abc'\n")
    import os
    import sys as _s
    os.environ["ZEUS_SANDBOX_RO"] = os.pathsep.join({_s.prefix, str(Path(_s.executable).resolve().parent.parent), _s.base_prefix})
    sb = Sandbox(str(work))
    ok, why = sb.ready()
    if not ok:
        print(why)
        return 2
    rows = []
    for name, cmd in CASES.items():
        bare = [await timed(cmd, str(work), None) for _ in range(N)]
        boxed = [await timed(cmd, str(work), sb) for _ in range(N)]
        rows.append((name, statistics.median(bare), statistics.median(boxed)))
    text = ["# Sandbox overhead", "", f"Median of {N} runs per command on this computer ({time.strftime('%Y-%m-%d')}); the same command bare (the gated runner) and in the sandbox (bubblewrap, no network).", "",
            "| Command | Bare (ms) | Sandboxed (ms) | Overhead (ms) |", "|---|---|---|---|"]
    text += [f"| {n} | {b:.0f} | {s:.0f} | {s - b:+.0f} |" for n, b, s in rows]
    out = ROOT / "docs" / "benchmark" / "sandbox-overhead.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(text) + "\n")
    print("\n".join(text))
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
