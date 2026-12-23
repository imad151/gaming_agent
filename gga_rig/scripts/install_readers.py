"""Hooks our local score readers (ggalab.local_readers) into the downloaded harness.
Idempotent; rerun after re-downloading the competition data.

  python scripts/install_readers.py [path/to/competition]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
comp = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "raw" / "competition"
readers = comp / "gga" / "readers"

INIT = '''"""Score readers. The official ones are withheld from the participant dataset; locally we
load our reconstructions from ggalab.local_readers (installed by scripts/install_readers.py)."""

READERS: dict = {}
try:
    from ggalab.local_readers import build_readers
    READERS = build_readers()
except ImportError:      # ggalab not installed: unscored, as shipped
    pass
'''

PAUSE = '''"""Stand-in for the withheld per-game pause policy (gga/browser.py imports it for games with a
reader). Locally: no pause handling."""


def without_pause(reader):
    return reader


def pause_input_script(game_id):
    return None
'''

(readers / "__init__.py").write_text(INIT)
(readers / "pause.py").write_text(PAUSE)
print(f"installed local readers into {readers}")
