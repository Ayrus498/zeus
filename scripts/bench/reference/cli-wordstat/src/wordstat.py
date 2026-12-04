"""Reference solution (used only to prove the hidden tests are satisfiable)."""
import argparse
import json
import re
import sys
from collections import Counter


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="wordstat", exit_on_error=False)
    ap.add_argument("file")
    ap.add_argument("--top", default="5")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
        top = int(a.top)
    except (argparse.ArgumentError, SystemExit, ValueError):
        return 2
    if top < 1:
        return 2
    try:
        text = open(a.file, encoding="utf-8").read()
    except OSError:
        print(f"cannot read {a.file}", file=sys.stderr)
        return 2
    counts = Counter(re.findall(r"[a-z']+", text.lower()))
    rows = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    if a.json:
        print(json.dumps([{"word": w, "count": c} for w, c in rows]))
    else:
        for w, c in rows:
            print(f"{w} {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
