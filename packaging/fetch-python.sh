#!/usr/bin/env bash
# Fetch the Python the .deb carries (see python-standalone.env) into build/python, checking its SHA-256. Needs the network once; the downloaded archive is cached in build/cache.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
. "$ROOT/packaging/python-standalone.env"
OUT="$ROOT/build/python"
CACHE="$ROOT/build/cache"
FILE="$CACHE/cpython-$PY_VERSION-$PBS_RELEASE-x86_64-linux.tar.gz"
if [ -x "$OUT/bin/python3" ] && [ "$("$OUT/bin/python3" -c 'import platform;print(platform.python_version())')" = "$PY_VERSION" ]; then
  echo "bundled Python $PY_VERSION ready"; exit 0
fi
mkdir -p "$CACHE"
if [ ! -f "$FILE" ]; then
  echo "Downloading Python $PY_VERSION (about 35 MB, once)..."
  curl -fL --retry 5 --retry-delay 3 -o "$FILE.part" "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE/$PBS_FILE"
  mv "$FILE.part" "$FILE"
fi
echo "$PBS_SHA256  $FILE" | sha256sum -c - >/dev/null || { echo "the downloaded Python does not match its recorded SHA-256 ($FILE); it was removed, try again" >&2; rm -f "$FILE"; exit 1; }
rm -rf "$OUT" "$ROOT/build/python.tmp"
mkdir -p "$ROOT/build/python.tmp"
tar -xzf "$FILE" -C "$ROOT/build/python.tmp"
mv "$ROOT/build/python.tmp/python" "$OUT"
rmdir "$ROOT/build/python.tmp"
"$OUT/bin/python3" -c "import venv, ensurepip, sqlite3, ssl, platform; print('bundled Python', platform.python_version(), 'ready')"
