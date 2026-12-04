"""The sandbox for the commands the Orchestrator runs (tests, builds, Launch, `execute_code` scripts): bubblewrap (`bwrap`) on Linux.

Inside: the project folder (read-write, its `.git` read-only, its `.zeus` hidden), the system and the toolchains it uses (read-only), a fresh /tmp and a HOME inside it. Not inside: the owner's home folder,
`~/.zeus`, other projects, secrets in the environment (only an allow-list of variables is passed). No network: `--unshare-net`. The two ways through are made on purpose and are narrow:
a dependency install (`pip install`, `npm install`, ...) may reach the package registries only, through an allow-listing proxy on a unix socket; Launch publishes the one port of a web server
back to the owner's browser. It fails closed: when the sandbox cannot start, the command does not run and the reason says how to fix it. The permission engine is unchanged and comes first.

The owner can set the sandbox to `off` (Settings: `sandbox`, or ZEUS_SANDBOX=off): then the old gated runner is used. Nothing else turns it off. Linux only; Windows and macOS need other backends."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .sandbox_net import REGISTRIES

FORWARDER = Path(__file__).with_name("sandbox_forward.py")
SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc", "/opt")
SANDBOX_HOME = "/tmp/home"
PROXY = "http://127.0.0.1:3128"
INSTALL_HINT = ("Install bubblewrap (Debian/Ubuntu: `sudo apt install bubblewrap`), then run the stage again. If you really want to run commands without a sandbox, set Sandbox to off in Settings "
                "(or start Zeus-Agent with ZEUS_SANDBOX=off): that is your decision, and nothing falls back to it by itself.")
USERNS_HINT = ("bubblewrap is installed but cannot make a sandbox on this computer. The usual cause is that unprivileged user namespaces are switched off (Ubuntu 24.04 and later restrict them with AppArmor: "
               "`sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`, or install an AppArmor profile for /usr/bin/bwrap; other systems: `sudo sysctl -w kernel.unprivileged_userns_clone=1`). "
               "That is a change to your system that needs your approval and root, so Zeus-Agent does not make it.")
DENIED = re.compile(r"Read-only file system|Network is unreachable|Temporary failure in name resolution|Name or service not known|Could not resolve host|Connection refused|Connection reset|"
                    r"Operation not permitted|Permission denied|403 Forbidden|Proxy Authentication|ProxyError|(?:No such file or directory|not found)[^\n]{0,40}(?:/home/|\.ssh|\.aws|\.config|\.gnupg)|"
                    r"(?:/home/|~/)[^\s'\"]*(?:\.ssh|\.aws|\.gnupg|\.config|\.netrc)", re.I)


class SandboxError(Exception):
    """The sandbox cannot start (or was asked for something it cannot do): the command is not run."""


def system_mounts() -> list[str]:
    """The read-only system a command needs to run at all: /usr, /etc, /opt, and /bin, /lib... as the links or folders they are on this computer."""
    a: list[str] = []
    for d in ("/usr", "/etc", "/opt"):
        if os.path.isdir(d):
            a += ["--ro-bind", d, d]
    for d in ("/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32"):
        if os.path.islink(d):
            a += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            a += ["--ro-bind", d, d]
    return a


def backend_from(setting: str | None) -> str:
    """"bwrap" (the default) or "off": ZEUS_SANDBOX wins over the stored setting; anything unknown means bwrap."""
    v = (os.environ.get("ZEUS_SANDBOX") or setting or "bwrap").strip().lower()
    return "off" if v in ("off", "none", "0", "false", "no") else "bwrap"


@dataclass
class Plan:
    """One command ready to start: the argv for bwrap, its (empty) environment, the folder of the unix sockets, and what was decided (for the run log)."""
    argv: list[str]
    env: dict[str, str]
    network: str
    info: dict
    dir: Path | None = None
    registries: tuple[str, ...] = ()
    ports: tuple[int, ...] = ()
    publish_port: int | None = None
    pass_fds: tuple[int, ...] = ()

    def cleanup(self) -> None:
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)


@dataclass
class Sandbox:
    project: str
    backend: str = "bwrap"
    memory_mb: int = 6144
    max_procs: int = 512
    extra_hosts: tuple[str, ...] = ()                         # hosts a dependency install may reach besides the registries (the owner's own mirror)
    extra_ports: tuple[int, ...] = ()                         # ports besides 443 and 80 for those hosts
    extra_env: dict = field(default_factory=dict)             # project-specific values from the spec (PORT, ...)
    _ready: tuple[bool, str, float] | None = field(default=None, repr=False)

    # ---- is it usable
    def ready(self) -> tuple[bool, str]:
        """(True, "") when a sandbox can be made; else (False, why and how to fix it). Checked by really starting one, and remembered for a minute."""
        if self._ready and time.monotonic() - self._ready[2] < 60:
            return self._ready[0], self._ready[1]
        if not shutil.which("bwrap"):
            res = (False, "The sandbox cannot start: bubblewrap (bwrap) is not installed. " + INSTALL_HINT)
        else:
            try:
                p = subprocess.run(["bwrap", *system_mounts(), "--proc", "/proc", "--dev", "/dev", "--unshare-net", "--unshare-pid", "--die-with-parent", "true"],
                                   capture_output=True, text=True, timeout=15)
                res = (True, "") if p.returncode == 0 else (False, f"The sandbox cannot start: {(p.stderr or p.stdout).strip()[-300:]}. {USERNS_HINT}")
            except (OSError, subprocess.TimeoutExpired) as e:
                res = (False, f"The sandbox cannot start: {e}. {USERNS_HINT}")
        self._ready = (res[0], res[1], time.monotonic())
        return res

    @property
    def active(self) -> bool:
        return self.backend == "bwrap"

    # ---- what is visible
    def toolchain_roots(self) -> list[Path]:
        """Folders outside the system directories that the project's tools live in (a uv or pyenv Python, nvm's node, a Go or Rust install): bound read-only so the project's own tools work."""
        proj = Path(self.project).resolve()
        found: dict[str, Path] = {}

        def add(exe: str | Path | None) -> None:
            if not exe:
                return
            try:
                real = Path(exe).resolve()
            except OSError:
                return
            if str(real).startswith(SYSTEM_DIRS) or real.is_relative_to(proj):
                return
            root = real.parent.parent if real.parent.name == "bin" else real.parent
            if root != Path("/") and root.is_dir():
                found[str(root)] = root
        for venv in (".venv", "venv"):
            add(proj / venv / "bin" / "python")
        for tool in ("python3", "node", "npm", "go", "cargo", "rustc", "java", "ruby", "php", "dotnet"):
            add(shutil.which(tool))
        for extra in (*[p for p in os.environ.get("ZEUS_SANDBOX_RO", "").split(os.pathsep) if p],                  # folders the owner chose to show read-only (a toolchain in an unusual place)
                      os.environ.get("RUSTUP_HOME"), Path.home() / ".rustup", os.environ.get("GOROOT")):
            if extra and Path(extra).is_dir() and not str(Path(extra).resolve()).startswith(SYSTEM_DIRS):
                found[str(extra)] = Path(extra)
        return [p for p in found.values() if not proj.is_relative_to(p) and p != Path.home()]

    def _path(self, roots: list[Path], shim: str | None) -> str:
        proj = Path(self.project).resolve()
        parts = [str(proj / ".venv" / "bin"), str(proj / "venv" / "bin"), str(proj / "node_modules" / ".bin"), *[str(r / "bin") for r in roots], "/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]
        if shim:
            parts.append(shim)                                                       # `python` for the models that write it: appended, never shadowing a real one
        return os.pathsep.join(parts)

    # ---- one command
    def plan(self, command: str | None = None, *, argv: list[str] | None = None, network: str = "off", tty: bool = False, x11: bool = False, publish_port: int | None = None,
             extra_env: dict | None = None, ro_files: dict[str, str] | None = None, ro_dirs: list[str] | None = None, pass_fds: tuple[int, ...] = (), login: bool = False) -> Plan:
        """The bwrap command line for `command` (a shell line) or `argv`. network: "off", "registries" (a dependency install: package registries only) or "publish" (Launch: the one port of a server is
        published to the host). Raises SandboxError when the sandbox cannot start."""
        ok, why = self.ready()
        if not ok:
            raise SandboxError(why)
        proj = str(Path(self.project).resolve())
        roots = self.toolchain_roots()
        sockdir = Path(tempfile.mkdtemp(prefix="zeus-sbx-")) if network in ("registries", "publish") else None
        if sockdir:
            (sockdir / "pub").mkdir()
            os.chmod(sockdir, 0o700)
            os.chmod(sockdir / "pub", 0o777)
        a = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try", "--unshare-net"]
        if not tty:
            a.append("--new-session")                                                 # no way back to the owner's terminal (a terminal program needs its tty, so it keeps it)
        a += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", SANDBOX_HOME]
        a += system_mounts()
        for r in roots:
            a += ["--ro-bind", str(r), str(r)]
        a += ["--bind", proj, proj]
        if (Path(proj) / ".git").is_dir():
            a += ["--ro-bind", f"{proj}/.git", f"{proj}/.git"]                         # the history is not for a test run to rewrite
        if (Path(proj) / ".zeus").is_dir():
            a += ["--tmpfs", f"{proj}/.zeus"]                                          # Zeus-Agent's own data (state, logs, locks, worktrees) is not visible
        shim = shutil.which("python") is None and shutil.which("python3")
        if shim:
            a += ["--dir", "/tmp/shims", "--symlink", str(Path(shim).resolve()), "/tmp/shims/python"]
        env = {"PATH": self._path(roots, "/tmp/shims" if shim else None), "HOME": SANDBOX_HOME, "TMPDIR": "/tmp", "LANG": os.environ.get("LANG", "C.UTF-8"), "TERM": os.environ.get("TERM", "dumb") if tty else "dumb",
               "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "ZEUS_SANDBOX": "1"}
        if (Path(proj) / ".venv").is_dir():
            env["VIRTUAL_ENV"] = f"{proj}/.venv"
        if x11 and os.environ.get("DISPLAY"):                                        # a window program needs the owner's display
            for p in ("/tmp/.X11-unix",):
                if os.path.isdir(p):
                    a += ["--bind", p, p]
            env["DISPLAY"] = os.environ["DISPLAY"]
            xa = os.environ.get("XAUTHORITY") or str(Path.home() / ".Xauthority")
            if os.path.isfile(xa):
                a += ["--ro-bind", xa, "/tmp/.Xauthority"]
                env["XAUTHORITY"] = "/tmp/.Xauthority"
        for src, dst in (ro_files or {}).items():
            a += ["--ro-bind", src, dst]
        for d in ro_dirs or []:
            if os.path.isdir(d) and not str(Path(d).resolve()).startswith(SYSTEM_DIRS) and not Path(d).resolve().is_relative_to(proj):
                a += ["--ro-bind", d, d]
        prelude = [f"ulimit -c 0; ulimit -v {self.memory_mb * 1024} 2>/dev/null", f"ulimit -u {self._nproc_limit()} 2>/dev/null"]
        hosts: tuple[str, ...] = ()
        if network == "registries":
            hosts = (*REGISTRIES, *self.extra_hosts)
            a += ["--bind", str(sockdir), "/run/zeus", "--ro-bind", str(FORWARDER), "/run/zeus-fwd.py"]
            env.update({k: PROXY for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY")})
            env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1"
            prelude += ["/usr/bin/python3 /run/zeus-fwd.py proxy &", 'for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do (exec 3<>/dev/tcp/127.0.0.1/3128) 2>/dev/null && break; sleep 0.1; done']
        elif network == "publish" and publish_port:
            a += ["--bind", str(sockdir), "/run/zeus", "--ro-bind", str(FORWARDER), "/run/zeus-fwd.py"]
            prelude += [f"/usr/bin/python3 /run/zeus-fwd.py publish {int(publish_port)} &"]
            env["PORT"] = str(publish_port)
        env.update({k: str(v) for k, v in {**self.extra_env, **(extra_env or {})}.items() if re.fullmatch(r"[A-Z][A-Z0-9_]{0,40}", k) and k not in ("PATH", "HOME")})
        for k, v in env.items():
            a += ["--setenv", k, v]
        a += ["--remount-ro", "/", "--chdir", proj]                               # (the root is read-only: a write to ../x fails; /tmp, the project and the sockets are their own mounts)
        inner = ["bash", "-lc" if login else "-c", command] if command is not None else list(argv or [])
        script = "\n".join(prelude) + '\nexec "$@"'
        full = ["bwrap", "--clearenv", *a[1:], "--", "bash", "-c", script, "zeus-sandbox", *inner]
        info = {"backend": "bwrap", "network": network, "command": (command if command is not None else " ".join(argv or []))[:300], "memory_mb": self.memory_mb}
        return Plan(argv=full, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, network=network, info=info, dir=sockdir, registries=hosts, ports=(443, 80, *self.extra_ports), publish_port=publish_port, pass_fds=pass_fds)

    def _nproc_limit(self) -> int:
        """RLIMIT_NPROC counts every process of the owner, so the limit is what runs now plus the room a command gets."""
        try:
            running = sum(1 for p in os.listdir("/proc") if p.isdigit())
        except OSError:
            running = 400
        return running + self.max_procs

    def shell_line(self, plan: Plan) -> str:
        """The plan as one shell line (for a terminal window)."""
        return shlex.join(plan.argv)


def findings(output: str, exit_code: int | None, plan_info: dict, proxy_denied: list[str] | None = None) -> list[str]:
    """What the sandbox denied, for the run log: a failed command whose output shows a refused path or network, and every host the proxy turned away. A denied access is a finding, never silent."""
    out: list[str] = [f"the registry proxy refused {h}" for h in dict.fromkeys(proxy_denied or [])]
    if exit_code not in (0, None):
        home = str(Path.home())
        for line in (output or "").splitlines():
            if DENIED.search(line) or (home in line and re.search(r"No such file or directory|Not a directory|cannot (?:open|access|stat|read)", line, re.I)):
                out.append(f"the sandbox (network {plan_info.get('network', 'off')}) probably denied it: {line.strip()[:200]}")
                break
    return out
