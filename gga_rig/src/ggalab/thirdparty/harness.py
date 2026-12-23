"""Builds a run-local copy of the official harness that knows the competition games AND our
browser games, without touching data/raw/competition:

  build/harness/<run>/
    gga/            copy of the official package + our readers + http patch
    games.json      official games + third-party browser games (split "thirdparty")
    assets/         links to the official game folders + assets/thirdparty/<id> -> third_party/games/<id>

Third-party games are not "published" by default: like the 28 hidden competition games, the
agent gets only the description and controls, not the game id/title/genre.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from ggalab.envs import ROOT
from ggalab.thirdparty.registry import load_registry

COMP_DIR = Path(os.environ.get("GGA_COMP_DIR", ROOT / "data" / "raw" / "competition"))
BUILD_DIR = ROOT / "build" / "harness"
SPLIT = "thirdparty"

READERS_INIT = '''"""Readers: our reconstructions for the practice games + third-party registry readers."""
READERS: dict = {}
try:
    from ggalab.local_readers import build_readers
    READERS.update(build_readers())
except ImportError:
    pass
try:
    from ggalab.thirdparty.readers import build_thirdparty_readers
    READERS.update(build_thirdparty_readers())
except ImportError:
    pass
'''
PAUSE = '''def without_pause(reader):
    return reader


def pause_input_script(game_id):
    return None
'''
BROWSER_PATCH = '''

# --- ggalab: headers for third-party builds (see ggalab/thirdparty/http_patch.py) ---
from ggalab.thirdparty.http_patch import patch_handler as _ggalab_patch
_ggalab_patch(_AssetHandler)
'''


def _link(target: Path, link: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except OSError:                       # no symlink permission (Windows): copy instead
        (shutil.copytree if target.is_dir() else shutil.copy2)(target, link)


def build(name: str, select: list[str] | None = None, published: bool = False) -> Path:
    """select: game ids (official or third-party) to put in split 'selected', so one runner
    call plays exactly those games with one Agent, as Kaggle does."""
    if not (COMP_DIR / "gga" / "protocol.py").exists():
        raise FileNotFoundError(f"competition data not found at {COMP_DIR} (scripts/download_data.ps1)")
    out = BUILD_DIR / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    shutil.copytree(COMP_DIR / "gga", out / "gga", ignore=shutil.ignore_patterns("__pycache__"))
    (out / "gga" / "readers" / "__init__.py").write_text(READERS_INIT)
    (out / "gga" / "readers" / "pause.py").write_text(PAUSE)
    with open(out / "gga" / "browser.py", "a") as f:
        f.write(BROWSER_PATCH)
    for extra in ("assets.sha256", "dataset_provenance.json"):
        if (COMP_DIR / extra).exists():
            shutil.copy2(COMP_DIR / extra, out / extra)

    (out / "assets").mkdir()
    for p in (COMP_DIR / "assets").iterdir():
        _link(p.resolve(), out / "assets" / p.name)

    games = json.loads((COMP_DIR / "games.json").read_text())
    tp_assets = out / "assets" / "thirdparty"
    for g in load_registry().values():
        if g.kind != "browser":
            continue
        tp_assets.mkdir(exist_ok=True)
        _link(g.folder.resolve(), tp_assets / g.id)
        row = {"title": g.title, "genre": g.genre, "description": g.description,
               "controls": g.controls or None, "split": SPLIT, "published": published,
               "entry": f"thirdparty/{g.id}/{g.entry}", "viewport": list(g.viewport),
               "minutes": g.minutes}
        sc = {"metric": "score", "direction": "maximize", **(g.scoring or {})}
        if "reference" not in sc:      # the harness needs one to normalise; report raw only
            sc.update(reference=1e12, provisional=True,
                      reference_basis="no reference in third_party/games.json: only the raw score is meaningful")
        row["scoring"] = sc
        games["games"][g.id] = {k: v for k, v in row.items() if v is not None}
    for gid in select or []:
        if gid not in games["games"]:
            raise KeyError(f"unknown browser game {gid!r}")
        games["games"][gid]["split"] = "selected"
    (out / "games.json").write_text(json.dumps(games, indent=2))
    return out
