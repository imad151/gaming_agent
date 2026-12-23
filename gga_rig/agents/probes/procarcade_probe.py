"""Probe for the ProcArcade registry games: starts the game the way its brief says, then plays a crude
genre-free mix. Only checks the harness link (start screen, input, score reader); it is not a player.
Buttons whose place the brief does not give are found as the most button-like flat rectangle."""
from __future__ import annotations

import io
import random
import re

import numpy as np
from PIL import Image

from gga.protocol import Action


def find_buttons(jpeg: bytes) -> list[tuple[int, int]]:
    """Centres of wide flat rectangles that stand out from their surroundings, largest first."""
    im = np.asarray(Image.open(io.BytesIO(jpeg)).convert("L"), np.int16)
    h, w = im.shape
    found = []
    for y in range(h // 3, h - 10, 8):
        row, x = im[y], 0
        while x < w - 60:
            e = x + 1
            while e < w and abs(int(row[e]) - int(row[x])) < 6:
                e += 1
            if 70 <= e - x <= w * 0.45:
                m = x + 6
                top = y
                while top > 0 and abs(int(im[top - 1, m]) - int(row[x])) < 6:
                    top -= 1
                bot = y
                while bot < h - 1 and abs(int(im[bot + 1, m]) - int(row[x])) < 6:
                    bot += 1
                if 25 <= bot - top <= 110 and 1.5 < (e - x) / (bot - top) < 6:
                    edge = abs(int(im[max(0, top - 5), m]) - int(row[x]))
                    if edge > 40:
                        found.append(((e - x) * (bot - top) * edge, ((x + e) // 2, (top + bot) // 2)))
            x = e
    return [c for _, c in sorted(found, reverse=True)]


class Agent:
    def __init__(self) -> None:
        self.last = float("inf")
        self.rng = random.Random(0)

    def step(self, obs, tools):
        if obs.elapsed_s < self.last:
            self.turn = 0
        self.last = obs.elapsed_s
        self.turn += 1
        text = obs.info["controls"] or ""
        w, h = obs.info["width"], obs.info["height"]
        start = text.split(". ")[0].lower()
        parts = start.split(", then ") if self.turn % 40 < 6 else [text.split("When a run ends,")[-1].lower()]
        if self.turn % 40 < 6 or self.turn % 10 == 0:          # start, and now and then the restart input
            p = parts[min(len(parts) - 1, (self.turn % 40) // 2)]
            if "button" in p or "colour" in p:
                spots = find_buttons(obs.image)
                if spots:
                    return Action("click", {"x": int(spots[0][0]), "y": int(spots[0][1])})
            elif "click" in p:
                return Action("click", {"x": w // 2, "y": h // 2})
            key = "Enter" if "enter" in p else "r" if "press r " in p + " " else "Space"
            return Action("press_key", {"key": key})
        m = re.search(r"use the keys ([^;]+);", text)
        keys = [k.strip() for k in m.group(1).split(",")] if m else []
        names = {"Left arrow": "ArrowLeft", "Right arrow": "ArrowRight", "Up arrow": "ArrowUp", "Down arrow": "ArrowDown"}
        keys = [names.get(k, k.lower()) for k in keys] or ["ArrowRight", "ArrowUp", "ArrowLeft", "ArrowDown", "d", "w", "a", "s", "Space"]
        x, y = self.rng.randrange(w // 5, w * 4 // 5), self.rng.randrange(h // 5, h * 4 // 5)
        if "mouse" in text.lower() or "tile" in text.lower() or "click" in text.lower():
            if self.rng.random() < 0.5:
                return Action("click", {"x": x, "y": y})
        return Action("press_key", {"key": self.rng.choice(keys), "hold_ms": 200})
