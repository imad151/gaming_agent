"""Stand-in games made of abstract tiles, so the whole train/eval/compare loop works before
the official practice games are downloaded. They follow the same rules as the real ones:
real time, pixels + brief in, keyboard/mouse out, score read from game state.

They are deliberately varied (keyboard-only, mouse-only, reactive, planning) so an agent
cannot overfit to one control scheme. Add more as you learn what the real genres look like.
"""
from __future__ import annotations

from collections import deque
from typing import Optional

import numpy as np

from ggalab.core import Action
from ggalab.envs.base import Game, KeyboardMouseState

PALETTE = np.array([
    [12, 12, 20],     # 0 background
    [230, 230, 240],  # 1 player
    [240, 80, 80],    # 2 hazard
    [90, 220, 120],   # 3 reward
    [90, 140, 250],   # 4 wall
    [250, 200, 60],   # 5 target
    [120, 120, 140],  # 6 dim
], dtype=np.uint8)


class GridGame(Game):
    cells = 16
    width = height = 128

    def __init__(self) -> None:
        self.rng = np.random.default_rng(0)
        self.inp = KeyboardMouseState()
        self.t = 0
        self._score = 0.0

    @property
    def raw_score(self) -> float:
        return self._score

    def _render(self, grid: np.ndarray) -> np.ndarray:
        px = self.width // self.cells
        img = PALETTE[grid]
        return np.repeat(np.repeat(img, px, axis=0), px, axis=1)

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        c = self.cells
        return min(int(y * c), c - 1), min(int(x * c), c - 1)

    def _dir(self) -> tuple[int, int]:
        a = self.inp.active
        dy = (a("ArrowDown") or a("s")) - (a("ArrowUp") or a("w"))
        dx = (a("ArrowRight") or a("d")) - (a("ArrowLeft") or a("a"))
        return int(dy), int(dx)

    def reset(self, seed: int) -> np.ndarray:
        self.rng = np.random.default_rng(seed)
        self.inp = KeyboardMouseState()
        self.t = 0
        self._score = 0.0
        self._reset()
        return self.render()

    def tick(self, action: Optional[Action]) -> np.ndarray:
        self.inp.begin_tick(action)
        self._update()
        self.t += 1
        return self.render()

    # subclasses
    def _reset(self) -> None: ...
    def _update(self) -> None: ...
    def render(self) -> np.ndarray: ...


class Catch(GridGame):
    name = "toy/catch"
    brief = ("Green tiles fall from the top. Move the white paddle with the Left/Right arrow keys "
             "(or A/D) to catch them. +1 per catch.")
    fps = 30

    def _reset(self):
        self.paddle = self.cells // 2
        self.items: list[list[int]] = []  # [row, col]

    def _update(self):
        _, dx = self._dir()
        self.paddle = int(np.clip(self.paddle + dx, 1, self.cells - 2))
        if self.t % 4 == 0:
            for it in self.items:
                it[0] += 1
            keep = []
            for r, c in self.items:
                if r == self.cells - 1:
                    if abs(c - self.paddle) <= 1:
                        self._score += 1
                else:
                    keep.append([r, c])
            self.items = keep
        if self.t % 20 == 0:
            self.items.append([0, int(self.rng.integers(self.cells))])

    def render(self):
        g = np.zeros((self.cells, self.cells), np.int64)
        for r, c in self.items:
            g[r, c] = 3
        g[-1, self.paddle - 1:self.paddle + 2] = 1
        return self._render(g)

    def oracle_action(self):
        if not self.items:
            return None
        r, c = max(self.items, key=lambda it: it[0])
        if c < self.paddle - 0:
            return Action("key_press", key="ArrowLeft")
        if c > self.paddle:
            return Action("key_press", key="ArrowRight")
        return None


class Clicker(GridGame):
    name = "toy/clicker"
    brief = "Yellow targets appear and fade away. Click them with the mouse before they vanish. +1 per target."
    fps = 30
    life = 45

    def _reset(self):
        self.targets: list[list[int]] = []  # [row, col, age]

    def _update(self):
        hit = self.inp.clicked_at
        if hit is not None:
            r, c = self._cell(*hit)
            for tg in self.targets:
                if tg[0] <= r <= tg[0] + 1 and tg[1] <= c <= tg[1] + 1:
                    self._score += 1
                    self.targets.remove(tg)
                    break
        for tg in self.targets:
            tg[2] += 1
        self.targets = [tg for tg in self.targets if tg[2] < self.life]
        if self.t % 15 == 0 and len(self.targets) < 4:
            self.targets.append([int(self.rng.integers(self.cells - 1)),
                                 int(self.rng.integers(self.cells - 1)), 0])

    def render(self):
        g = np.zeros((self.cells, self.cells), np.int64)
        for r, c, age in self.targets:
            g[r:r + 2, c:c + 2] = 5 if age < self.life * 0.7 else 6
        return self._render(g)

    def oracle_action(self):
        if not self.targets:
            return None
        r, c, _ = max(self.targets, key=lambda tg: tg[2])
        return Action("click", x=(c + 1) / self.cells, y=(r + 1) / self.cells)


class Dodge(GridGame):
    name = "toy/dodge"
    brief = ("Red blocks rain down. Move left/right with the arrow keys (or A/D) to avoid them. "
             "You earn points every second you are not stunned; a hit stuns you for 2 seconds.")
    fps = 30

    def _reset(self):
        self.x = self.cells // 2
        self.blocks: list[list[int]] = []
        self.stun = 0
        self.alive_ticks = 0

    def _update(self):
        if self.stun > 0:
            self.stun -= 1
        else:
            _, dx = self._dir()
            self.x = int(np.clip(self.x + dx, 0, self.cells - 1))
            self.alive_ticks += 1
            if self.alive_ticks % self.fps == 0:
                self._score += 1
        if self.t % 3 == 0:
            for b in self.blocks:
                b[0] += 1
            self.blocks = [b for b in self.blocks if b[0] < self.cells]
        if self.t % 6 == 0:
            self.blocks.append([0, int(self.rng.integers(self.cells))])
        if self.stun == 0 and any(b == [self.cells - 1, self.x] for b in self.blocks):
            self.stun = 2 * self.fps
            self.blocks = [b for b in self.blocks if b != [self.cells - 1, self.x]]

    def render(self):
        g = np.zeros((self.cells, self.cells), np.int64)
        for r, c in self.blocks:
            g[r, c] = 2
        g[-1, self.x] = 6 if self.stun else 1
        return self._render(g)

    def oracle_action(self):
        danger = {c for r, c in self.blocks if r >= self.cells - 4}
        if self.x not in danger:
            return None
        for d in (1, -1, 2, -2, 3, -3):
            nx = self.x + d
            if 0 <= nx < self.cells and nx not in danger:
                return Action("key_press", key="ArrowRight" if d > 0 else "ArrowLeft")
        return None


class Collect(GridGame):
    name = "toy/collect"
    brief = "Walk the white square through the maze with the arrow keys (or WASD) to reach the green tile. +1 per tile."
    fps = 20

    def _reset(self):
        n = self.cells
        self.__dict__.pop("pos", None)  # forget last episode's position
        self.walls =self.rng.random((n, n)) < 0.18
        self.walls[[0, -1], :] = True
        self.walls[:, [0, -1]] = True
        self.pos = self._free()
        self.goal = self._free()
        self.cool = 0

    def _free(self) -> tuple[int, int]:
        while True:
            p = (int(self.rng.integers(1, self.cells - 1)), int(self.rng.integers(1, self.cells - 1)))
            if not self.walls[p] and p != getattr(self, "pos", None) and self._reachable(p):
                return p

    def _reachable(self, p) -> bool:
        if not hasattr(self, "pos"):
            return True
        return self._bfs_step(self.pos, p) is not None or self.pos == p

    def _update(self):
        if self.cool > 0:
            self.cool -= 1
            return
        dy, dx = self._dir()
        if dy and dx:
            dx = 0
        if dy or dx:
            nxt = (self.pos[0] + dy, self.pos[1] + dx)
            if not self.walls[nxt]:
                self.pos = nxt
                self.cool = 1
        if self.pos == self.goal:
            self._score += 1
            self.goal = self._free()

    def render(self):
        g = np.where(self.walls, 4, 0).astype(np.int64)
        g[self.goal] = 3
        g[self.pos] = 1
        return self._render(g)

    def _bfs_step(self, src, dst) -> Optional[tuple[int, int]]:
        prev = {src: None}
        q = deque([src])
        while q:
            cur = q.popleft()
            if cur == dst:
                while prev[cur] != src and prev[cur] is not None:
                    cur = prev[cur]
                return (cur[0] - src[0], cur[1] - src[1])
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (cur[0] + d[0], cur[1] + d[1])
                if n not in prev and not self.walls[n]:
                    prev[n] = cur
                    q.append(n)
        return None

    def oracle_action(self):
        if self.cool > 0:
            return None
        step = self._bfs_step(self.pos, self.goal)
        if step is None:
            return None
        key = {(1, 0): "ArrowDown", (-1, 0): "ArrowUp", (0, 1): "ArrowRight", (0, -1): "ArrowLeft"}[step]
        return Action("key_press", key=key)


TOY_GAMES = {g.name: g for g in (Catch, Clicker, Dodge, Collect)}
