#!/usr/bin/env python3
"""The orchestrator benchmark: `make bench-orchestrator MODELS=a,b SPECS=x,y RUNS=3`. Writes docs/benchmark/runs/<run-id>.json for each run and docs/benchmark/results-<date>.md.
It never commits or pushes anything. It uses a real Ollama (ZEUS_BENCH_OLLAMA_URL, default http://127.0.0.1:11434)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.bench import report, specs  # noqa: E402
from scripts.bench.caps import Caps  # noqa: E402
from scripts.bench.isolation import changes, owner_places, snapshot  # noqa: E402
from scripts.bench.runner import ROOT, run_once  # noqa: E402

OUT = ROOT / "docs" / "benchmark"
DEFAULT_CODER = "qwen3-coder:30b"


def installed(url: str) -> list[dict]:
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=10) as r:
        return json.loads(r.read()).get("models", [])


def choose_models(have: list[dict], default: str = DEFAULT_CODER) -> list[str]:
    """The default coding model if it is installed (else the largest installed that is not huge), plus the nearest smaller and the nearest larger installed one: three sizes."""
    by_size = sorted(have, key=lambda m: m.get("size", 0))
    names = [m["name"] for m in by_size if "embed" not in m["name"]]
    if not names:
        return []
    base = default if default in names else names[len(names) // 2]
    i = names.index(base)
    pick = [base] + ([names[i - 1]] if i > 0 else []) + ([names[i + 1]] if i + 1 < len(names) else [])
    return pick[:3]


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models", default="", help="comma-separated Ollama tags (default: the default coding model, a smaller and a larger installed one)")
    ap.add_argument("--specs", default="", help="comma-separated spec ids (default: all)")
    ap.add_argument("--runs", type=int, default=3, help="runs per (spec, model): N")
    ap.add_argument("--wall-minutes", type=float, default=45)
    ap.add_argument("--steps", type=int, default=150)
    ap.add_argument("--keep", action="store_true", help="keep each run's temporary folder")
    ap.add_argument("--list", action="store_true", help="list the specs and the models that would be used, then exit")
    a = ap.parse_args(argv)
    url = __import__("os").environ.get("ZEUS_BENCH_OLLAMA_URL", "http://127.0.0.1:11434")
    ids = [s for s in a.specs.replace(" ", "").split(",") if s] or specs.all_ids()
    unknown = [s for s in ids if s not in specs.all_ids()]
    if unknown:
        print(f"unknown spec: {', '.join(unknown)} (have: {', '.join(specs.all_ids())})", file=sys.stderr)
        return 2
    try:
        have = installed(url)
    except Exception as e:  # noqa: BLE001
        print(f"Ollama is not reachable at {url}: {e}", file=sys.stderr)
        return 2
    models = [m for m in a.models.replace(" ", "").split(",") if m] or choose_models(have)
    missing = [m for m in models if m not in {h["name"] for h in have}]
    if missing or not models:
        print(f"model(s) not installed: {', '.join(missing) or '(none chosen)'}. Installed: {', '.join(h['name'] for h in have)}", file=sys.stderr)
        return 2
    print(f"specs: {', '.join(ids)}\nmodels: {', '.join(models)}\nruns per pair: {a.runs}")
    if a.list:
        return 0
    caps = Caps(wall_seconds=a.wall_minutes * 60, steps=a.steps)
    before = snapshot(owner_places())
    (OUT / "runs").mkdir(parents=True, exist_ok=True)
    ids_done, records = [], []
    for sid in ids:
        spec = specs.load(sid)
        for model in models:
            for i in range(1, a.runs + 1):
                rec = run_once(spec, model, i, caps, url, keep=a.keep)
                (OUT / "runs" / f"{rec['run_id']}.json").write_text(json.dumps(rec, indent=2))
                ids_done.append(rec["run_id"])
                records.append(rec)
    touched = changes(before, snapshot(owner_places()))
    date = time.strftime("%Y-%m-%d")
    summary = report.summarize(records)
    tol_file = OUT / "tolerance.json"
    tol = json.loads(tol_file.read_text()) if tol_file.is_file() else None
    prev_files = sorted(p for p in OUT.glob("results-*.json") if p.name != f"results-{date}.json")
    prev = json.loads(prev_files[-1].read_text()).get("summary") if prev_files else None             # (the file holds the summary under "summary")
    comparison = report.within_tolerance(prev, summary, tol) if prev else None
    text = report.markdown(summary, date, commit(), a.runs, {"wall_seconds": caps.wall_seconds, "steps": caps.steps}, tol, comparison, prev_files[-1].name if prev_files else None)
    text += "\n## Isolation (AC3)\n\n" + ("No file under the owner's ~/.zeus or data folder was added, removed or changed during the suite.\n" if not touched else
                                          "**These files in the owner's places changed during the suite (check whether the installed app was running):**\n" + "\n".join(f"- {t}" for t in touched[:30]) + "\n")
    (OUT / f"results-{date}.md").write_text(text)
    (OUT / f"results-{date}.json").write_text(json.dumps({"date": date, "commit": commit(), "n": a.runs, "summary": summary, "runs": ids_done}, indent=2))
    if tol is None:                                                                    # the tolerance is chosen after the first run and then kept
        tol_file.write_text(json.dumps({"chosen": date, **{k: round(v, 4) for k, v in report.DEFAULT_TOLERANCE.items()}, "note": "Chosen after the first full run; change it only with a note here."}, indent=2))
    print(f"\nWrote {OUT / f'results-{date}.md'} and {len(ids_done)} run record(s) in {OUT / 'runs'}")
    for m, v in sorted(summary["models"].items()):
        print(f"  {m}: {v['pass_rate'] * 100:.0f}% ({v['passes']}/{v['runs']})")
    return 1 if touched else 0


if __name__ == "__main__":
    sys.exit(main())
