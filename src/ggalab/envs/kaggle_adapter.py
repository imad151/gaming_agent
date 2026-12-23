"""Adapter for the official Kaggle harness and practice games.

STATUS: placeholder. The official harness ships with the competition data, which needs a
Kaggle login (see scripts/download_data.ps1). Once it is in data/raw/, read its
README/starter notebook and implement `OfficialGame` so it satisfies `ggalab.envs.base.Game`:

  * reset(seed) -> first frame (H, W, 3) uint8
  * tick(action) -> next frame, with the game advancing in real time
  * raw_score    -> score read from the game state
  * the brief    -> the game's text description (goal + keys)

If the official harness is wall-clock driven (a browser that keeps running), wrap it so
`tick` maps onto "send input, grab latest frame", and run the evaluator in --mode wallclock.
Score bounds for normalisation (noop / optimal) should come from the official metadata;
put them in configs/score_bounds.json under the game's name.
"""
from __future__ import annotations

from ggalab.envs.base import Game


class OfficialGame(Game):  # pragma: no cover - filled in once the harness is available
    def __init__(self, game_id: str, data_dir: str = "data/raw"):
        raise NotImplementedError(
            "Official harness not wired up yet. Download the competition data "
            "(scripts/download_data.ps1) and implement ggalab.envs.kaggle_adapter.OfficialGame."
        )


def list_official_games(data_dir: str = "data/raw") -> list[str]:
    return []
