"""Core types shared by games, agents and the evaluation harness.

What the public sources confirm about the competition (generalistgaming.org, Kaggle):
  * 32 real-time browser games, 10+ genres; 4 public practice games, 28 hidden.
  * Agents see raw frames plus a short text brief (goal + keys).
  * Actions are keyboard + mouse (arrow keys, Space, click, pointer moves).
  * Games never pause: a slow agent simply misses frames.
  * Each game is played for 10 minutes; its score is normalized to
    0 (doing nothing) .. 1 (optimal 10-minute score), capped at 1.
  * The final score is the mean over all games; agent memory carries over between games.

Everything here mirrors that contract so agents written against it can be moved onto the
official harness through `ggalab.envs.kaggle_adapter` once its API is known.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

# --------------------------------------------------------------------------- actions

KEYS_DEFAULT: tuple[str, ...] = (
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    "Space", "Enter", "Escape", "Shift",
    "w", "a", "s", "d", "z", "x", "c", "q", "e", "r", "f",
    "1", "2", "3", "4",
)


@dataclass(frozen=True)
class Action:
    """One input event.

    kind: "wait" | "key_press" | "key_down" | "key_up" | "click" | "move" | "mouse_down" | "mouse_up"
    key:  key name for key_* kinds
    x, y: pointer position in [0, 1] screen coordinates for click/move
    """
    kind: str
    key: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None

    def __str__(self) -> str:  # compact, for logs
        if self.kind.startswith("key"):
            return f"{self.kind}:{self.key}"
        if self.kind in ("click", "move"):
            return f"{self.kind}@{self.x:.2f},{self.y:.2f}"
        return self.kind


class ActionSpace:
    """A fixed, discrete set of actions, like the one the organisers describe
    ("keys, mouse buttons and wait, and clicks and pointer moves on a grid over the screen").
    """

    def __init__(self, keys: Sequence[str] = KEYS_DEFAULT, grid: int = 8,
                 hold_keys: bool = False, pointer_moves: bool = True):
        acts: list[Action] = [Action("wait")]
        for k in keys:
            acts.append(Action("key_press", key=k))
            if hold_keys:
                acts.append(Action("key_down", key=k))
                acts.append(Action("key_up", key=k))
        acts += [Action("mouse_down"), Action("mouse_up")]
        cells = [((i + 0.5) / grid, (j + 0.5) / grid) for j in range(grid) for i in range(grid)]
        acts += [Action("click", x=x, y=y) for x, y in cells]
        if pointer_moves:
            acts += [Action("move", x=x, y=y) for x, y in cells]
        self.actions: list[Action] = acts
        self.keys = tuple(keys)
        self.grid = grid

    def __len__(self) -> int:
        return len(self.actions)

    def __getitem__(self, i: int) -> Action:
        return self.actions[i]

    def index(self, action: Action) -> int:
        return self.actions.index(action)

    def sample(self, rng: np.random.Generator) -> int:
        return int(rng.integers(len(self.actions)))


# --------------------------------------------------------------------------- observations

@dataclass
class Observation:
    frame: np.ndarray                 # (H, W, 3) uint8, current screen
    prev_frame: Optional[np.ndarray]  # previous frame the agent saw (None on first step)
    t: float                          # game seconds elapsed
    frame_idx: int                    # game tick index
    brief: str                        # text description: goal + controls
    extra: dict = field(default_factory=dict)


@dataclass
class GameInfo:
    name: str
    brief: str
    fps: int
    width: int
    height: int
    extra: dict = field(default_factory=dict)


def normalize_score(raw: float, noop: float, optimal: float) -> float:
    """Competition normalisation: 0 = doing nothing, 1 = optimal score, capped to [0, 1]."""
    if optimal <= noop:
        return 0.0
    return float(np.clip((raw - noop) / (optimal - noop), 0.0, 1.0))
