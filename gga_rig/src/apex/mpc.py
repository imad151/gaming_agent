"""Reflex by short-horizon planning: no per-game code, only roles, measured speeds and latency.

Every grid point: roll the player forward under a set of two-stage move plans, roll the other
objects forward at constant velocity, score contact with bad / good, take the first move.
"""
from __future__ import annotations

import math

import numpy as np

from .spec import GameSpec
from .vision import Obj

DIRS = {"none": [(0, 0)], "lr": [(0, 0), (-1, 0), (1, 0)], "ud": [(0, 0), (0, -1), (0, 1)],
        "dirs4": [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]}
DIRS["dirs8"] = DIRS["dirs4"] + [(-1, -1), (1, -1), (-1, 1), (1, 1)]
_NAMES = {(-1, 0): ("left",), (1, 0): ("right",), (0, -1): ("up",), (0, 1): ("down",)}
DEFAULT_KEYS = {"left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown", "fire": "Space"}
DT, STEPS = 0.1, 13


def _arr(objs: list[Obj], limit=24) -> np.ndarray:
    return np.array([[o.x, o.y, o.vx, o.vy, o.w / 2, o.h / 2] for o in objs[:limit]], np.float64).reshape(-1, 6)


def plan_move(me: Obj, good: list[Obj], bad: list[Obj], solid: list[Obj], dirs, speed: tuple[float, float],
              latency: float = 0.2, last=(0, 0), margin: float = 14.0, greed: float = 1.0):
    """(dx, dy) of the best first move, and its value."""
    D = np.array(dirs, np.float64)
    norm = np.where((D[:, 0] != 0) & (D[:, 1] != 0), math.sqrt(0.5), 1.0)[:, None]
    sx, sy = (speed[0] or speed[1] or 350.0), (speed[1] or speed[0] or 350.0)
    V = D * norm * np.array([sx, sy])
    n = len(D)
    first, second = np.repeat(np.arange(n), n), np.tile(np.arange(n), n)       # n*n plans
    ts = np.arange(1, STEPS + 1) * DT
    t1 = np.minimum(ts, 0.3)[None, :, None]
    t2 = np.maximum(ts - 0.3, 0)[None, :, None]
    p0 = np.array([me.x + last[0] * sx * latency, me.y + last[1] * sy * latency])
    P = p0 + V[first][:, None, :] * t1 + V[second][:, None, :] * t2             # plans x steps x 2
    out_wall = np.clip(np.maximum(-P + 8, P - 991), 0, None).sum(-1).max(1)
    P = np.clip(P, 5, 994)
    hw, hh = me.w / 2, me.h / 2
    value = -0.02 * out_wall - 0.001 * (np.abs(D[first] - np.array(last)).sum(-1))
    tt = ts + latency

    def clearance(arr):
        """Gap between the player's box and each object's box over time: plans x steps x objects."""
        ox = arr[None, None, :, 0] + arr[None, None, :, 2] * tt[None, :, None]
        oy = arr[None, None, :, 1] + arr[None, None, :, 3] * tt[None, :, None]
        gx = np.abs(P[:, :, None, 0] - ox) - arr[None, None, :, 4] - hw
        gy = np.abs(P[:, :, None, 1] - oy) - arr[None, None, :, 5] - hh
        return np.maximum(gx, gy), np.hypot(P[:, :, None, 0] - ox, P[:, :, None, 1] - oy)

    if bad:
        gap, _ = clearance(_arr(bad))
        w = np.exp(-0.9 * ts)[None, :, None]
        value -= 12.0 * (np.clip((margin - gap) / margin, 0, 1) ** 2 * w).max(1).sum(-1)
        value -= 0.5 * (np.exp(-np.clip(gap, 0, None) / 60.0) * w).mean(1).sum(-1)
    if solid:
        still = _arr(solid)
        gap, _ = clearance(still)
        value -= 1.5 * (gap < -2).mean(1).max(-1)
    if good:
        gap, dist = clearance(_arr(good))
        hit = (gap < 0)
        when = np.where(hit.any(1), hit.argmax(1) * DT, np.inf)                 # plans x objects
        value += greed * 3.0 * np.where(np.isfinite(when), np.exp(-0.5 * when), 0).max(-1)
        value += greed * 1.2 * np.exp(-dist[:, -1] / 350.0).max(-1)
    else:                                                                       # nothing to fetch: stay central
        value -= 0.0004 * np.hypot(P[:, -1, 0] - 500, P[:, -1, 1] - 500)
    i = int(np.argmax(value))
    return tuple(int(v) for v in D[first[i]]), float(value[i])


def lead_point(src: tuple[float, float], o: Obj, shot_speed: float, latency: float = 0.25) -> tuple[float, float]:
    """Where to aim so that a shot meets the target."""
    x, y = o.x + o.vx * latency, o.y + o.vy * latency
    if shot_speed <= 0:
        return x, y
    for _ in range(3):
        t = min(1.2, math.hypot(x - src[0], y - src[1]) / shot_speed)
        x, y = o.x + o.vx * (latency + t), o.y + o.vy * (latency + t)
    return min(995.0, max(5.0, x)), min(995.0, max(5.0, y))


class Reflex:
    """Turns labelled objects into one command line per grid point."""

    def __init__(self, margin=14.0, greed=1.0, shot_speed=900.0):
        self.margin, self.greed, self.shot_speed = margin, greed, shot_speed
        self.last = (0, 0)
        self.target_id = None
        self.tick = 0

    def act(self, spec: GameSpec, roles: dict[str, list[Obj]], speed, latency=0.2) -> str:
        self.tick += 1
        keys = {**DEFAULT_KEYS, **spec.keys}
        me = roles["me"][0] if roles["me"] else None
        targets = roles["shoot"]
        good, bad = roles["good"] + roles["goal"], roles["bad"] + [o for o in targets if spec.move != "none"]
        held, pointer = [], None
        if spec.move in DIRS and spec.move != "none":
            if me is None:                       # unknown player: probe the controls so it can be identified
                d = DIRS[spec.move][1 + (self.tick // 3) % (len(DIRS[spec.move]) - 1)]
            else:
                seek = list(good)
                if not seek and targets and spec.move == "lr" and not spec.aim:
                    t = min(targets, key=lambda o: abs(o.x - me.x) - 0.3 * o.y)
                    seek = [Obj(lead_point((me.x, me.y), t, self.shot_speed)[0], me.y, me.w, me.h, 9, t.rgb)]
                d, _ = plan_move(me, seek, bad, roles["solid"], DIRS[spec.move], speed, latency, self.last,
                                 self.margin, self.greed)
            self.last = d
            for part in ((d[0], 0), (0, d[1])):
                for name in _NAMES.get(part, ()):
                    held.append(keys[name])
        elif spec.move in ("pointer", "pointer_x"):
            src = me or Obj(500, 500, 40, 40, 1, (0, 0, 0))
            dirs = DIRS["lr"] if spec.move == "pointer_x" else DIRS["dirs8"]
            catch = min(good, key=lambda o: math.hypot(o.x - src.x, o.y - src.y) - 0.4 * max(0, o.vy), default=None)
            if catch is not None and not bad:
                t = max(0.0, (src.y - catch.y) / catch.vy) if spec.move == "pointer_x" and catch.vy > 30 else 0.2
                x = catch.x + catch.vx * min(t, 2.0)
                if x < 0 or x > 999:                                   # one bounce off a side wall
                    x = abs(x) if x < 0 else 1998 - x
                pointer = (x, src.y if spec.move == "pointer_x" else catch.y + catch.vy * 0.2)
            else:
                d, _ = plan_move(src, good, bad, [], dirs, (700.0, 700.0), latency, (0, 0), self.margin, self.greed)
                pointer = (src.x + d[0] * 160, src.y if spec.move == "pointer_x" else src.y + d[1] * 160)
        fire = spec.fire
        if targets and (spec.aim or fire in ("hold_mouse", "click")):
            src = (me.x, me.y) if me is not None else (500.0, 500.0)
            t = min(targets, key=lambda o: math.hypot(o.x - src[0], o.y - src[1]) - (80 if o.id == self.target_id else 0))
            self.target_id = t.id
            pointer = lead_point(src, t, self.shot_speed if me is not None else 0.0)
        if fire == "click" and pointer is not None and targets:
            return f"click {pointer[0]:.0f} {pointer[1]:.0f}"
        if fire == "hold_key" or (fire == "tap_key" and self.tick % 2):
            held.append(keys["fire"])
        mouse = fire == "hold_mouse"
        pointer = None if pointer is None else (min(999, max(0, pointer[0])), min(999, max(0, pointer[1])))
        if held or mouse:
            names = "+".join(dict.fromkeys(held + (["Mouse"] if mouse else [])))
            return f"hold {names}" + (f" {pointer[0]:.0f} {pointer[1]:.0f}" if pointer else "")
        if pointer:
            return f"move {pointer[0]:.0f} {pointer[1]:.0f}"
        return "release"
