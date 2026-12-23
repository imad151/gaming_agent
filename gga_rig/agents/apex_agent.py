"""Submission entry point: `class Agent` of the APEX agent (src/apex, or apex/ next to this file)."""
import sys
from pathlib import Path

for p in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1] / "src"):
    if (p / "apex").is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from apex.agent import Agent  # noqa: E402,F401
