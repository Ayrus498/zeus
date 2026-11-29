"""Runtime configuration (env-overridable)."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("ZEUS_DATA_DIR", Path.home() / ".local" / "share" / "zeus"))
# Chats that have no project folder yet live in this app-owned folder; it is never shown as a project.
SCRATCH_DIR = Path(os.environ.get("ZEUS_SCRATCH_DIR", DATA_DIR / "no-folder"))
# The first time such a chat needs files, they are saved in its own folder under here, `<WORKSPACE_DIR>/chat-<id>/src` (see api/routes/live.py), and the chat says where.
# The user can move the chat to a folder of their own with the folder button under the prompt box.
WORKSPACE_DIR = Path(os.environ.get("ZEUS_WORKSPACE_DIR", DATA_DIR / "workspace"))


def chat_workspace(session_id: int) -> Path:
    """Where the files of a chat with no folder are saved."""
    return WORKSPACE_DIR / f"chat-{session_id}" / "src"
DB_PATH = Path(os.environ.get("ZEUS_DB", DATA_DIR / "zeus.db"))
DEFAULT_OLLAMA = os.environ.get("ZEUS_OLLAMA_URL", "http://localhost:11434")
HOST = os.environ.get("ZEUS_HOST", "127.0.0.1")
PORT = int(os.environ.get("ZEUS_PORT", "8765"))
MAX_AGENT_STEPS = int(os.environ.get("ZEUS_MAX_STEPS", "40"))
COMMAND_TIMEOUT = int(os.environ.get("ZEUS_CMD_TIMEOUT", "120"))
MAX_FILE_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 20_000

VERSION = "0.2.1"
FOUNDER = "Ayrus498"
GITHUB_URL = "https://github.com/Ayrus498/zeus"
WEBSITE_URL = "https://zeus-agent.web.app/"
LICENSE_NAME = "MIT"
