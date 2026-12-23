"""Random baseline on the official action space: starts the game like the template, then
mixes key taps and holds, clicks and pointer moves. A lower bound any real agent must beat."""
from __future__ import annotations

import random

from gga.protocol import Action

KEYS = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space", "Enter",
        "w", "a", "s", "d", "q", "e", "r"]
OPENING = ("Space", "Enter", "click")


class Agent:
    def __init__(self, seed: int = 0) -> None:
        self.rng = random.Random(seed)
        self.last_elapsed = float("inf")
        self.turn = 0

    def step(self, obs, tools):
        if obs.elapsed_s < self.last_elapsed or (obs.elapsed_s == self.last_elapsed and not obs.last_action):
            self.turn = 0                                  # a new game
        self.last_elapsed = obs.elapsed_s
        self.turn += 1
        w, h = obs.info["width"], obs.info["height"]
        if self.turn <= len(OPENING):
            o = OPENING[self.turn - 1]
            return (Action("click", {"x": w // 2, "y": h // 2}) if o == "click"
                    else Action("press_key", {"key": o}))
        r = self.rng.random()
        if r < 0.45:
            return Action("press_key", {"key": self.rng.choice(KEYS), "hold_ms": self.rng.choice([100, 300, 600])})
        if r < 0.70:
            return Action("click", {"x": self.rng.randrange(w), "y": self.rng.randrange(h)})
        if r < 0.85:
            return Action("move", {"x": self.rng.randrange(w), "y": self.rng.randrange(h)})
        return Action("hold_keys", {"keys": self.rng.sample(KEYS[:4], 2), "duration_ms": 400})
