#!/usr/bin/env bash
# Download every Python dependency of the package as wheels into build/wheelhouse so the .deb installs them offline (no PyPI at install time): the backend's own requirements AND the optional
# document converter's (requirements-docs.txt), for the Python the package carries (build/python, see fetch-python.sh). Re-runs only when the requirements or that Python change.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
"$ROOT/packaging/fetch-python.sh"
PY="$ROOT/build/python/bin/python3"
OUT="$ROOT/build/wheelhouse"
REQ="$ROOT/backend/requirements.txt"
REQDOCS="$ROOT/backend/requirements-docs.txt"
TAG="$("$PY" -c 'import sys,platform;print(f"cp{sys.version_info.major}{sys.version_info.minor}-{platform.machine()}-{platform.python_version()}")')"
STAMP="$(cat "$REQ" "$REQDOCS" | sha256sum | cut -d' ' -f1)-$TAG"

if [ -f "$OUT/.stamp" ] && [ "$(cat "$OUT/.stamp")" = "$STAMP" ] && ls "$OUT"/*.whl >/dev/null 2>&1; then
  echo "wheelhouse up to date ($TAG, $(ls "$OUT"/*.whl | wc -l) wheels)"; exit 0
fi
rm -rf "$OUT"; mkdir -p "$OUT"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
"$PY" -m venv "$TMP/v"
echo "Downloading wheels for $TAG (needs PyPI once, at build time)..."
"$TMP/v/bin/pip" download --quiet --disable-pip-version-check --only-binary=:all: \
  --timeout "${PIP_TIMEOUT:-120}" --retries "${PIP_RETRIES:-10}" -r "$REQ" -r "$REQDOCS" -d "$OUT"
# Both sets must really install offline into a clean environment of the bundled Python before we ship them.
"$TMP/v/bin/pip" install --quiet --disable-pip-version-check --no-index --find-links "$OUT" -r "$REQ"
"$TMP/v/bin/pip" install --quiet --disable-pip-version-check --no-index --find-links "$OUT" --target "$TMP/docs" -r "$REQDOCS"
echo "$STAMP" > "$OUT/.stamp"
echo "wheelhouse ready: $(ls "$OUT"/*.whl | wc -l) wheels, $(du -sh "$OUT" | cut -f1)"
