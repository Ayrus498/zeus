"""Operating-system actions on a file or folder the user chose: show it in the file manager, open it with the default or another application, move it to the trash.
Only called for an explicit click in the app (the routes check that the request comes from the app itself)."""
from __future__ import annotations

import mimetypes
import os
import re
import shutil
import subprocess
from pathlib import Path

APP_DIRS = (Path.home() / ".local/share/applications", Path("/usr/local/share/applications"), Path("/usr/share/applications"),
            Path("/var/lib/flatpak/exports/share/applications"), Path.home() / ".local/share/flatpak/exports/share/applications")
DESKTOP_ID = re.compile(r"^[\w.+-]{1,120}\.desktop$")


def _spawn(cmd: list[str]) -> None:
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)


def _opener() -> list[str]:
    if shutil.which("xdg-open"):
        return ["xdg-open"]
    if shutil.which("gio"):
        return ["gio", "open"]
    raise RuntimeError("no opener found (install xdg-utils)")


def open_default(path: Path) -> None:
    """Open with the application the system uses for this kind of file (a folder opens in the file manager)."""
    _spawn([*_opener(), str(path)])


def open_obsidian(uri: str) -> None:
    """Hand an obsidian:// address to the system, which opens Obsidian (when it is installed and registered for the scheme). No other scheme is opened."""
    if not uri.startswith("obsidian://open?path="):
        raise ValueError("only obsidian:// addresses can be opened here")
    _spawn([*_opener(), uri])


def reveal(path: Path) -> None:
    """Show the item in the file manager: selected when the file manager supports it (D-Bus FileManager1), otherwise its folder is opened."""
    path = path.resolve()
    if path.is_file() and shutil.which("dbus-send"):
        uri = "file://" + str(path).replace("%", "%25").replace(" ", "%20")
        try:
            r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1", "--type=method_call", "/org/freedesktop/FileManager1",
                                "org.freedesktop.FileManager1.ShowItems", f"array:string:{uri}", "string:"], capture_output=True, timeout=3)
            if r.returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            pass
    open_default(path if path.is_dir() else path.parent)


def mime_of(path: Path) -> str:
    if path.is_dir():
        return "inode/directory"
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _desktop_name(desktop_id: str) -> tuple[str, bool]:
    """(display name, runnable) of an application from its .desktop file; hidden entries and those that are not applications are not runnable."""
    for d in APP_DIRS:
        f = d / desktop_id
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        entry = text.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
        name = next((l[5:].strip() for l in entry.splitlines() if l.startswith("Name=")), desktop_id[:-8])
        hidden = any(l.strip() in ("NoDisplay=true", "Hidden=true") for l in entry.splitlines())
        return name, not hidden and "Type=Application" in entry
    return desktop_id[:-8], False


def apps_for(path: Path) -> list[dict]:
    """Applications that can open this file: [{"id": "firefox.desktop", "name": "Firefox"}]. Needs `gio` (GLib); an empty list when it is not installed."""
    if not shutil.which("gio"):
        return []
    try:
        out = subprocess.run(["gio", "mime", mime_of(path)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    seen, apps = set(), []
    for line in out.splitlines():
        did = line.strip()
        if DESKTOP_ID.match(did) and did not in seen:
            seen.add(did)
            name, ok = _desktop_name(did)
            if ok:
                apps.append({"id": did, "name": name})
    return apps


def open_with(path: Path, desktop_id: str) -> None:
    """Open with one of the applications `apps_for` lists (anything else is refused: no free-form commands)."""
    if desktop_id not in {a["id"] for a in apps_for(path)}:
        raise ValueError("that application is not available for this file")
    if shutil.which("gtk-launch"):
        _spawn(["gtk-launch", desktop_id, str(path)])
    else:
        found = next((d / desktop_id for d in APP_DIRS if (d / desktop_id).exists()), None)
        if not found:
            raise RuntimeError("application not found")
        _spawn(["gio", "launch", str(found), str(path)])


def trash(path: Path) -> bool:
    """Move to the trash (True); when the system has no trash tool the item is removed for good (False)."""
    if shutil.which("gio"):
        r = subprocess.run(["gio", "trash", str(path)], capture_output=True, timeout=30)
        if r.returncode == 0:
            return True
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        os.unlink(path)
    return False


TERMINALS = ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "mate-terminal", "tilix", "kitty", "alacritty", "xterm")


def terminal_command(cwd: str, command: str, which=shutil.which, preferred: str | None = None) -> list[str] | None:
    """The command line that opens a terminal window in `cwd` and runs `command` in it, the window staying open afterwards so the output can be read. None when no terminal is installed."""
    script = f"cd {_quote(cwd)} && {command}; echo; read -r -p 'Finished. Press Enter to close this window. ' _"
    for name in ([preferred] if preferred else []) + list(TERMINALS):
        exe = name and which(name)
        if not exe:
            continue
        base = os.path.basename(exe)
        if base == "gnome-terminal":
            return [exe, "--", "bash", "-lc", script]
        if base in ("konsole", "kitty", "alacritty", "xterm", "tilix", "x-terminal-emulator"):
            return [exe, "-e", "bash", "-lc", script]
        if base in ("xfce4-terminal", "mate-terminal"):
            return [exe, "-x", "bash", "-lc", script]
        return [exe, "-e", "bash", "-lc", script]
    return None


def _quote(s: str) -> str:
    import shlex
    return shlex.quote(s)


def open_terminal(cwd: str, command: str) -> str:
    """Run `command` in a new terminal window in `cwd`. Returns the terminal's name; RuntimeError when there is none."""
    cmd = terminal_command(cwd, command, preferred=os.environ.get("TERMINAL"))
    if not cmd:
        raise RuntimeError("no terminal program was found (install gnome-terminal, konsole, xfce4-terminal or xterm), or run the command yourself: " + command)
    _spawn(cmd)
    return os.path.basename(cmd[0])
