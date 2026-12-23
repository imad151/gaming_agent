"""Agent interface. One agent object plays every game in a run, so memory carries over
between games, as in the competition.

`act` may return:
  * an int: an index into the action space
  * an `Action`
  * a 1-D numpy array of probabilities over the action space (the harness samples one)
"""
from __future__ import annotations

from typing import Union

import numpy as np

from ggalab.core import Action, ActionSpace, GameInfo, Observation

ActOut = Union[int, Action, np.ndarray]


class Agent:
    name = "base"

    def setup(self, action_space: ActionSpace, seed: int = 0) -> None:
        """Called once per run, before the first game."""
        self.action_space = action_space
        self.rng = np.random.default_rng(seed)

    def begin_game(self, info: GameInfo) -> None:
        """Called when a new game starts. info.brief holds the text description."""

    def act(self, obs: Observation) -> ActOut:
        raise NotImplementedError

    def end_game(self, raw_score: float, normalized: float | None) -> None:
        """Called after a game ends (memory may be kept for the next game)."""
