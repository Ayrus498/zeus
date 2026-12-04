"""The code of the project is in src/ (the Orchestrator's convention); the hidden tests import it from there."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
