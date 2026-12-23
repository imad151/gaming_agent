"""Game interface. A game advances one tick at a time at a fixed fps and never waits for the agent."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import numpy as np

from ggalab.core import Action, GameInfo


class Game(ABC):
    name: str = "base"
    brief: str = ""
    fps: int = 30
    width: int = 128
    height: int = 128

    def info(self) -> GameInfo:
        return GameInfo(self.name, self.brief, self.fps, self.width, self.height)

    @abstractmethod
    def reset(self, seed: int) -> np.ndarray:
        """Start a new episode, return the first frame (H, W, 3) uint8."""

    @abstractmethod
    def tick(self, action: Optional[Action]) -> np.ndarray:
        """Apply `action` (or nothing) and advance the game by exactly one frame."""

    @property
    @abstractmethod
    def raw_score(self) -> float:
        """Current raw score, read from the game state."""

    # Score bounds used for normalisation. Toy games compute them by simulation
    # (see scripts/calibrate.py); the official games provide their own.
    def oracle_action(self) -> Optional[Action]:
        """A scripted near-optimal policy, used to estimate the optimal score. Optional."""
        return None

    def close(self) -> None:
        pass


class KeyboardMouseState:
    """Tracks held keys and the pointer like a browser would."""

    def __init__(self) -> None:
        self.held: set[str] = set()
        self.pressed_this_tick: set[str] = set()
        self.mouse = (0.5, 0.5)
        self.mouse_down = False
        self.clicked_at: Optional[tuple[float, float]] = None

    def begin_tick(self, a: Optional[Action]) -> None:
        self.pressed_this_tick.clear()
        self.clicked_at = None
        if a is None or a.kind == "wait":
            return
        if a.kind == "key_press":
            self.pressed_this_tick.add(a.key)
        elif a.kind == "key_down":
            self.held.add(a.key)
        elif a.kind == "key_up":
            self.held.discard(a.key)
        elif a.kind == "move":
            self.mouse = (a.x, a.y)
        elif a.kind == "click":
            self.mouse = (a.x, a.y)
            self.clicked_at = (a.x, a.y)
        elif a.kind == "mouse_down":
            self.mouse_down = True
            self.clicked_at = self.mouse
        elif a.kind == "mouse_up":
            self.mouse_down = False

    def active(self, key: str) -> bool:
        return key in self.held or key in self.pressed_this_tick
