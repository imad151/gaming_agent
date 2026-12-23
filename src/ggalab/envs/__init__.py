"""Game registry. Names look like 'toy/catch' or 'kaggle/<id>'. Globs like 'toy/*' work."""
from __future__ import annotations

import fnmatch
import json
from pathlib import Path

from ggalab.envs.base import Game
from ggalab.envs.toy_games import TOY_GAMES

ROOT = Path(__file__).resolve().parents[3]
BOUNDS_FILE = ROOT / "configs" / "score_bounds.json"


def all_game_names() -> list[str]:
    from ggalab.envs.kaggle_adapter import list_official_games
    return sorted(TOY_GAMES) + [f"kaggle/{g}" for g in list_official_games()]


def resolve(patterns: list[str]) -> list[str]:
    names = all_game_names()
    out: list[str] = []
    for p in patterns:
        hits = [n for n in names if fnmatch.fnmatch(n, p)]
        if not hits:
            raise KeyError(f"No game matches {p!r}. Known: {names}")
        out += [h for h in hits if h not in out]
    return out


def make(name: str) -> Game:
    if name in TOY_GAMES:
        return TOY_GAMES[name]()
    if name.startswith("kaggle/"):
        from ggalab.envs.kaggle_adapter import OfficialGame
        return OfficialGame(name.split("/", 1)[1])
    raise KeyError(name)


def score_bounds(name: str, seconds: float) -> tuple[float, float] | None:
    """(noop, optimal) raw scores for an episode of `seconds`, if calibrated."""
    if not BOUNDS_FILE.exists():
        return None
    data = json.loads(BOUNDS_FILE.read_text())
    entry = data.get(name, {}).get(str(int(seconds)))
    return (entry["noop"], entry["optimal"]) if entry else None
