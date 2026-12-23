"""Project paths. ROOT is the standalone rig directory (override with GGA_RIG_ROOT)."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("GGA_RIG_ROOT", Path(__file__).resolve().parents[3]))
