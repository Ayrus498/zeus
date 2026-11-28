#!/usr/bin/env bash
# Install everything needed to build Zeus-Agent from source on Ubuntu/Debian (and derivatives).
#
#   ./setup.sh                  install what is missing (asks once before using sudo)
#   ./setup.sh --yes            same, without asking
#   ./setup.sh --check          only report what is installed / missing; change nothing (exit 1 if anything is missing)
#   ./setup.sh --dry-run        print every command that would run; change nothing
#   ./setup.sh --tools-only     skip the project step below (only install the system tools)
#
# After the tools it also sets up the project itself (what `make setup` does, plus the browser the end-to-end tests need):
# backend/.venv with the Python packages (build-deb.sh refuses to build without it), frontend npm packages (npm ci), Playwright Chromium.
#
# What it installs, and why (found by reading packaging/build-deb.sh, Makefile, src-tauri/, frontend/, backend/):
#   system packages (apt)  build-essential pkg-config patchelf libssl-dev libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev
#                          librsvg2-dev libsoup-3.0-dev libjavascriptcoregtk-4.1-dev   -> `tauri build --bundles deb` (Tauri 2, Linux)
#                          python3 python3-venv python3-pip python3-dev                -> backend (FastAPI), tests, wheelhouse; -dev: lets pip build a package from source if it has no wheel
#                          git curl ca-certificates xz-utils file make zenity          -> agent tools, downloads, Makefile, folder picker
#   Node.js >= 20.19 + npm -> frontend (Vite 8, React, Vitest); from apt when it is new enough, else the official tarball (checksummed)
#   Rust >= 1.85 + cargo   -> src-tauri; from apt when it is new enough, else rustup (official installer)
#
# Safe to run again: anything already present and recent enough is left alone. Nothing here touches your project files unless you
# pass --with-project. Exit codes: 0 all good, 1 something is missing or failed, 2 bad usage / unsupported system.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---- versions ---------------------------------------------------------------------------------------------------------------
MIN_NODE="20.19.0"          # vite 8 in frontend/package-lock.json: ^20.19.0 || ^22.13.0 || >=23.5.0
MIN_RUST="1.85.0"           # Tauri 2 and its dependency tree need edition 2024 support
MIN_PYTHON="3.10"           # README / .deb depends: python3 (>= 3.10)
NODE_FALLBACK="22.16.0"     # used only when apt's Node is too old

APT_PACKAGES=(
  build-essential pkg-config patchelf file make git curl ca-certificates xz-utils zenity
  python3 python3-venv python3-pip python3-dev
  libssl-dev libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev
  libsoup-3.0-dev libjavascriptcoregtk-4.1-dev
)

# ---- output helpers ---------------------------------------------------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then B=$'\e[1m'; R=$'\e[31m'; G=$'\e[32m'; Y=$'\e[33m'; Z=$'\e[0m'; else B=""; R=""; G=""; Y=""; Z=""; fi
info() { printf '%s==>%s %s\n' "$B" "$Z" "$*"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$Z" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$Z" "$*" >&2; }
err()  { printf '%serror:%s %s\n' "$R" "$Z" "$*" >&2; }
die()  { err "$1"; exit "${2:-1}"; }

usage() { sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

# ---- arguments --------------------------------------------------------------------------------------------------------------
ASSUME_YES=0; DRY=0; CHECK=0; WITH_PROJECT=1
for a in "$@"; do
  case "$a" in
    -y|--yes) ASSUME_YES=1 ;;
    -n|--dry-run) DRY=1 ;;
    -c|--check) CHECK=1 ;;
    --tools-only) WITH_PROJECT=0 ;;
    --with-project) WITH_PROJECT=1 ;;   # kept for older instructions: now the default
    -h|--help) usage; exit 0 ;;
    *) err "unknown argument: $a"; usage >&2; exit 2 ;;
  esac
done

# ---- failure reporting ------------------------------------------------------------------------------------------------------
CURRENT_STEP="starting"
TMP=""
cleanup() { [ -n "$TMP" ] && rm -rf "$TMP"; return 0; }
on_error() {
  local rc=$? line=$1
  err "step failed: $CURRENT_STEP (setup.sh line $line, exit $rc)"
  err "fix the problem above and run ./setup.sh again; finished steps are skipped"
  exit "$rc"
}
trap 'on_error $LINENO' ERR
trap cleanup EXIT
trap 'err "interrupted"; exit 130' INT TERM

# Run a command, or only print it with --dry-run.
run() { if [ "$DRY" = 1 ]; then printf '  [dry-run] %s\n' "$*"; else "$@"; fi; }
have() { command -v "$1" >/dev/null 2>&1; }
# ver_ge A B  ->  true when version A >= B (dotted numbers).
ver_ge() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n1)" = "$2" ]; }
# First dotted-number version in a string ("v22.1.0", "rustc 1.93.1 (...)", "Python 3.14.4").
first_version() { grep -oE '[0-9]+(\.[0-9]+){1,2}' <<<"$1" | head -n1; }

# Tools installed under $HOME by this script (or by you earlier) must be visible to the checks below and to the build.
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env" || true

# ---- system checks ----------------------------------------------------------------------------------------------------------
CURRENT_STEP="checking the system"
[ "$(uname -s)" = "Linux" ] || die "this script is for Linux (found $(uname -s))" 2
have apt-get && have dpkg || die "apt-get/dpkg not found. Zeus-Agent builds a .deb, so this script supports Debian, Ubuntu and derivatives only.
Install the equivalents by hand: see the package list at the top of $0." 2
case "$(uname -m)" in x86_64|amd64) NODE_ARCH="x64" ;; aarch64|arm64) NODE_ARCH="arm64" ;; *) NODE_ARCH="" ;; esac
if [ "$(id -u)" -eq 0 ]; then
  SUDO=""
  [ -n "${SUDO_USER:-}" ] && warn "running through sudo: Rust/Node installed under \$HOME will go to root's home. Prefer running ./setup.sh as your own user."
else
  SUDO="sudo"
fi

pkg_installed() { [ "$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null)" = "install ok installed" ]; }
apt_candidate() { apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2}' | grep -v '(none)' || true; }

# ---- status of each requirement ---------------------------------------------------------------------------------------------
MISSING_APT=()
python_ok() { have python3 && ver_ge "$(first_version "$(python3 --version 2>&1)")" "$MIN_PYTHON"; }
venv_ok() { # python3-venv is only really there if a venv with pip can be created
  local d; d="$(mktemp -d)"; if python3 -m venv "$d/v" >/dev/null 2>&1 && [ -x "$d/v/bin/pip" ]; then rm -rf "$d"; return 0; fi; rm -rf "$d"; return 1
}
node_ok() { have node && have npm && ver_ge "$(first_version "$(node --version 2>&1)")" "$MIN_NODE"; }
rust_ok() { have rustc && have cargo && ver_ge "$(first_version "$(rustc --version 2>&1)")" "$MIN_RUST"; }

collect_missing_apt() {
  MISSING_APT=()
  local p
  for p in "${APT_PACKAGES[@]}"; do pkg_installed "$p" || MISSING_APT+=("$p"); done
}

report() { # prints the table and returns 1 when something is missing
  local bad=0 p
  collect_missing_apt
  info "Status"
  if [ "${#MISSING_APT[@]}" -eq 0 ]; then ok "system packages: all ${#APT_PACKAGES[@]} installed"
  else warn "system packages missing: ${MISSING_APT[*]}"; bad=1; fi
  if python_ok; then ok "python3 $(first_version "$(python3 --version 2>&1)") (>= $MIN_PYTHON)"; else warn "python3 >= $MIN_PYTHON not found"; bad=1; fi
  if have python3 && venv_ok; then ok "python venv + pip work"; else warn "python3 -m venv (with pip) does not work (package python3-venv)"; bad=1; fi
  if node_ok; then ok "node $(node --version) / npm $(npm --version) (>= $MIN_NODE)"; else warn "Node.js >= $MIN_NODE with npm not found"; bad=1; fi
  if rust_ok; then ok "$(rustc --version) / $(cargo --version | cut -d' ' -f1-2) (>= $MIN_RUST)"; else warn "Rust >= $MIN_RUST with cargo not found"; bad=1; fi
  if [ "$WITH_PROJECT" = 1 ]; then
    if [ -x "$ROOT/backend/.venv/bin/python" ] && "$ROOT/backend/.venv/bin/python" -c 'import fastapi, pytest, playwright' 2>/dev/null; then ok "backend/.venv has the backend and test packages"
    else warn "backend/.venv is missing or incomplete (make setup)"; bad=1; fi
    if [ -d "$ROOT/frontend/node_modules" ]; then ok "frontend/node_modules present"; else warn "frontend/node_modules missing (npm ci)"; bad=1; fi
  fi
  for p in git curl zenity patchelf pkg-config dpkg-deb make cc; do
    if have "$p"; then :; else warn "command not found: $p"; bad=1; fi
  done
  return "$bad"
}

if [ "$CHECK" = 1 ]; then
  if report; then info "Everything needed to build Zeus-Agent is installed."; exit 0; fi
  err "something is missing: run ./setup.sh to install it"; exit 1
fi

# ---- sudo -------------------------------------------------------------------------------------------------------------------
need_sudo() { # called once, before the first privileged command
  [ -n "$SUDO" ] || return 0
  have sudo || die "sudo is not installed. Run this script as root, or install the packages listed at the top of $0 yourself."
  [ "$DRY" = 1 ] && return 0
  if [ "$ASSUME_YES" != 1 ]; then
    if [ -t 0 ]; then
      printf 'This installs packages with sudo (apt). Continue? [Y/n] '
      local a; read -r a; case "${a:-y}" in y|Y|yes|YES) ;; *) die "cancelled" ;; esac
    else
      die "not a terminal, so I cannot ask first. Re-run with --yes to allow the installation."
    fi
  fi
  CURRENT_STEP="getting sudo access"
  sudo -v || die "could not get sudo access (wrong password, or your user may not use sudo)"
}

# ---- 1. system packages -----------------------------------------------------------------------------------------------------
APT_UPDATED=0
apt_update_once() {
  [ "$APT_UPDATED" = 1 ] && return 0
  CURRENT_STEP="apt-get update"
  run $SUDO apt-get update -qq
  APT_UPDATED=1
}

install_system_packages() {
  CURRENT_STEP="system packages"
  collect_missing_apt
  if [ "${#MISSING_APT[@]}" -eq 0 ]; then ok "system packages already installed"; return 0; fi
  info "Installing system packages: ${MISSING_APT[*]}"
  need_sudo
  apt_update_once
  CURRENT_STEP="installing system packages"
  # Name the package that this release of the distro does not have, instead of failing with one opaque apt error.
  local p unavailable=()
  for p in "${MISSING_APT[@]}"; do [ -n "$(apt_candidate "$p")" ] || unavailable+=("$p"); done
  if [ "${#unavailable[@]}" -gt 0 ]; then
    die "not available from your apt sources: ${unavailable[*]}
Tauri 2 needs libwebkit2gtk-4.1 (Ubuntu 22.04+ / Debian 12+). Enable 'universe' (sudo add-apt-repository universe) or upgrade the system."
  fi
  run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${MISSING_APT[@]}"
  ok "system packages installed"
}

# ---- 2. Node.js -------------------------------------------------------------------------------------------------------------
download() { # download URL FILE, https only, retried
  run curl -fsSL --proto '=https' --tlsv1.2 --retry 3 --retry-delay 2 --connect-timeout 20 -o "$2" "$1" \
    || die "download failed: $1 (check your network connection or proxy)"
}

install_node() {
  CURRENT_STEP="Node.js"
  if node_ok; then ok "node $(node --version) / npm $(npm --version) already installed"; return 0; fi
  have node && warn "found node $(node --version 2>&1) but need >= $MIN_NODE with npm"
  local cand; cand="$(apt_candidate nodejs | sed -E 's/^[0-9]+://; s/[^0-9.].*$//')"
  if [ -n "$cand" ] && ver_ge "$cand" "$MIN_NODE"; then
    info "Installing Node.js $cand and npm from apt"
    need_sudo; apt_update_once
    CURRENT_STEP="installing Node.js from apt"
    run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nodejs npm
  else
    [ -n "$NODE_ARCH" ] || die "no prebuilt Node.js for $(uname -m); install Node.js >= $MIN_NODE yourself and re-run"
    info "apt has Node.js ${cand:-none}, too old: installing the official Node.js $NODE_FALLBACK into ~/.local"
    TMP="${TMP:-$(mktemp -d)}"
    local base="https://nodejs.org/dist/v$NODE_FALLBACK" name="node-v$NODE_FALLBACK-linux-$NODE_ARCH"
    download "$base/$name.tar.xz" "$TMP/$name.tar.xz"
    download "$base/SHASUMS256.txt" "$TMP/SHASUMS256.txt"
    if [ "$DRY" != 1 ]; then
      (cd "$TMP" && grep " $name.tar.xz\$" SHASUMS256.txt | sha256sum -c --status -) \
        || die "checksum mismatch for $name.tar.xz: refusing to install a download that does not match nodejs.org's SHASUMS256.txt"
      ok "checksum verified"
    fi
    run mkdir -p "$HOME/.local/lib" "$HOME/.local/bin"
    run rm -rf "$HOME/.local/lib/$name"
    run tar -xJf "$TMP/$name.tar.xz" -C "$HOME/.local/lib"
    local b; for b in node npm npx; do run ln -sf "$HOME/.local/lib/$name/bin/$b" "$HOME/.local/bin/$b"; done
    hash -r
    PATH_HINT=1
  fi
  if [ "$DRY" != 1 ]; then node_ok || die "Node.js was installed but 'node'/'npm' >= $MIN_NODE is still not usable (is ~/.local/bin on your PATH?)"; ok "node $(node --version) / npm $(npm --version)"; fi
}

# ---- 3. Rust ----------------------------------------------------------------------------------------------------------------
install_rust() {
  CURRENT_STEP="Rust"
  if rust_ok; then ok "$(rustc --version) already installed"; return 0; fi
  have rustc && warn "found $(rustc --version 2>&1) but need >= $MIN_RUST"
  local cand; cand="$(apt_candidate rustc | sed -E 's/^[0-9]+://; s/[^0-9.].*$//')"
  if [ -n "$cand" ] && ver_ge "$cand" "$MIN_RUST" && ! have rustup; then
    info "Installing Rust $cand (rustc + cargo) from apt"
    need_sudo; apt_update_once
    CURRENT_STEP="installing Rust from apt"
    run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends rustc cargo
  elif have rustup; then
    info "Updating the stable Rust toolchain with rustup"
    run rustup toolchain install stable --profile minimal
    run rustup default stable
  else
    info "apt has Rust ${cand:-none}, too old: installing with rustup (official installer, minimal profile)"
    TMP="${TMP:-$(mktemp -d)}"
    download "https://sh.rustup.rs" "$TMP/rustup-init.sh"
    run sh "$TMP/rustup-init.sh" -y --profile minimal --default-toolchain stable --no-modify-path
    [ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env" || true
    PATH_HINT=1
  fi
  hash -r
  if [ "$DRY" != 1 ]; then rust_ok || die "Rust was installed but 'rustc'/'cargo' >= $MIN_RUST is still not usable (is ~/.cargo/bin on your PATH?)"; ok "$(rustc --version)"; fi
}

# ---- 4. project (optional) --------------------------------------------------------------------------------------------------
setup_project() {
  CURRENT_STEP="project setup"
  # Project files must belong to you. A project step run through sudo leaves a root-owned node_modules/.venv that later plain
  # `npm ci` / `make setup` / build-deb.sh cannot remove or update (EACCES), so refuse that and diagnose it if it already happened.
  if [ "$(id -u)" -eq 0 ] && [ "$DRY" != 1 ]; then
    die "do not run the project step as root: it would create root-owned files in the repository.
Run ./setup.sh as your normal user (it uses sudo itself only for apt), or use: sudo ./setup.sh --tools-only"
  fi
  local d owned
  for d in "$ROOT/frontend/node_modules" "$ROOT/backend/.venv" "$ROOT/build"; do
    [ -e "$d" ] || continue
    owned="$(find "$d" -maxdepth 3 -not -user "$(id -un)" -print -quit 2>/dev/null || true)"
    [ -z "$owned" ] || die "${d#"$ROOT"/} contains files owned by another user (for example ${owned#"$ROOT"/}), probably from an earlier run with sudo.
Fix it once with:  sudo chown -R $(id -un):$(id -gn) \"${d}\"
or remove it:      sudo rm -rf \"${d}\"   and run ./setup.sh again."
  done
  info "Setting up the project in $ROOT"
  [ -f "$ROOT/backend/requirements.txt" ] && [ -f "$ROOT/frontend/package.json" ] || die "$ROOT does not look like the Zeus repository (backend/requirements.txt or frontend/package.json missing)"
  CURRENT_STEP="backend virtualenv"
  if [ ! -x "$ROOT/backend/.venv/bin/python" ]; then
    [ -e "$ROOT/backend/.venv" ] && { warn "backend/.venv exists but is broken: recreating it"; run rm -rf "$ROOT/backend/.venv"; }
    run python3 -m venv "$ROOT/backend/.venv" || die "could not create backend/.venv (is python3-venv installed?)"
  fi
  run "$ROOT/backend/.venv/bin/pip" install -q --disable-pip-version-check -r "$ROOT/backend/requirements.txt" -r "$ROOT/backend/requirements-dev.txt"
  ok "backend packages installed in backend/.venv"
  CURRENT_STEP="frontend packages (npm ci)"
  (cd "$ROOT/frontend" && run npm ci --no-audit --no-fund)
  ok "frontend packages installed"
  CURRENT_STEP="Playwright Chromium (end-to-end tests)"
  run "$ROOT/backend/.venv/bin/playwright" install chromium
  if [ -n "$SUDO" ]; then need_sudo; fi
  run $SUDO "$ROOT/backend/.venv/bin/playwright" install-deps chromium
  ok "Chromium for the end-to-end tests installed"
}

# ---- runtime engines (informational only) ----------------------------------------------------------------------------------
# Building, testing and packaging never need Ollama (the tests use a fake one). It is what the installed app talks to, and the app
# detects it itself and shows an install guide. This only tells you; it never changes the exit code.
runtime_note() {
  have ollama || warn "Ollama not found (optional, only to RUN models): install from https://ollama.com/download, then 'ollama serve'. Zeus-Agent also shows this guide itself."
  return 0
}

# ---- run --------------------------------------------------------------------------------------------------------------------
PATH_HINT=0
[ "$DRY" = 1 ] && info "Dry run: nothing will be changed"
install_system_packages
install_node
install_rust
[ "$WITH_PROJECT" = 1 ] && setup_project

CURRENT_STEP="final check"
echo
if [ "$DRY" = 1 ]; then info "Dry run finished."; exit 0; fi
if report; then
  info "Ready. Next:  make test   |   make e2e   |   make deb"
  runtime_note
  [ "$WITH_PROJECT" = 1 ] || echo "  (project not set up: run ./setup.sh, or 'make setup', to create backend/.venv and install the npm packages)"
  if [ "$PATH_HINT" = 1 ]; then
    warn "Open a new terminal, or run:  export PATH=\"\$HOME/.cargo/bin:\$HOME/.local/bin:\$PATH\"  (to find the tools just installed in your home)"
  fi
  exit 0
fi
die "setup finished but some requirements are still missing (see above)"
