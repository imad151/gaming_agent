"""Fast CPU perception (a few ms per frame): decode, game-area crop, objects, tracks, "which one is me".

All object coordinates are on the 0-999 grid of the game area, velocities in grid units per second.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

cv2.setNumThreads(2)
VIEW = 320                 # long side of the analysis view


def decode(jpeg: bytes, reduce: int = 2) -> np.ndarray:
    """RGB image, decoded at 1/reduce size (libjpeg does the scaling: several times faster)."""
    flag = {1: cv2.IMREAD_COLOR, 2: cv2.IMREAD_REDUCED_COLOR_2, 4: cv2.IMREAD_REDUCED_COLOR_4}[reduce]
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), flag)
    if img is None:
        raise ValueError("undecodable frame")
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def content_box(img: np.ndarray, tol: int = 10) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) in 0..1: the game area when the page around it is one flat colour."""
    h, w = img.shape[:2]
    full = (0.0, 0.0, 1.0, 1.0)
    corners = np.stack([img[2, 2], img[2, w - 3], img[h - 3, 2], img[h - 3, w - 3]]).astype(np.int16)
    if np.abs(corners - corners[0]).max() > tol:
        return full
    mask = np.abs(img.astype(np.int16) - corners[0]).max(-1) > tol
    cols, rows = np.flatnonzero(mask.mean(0) > 0.01), np.flatnonzero(mask.mean(1) > 0.01)
    if len(cols) == 0 or len(rows) == 0:
        return full
    x0, x1, y0, y1 = cols[0], cols[-1] + 1, rows[0], rows[-1] + 1
    area = (x1 - x0) * (y1 - y0) / (w * h)
    if area > 0.93 or area < 0.12:
        return full
    # a real canvas has straight, well filled edges; loose text on a flat page has not
    edge = min(mask[y0:y1, x0:x0 + 3].any(1).mean(), mask[y0:y1, x1 - 3:x1].any(1).mean(),
               mask[y0:y0 + 3, x0:x1].any(0).mean(), mask[y1 - 3:y1, x0:x1].any(0).mean())
    return (x0 / w, y0 / h, x1 / w, y1 / h) if edge > 0.7 else full


@dataclass
class Obj:
    x: float
    y: float
    w: float
    h: float
    n: int                               # pixels in the view
    rgb: tuple[int, int, int]
    vx: float = 0.0
    vy: float = 0.0
    id: int = -1
    age: int = 0                         # observations of its track
    static: bool = False                 # has not moved since its track began (>= 3 s)
    role: str = ""

    def __repr__(self):
        return f"({self.x:.0f},{self.y:.0f} {self.w:.0f}x{self.h:.0f} rgb{self.rgb}{' static' if self.static else ''})"


def _components(mask: np.ndarray, view: np.ndarray, min_n: int, limit: int) -> list[Obj]:
    n, _, stats, cent = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return []
    h, w = mask.shape
    order = np.argsort(-stats[1:, cv2.CC_STAT_AREA])[:limit] + 1
    out = []
    for i in order:
        x, y, bw, bh, a = (int(v) for v in stats[i])
        if a < min_n:
            break
        patch, m = view[y:y + bh, x:x + bw], mask[y:y + bh, x:x + bw] > 0
        rgb = np.median(patch[m][:400], axis=0) if a > 2 else patch[m][0]
        out.append(Obj(cent[i][0] * 1000 / w, cent[i][1] * 1000 / h, bw * 1000 / w, bh * 1000 / h, a,
                       tuple(int(v) for v in rgb)))
    return out


def find_color(view: np.ndarray, rgb, tol: int = 30, min_n: int = 2, limit: int = 40) -> list[Obj]:
    lo = np.clip(np.array(rgb[:3], int) - tol, 0, 255).astype(np.uint8)
    hi = np.clip(np.array(rgb[:3], int) + tol, 0, 255).astype(np.uint8)
    mask = cv2.inRange(view, lo, hi)
    mask = cv2.dilate(mask, np.ones((2, 2), np.uint8))
    return _components(mask, view, min_n, limit)


def dominant_colors(view: np.ndarray, share: float = 0.08, k: int = 4) -> list[tuple[int, int, int]]:
    q = (view[::2, ::2] >> 4).reshape(-1, 3).astype(np.int32)
    code = (q[:, 0] << 8) | (q[:, 1] << 4) | q[:, 2]
    cnt = np.bincount(code, minlength=4096)
    out = []
    for c in np.argsort(-cnt)[:k]:
        if cnt[c] < share * len(code):
            break
        out.append((((c >> 8) & 15) * 16 + 8, ((c >> 4) & 15) * 16 + 8, (c & 15) * 16 + 8))
    return out


def _dir_of(keys) -> tuple[int, int]:
    k = set(keys or ())
    dx = (1 if k & {"ArrowRight", "d"} else 0) - (1 if k & {"ArrowLeft", "a"} else 0)
    dy = (1 if k & {"ArrowDown", "s"} else 0) - (1 if k & {"ArrowUp", "w"} else 0)
    return dx, dy


class _Track:
    __slots__ = ("id", "o", "t", "t0", "x0", "y0", "hits", "miss", "ev", "moved", "far")

    def __init__(self, tid, o, t):
        self.id, self.o, self.t, self.t0 = tid, o, t, t
        self.x0, self.y0, self.hits, self.miss = o.x, o.y, 1, 0
        self.ev = deque(maxlen=60)        # (cmd dx, cmd dy, vx, vy, pointer distance or None)
        self.moved, self.far = 0.0, 0.0


class Tracker:
    """Greedy nearest matching of blobs between observations, with a controllability test."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.tracks: list[_Track] = []
        self.next_id = 0
        self.t = None
        self.me_id = None
        self.speed = (0.0, 0.0)           # measured player speed per axis (grid units / s)

    def update(self, objs: list[Obj], t: float, held_keys=(), pointer=None) -> list[Obj]:
        dt = 0.0 if self.t is None else t - self.t
        self.t = t
        if dt <= 0 or dt > 1.5:
            self.tracks = []
        cmd = _dir_of(held_keys)
        pairs = []
        for ti, tr in enumerate(self.tracks):
            px, py = tr.o.x + tr.o.vx * dt, tr.o.y + tr.o.vy * dt
            reach = 40 + 700 * min(dt, 0.4)
            for oi, o in enumerate(objs):
                d = math.hypot(o.x - px, o.y - py)
                if d > reach:
                    continue
                dc = max(abs(a - b) for a, b in zip(o.rgb, tr.o.rgb))
                ratio = max(o.n, tr.o.n) / max(1, min(o.n, tr.o.n))
                if dc > 60 or ratio > 3.5:
                    continue
                pairs.append((d + 1.5 * dc + 25 * (ratio - 1), ti, oi))
        pairs.sort()
        used_t, used_o = set(), set()
        for _, ti, oi in pairs:
            if ti in used_t or oi in used_o:
                continue
            used_t.add(ti)
            used_o.add(oi)
            tr, o = self.tracks[ti], objs[oi]
            vx, vy = (o.x - tr.o.x) / dt, (o.y - tr.o.y) / dt
            a = 0.65 if tr.hits > 1 else 1.0
            o.vx, o.vy = a * vx + (1 - a) * tr.o.vx, a * vy + (1 - a) * tr.o.vy
            tr.moved += math.hypot(o.x - tr.o.x, o.y - tr.o.y)
            tr.far = max(tr.far, math.hypot(o.x - tr.x0, o.y - tr.y0))
            pd = None if pointer is None else math.hypot(o.x - pointer[0], o.y - pointer[1])
            tr.ev.append((cmd[0], cmd[1], vx, vy, pd))
            tr.hits, tr.miss, tr.t = tr.hits + 1, 0, t
            o.id, o.age, o.static = tr.id, tr.hits, (tr.far < 6 and t - tr.t0 > 3.0)
            tr.o = o
        for ti, tr in enumerate(self.tracks):
            if ti not in used_t:
                tr.miss += 1
        self.tracks = [tr for tr in self.tracks if tr.miss <= 3]
        for oi, o in enumerate(objs):
            if oi not in used_o and len(self.tracks) < 80:
                tr = _Track(self.next_id, o, t)
                o.id = tr.id
                self.next_id += 1
                self.tracks.append(tr)
        self._identify()
        return objs

    @staticmethod
    def control_score(tr: _Track) -> tuple[float, float, float]:
        """(evidence 0..1, speed x, speed y): how well the track's motion follows the movement keys."""
        ev = list(tr.ev)
        if len(ev) < 8:
            return 0.0, 0.0, 0.0
        a = np.array([[e[0], e[1], e[2], e[3]] for e in ev], float)
        best, speeds = 0.0, [0.0, 0.0]
        for ax in (0, 1):
            c, v = a[:, ax], a[:, 2 + ax]
            if (c != 0).sum() < 3 or c.std() < 1e-6 or v.std() < 1e-6:
                continue
            r = float(np.corrcoef(c, v)[0, 1])
            pushed = (v * c)[c != 0]
            speeds[ax] = float(np.percentile(np.maximum(pushed, 0), 75))
            if speeds[ax] > 15:
                best = max(best, r)
        return best, speeds[0], speeds[1]

    def _identify(self):
        best, who, sp = 0.55, None, None
        for tr in self.tracks:
            if tr.miss or tr.far < 8:
                continue
            s, sx, sy = self.control_score(tr)
            if tr.id == self.me_id:
                s += 0.15
            if s > best:
                best, who, sp = s, tr.id, (sx, sy)
        if who is None:                     # pointer-driven player?
            for tr in self.tracks:
                pds = [e[4] for e in tr.ev if e[4] is not None]
                if tr.miss == 0 and tr.far > 40 and len(pds) >= 8 and np.median(pds) < 45:
                    who, sp = tr.id, (2500.0, 2500.0)
                    break
        if who is not None:
            self.me_id = who
            if sp and max(sp) > 0:
                self.speed = tuple(max(0.7 * a + 0.3 * b, 0.0) if a else b for a, b in zip(self.speed, sp))
        elif self.me_id is not None and not any(tr.id == self.me_id for tr in self.tracks):
            self.me_id = None

    def me(self) -> Obj | None:
        for tr in self.tracks:
            if tr.id == self.me_id and tr.miss <= 1:
                return tr.o
        return None


class Eyes:
    """Per-game perception state; `look` runs on every observation."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.box = (0.0, 0.0, 1.0, 1.0)
        self._box_votes: deque = deque(maxlen=5)
        self.view = self.prev = self.bg = None
        self.tracker = Tracker()
        self.objects: list[Obj] = []
        self.change = 1.0                 # share of changed pixels since the previous look
        self.t = 0.0
        self.n = 0
        self.history: deque = deque(maxlen=60)       # (t, view) for dry runs of controllers

    def page_box(self, W: int, H: int) -> tuple[int, int, int, int]:
        x0, y0, x1, y1 = self.box
        return int(round(x0 * W)), int(round(y0 * H)), int(round(x1 * W)), int(round(y1 * H))

    def crop(self, img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        x0, y0, x1, y1 = self.page_box(w, h)
        return img[y0:max(y1, y0 + 8), x0:max(x1, x0 + 8)]

    def look(self, img: np.ndarray, t: float, held_keys=(), pointer=None) -> None:
        self.n += 1
        if self.n <= 5 or self.n % 15 == 0:
            self._box_votes.append(tuple(round(v, 2) for v in content_box(img)))
            votes = list(self._box_votes)
            top = max(set(votes), key=votes.count)
            if votes.count(top) >= min(3, len(votes)) and max(abs(a - b) for a, b in zip(top, self.box)) > 0.015:
                self.box = top
                self.view = self.prev = self.bg = None
                self.history.clear()
                self.tracker.reset()
        game = self.crop(img)
        h, w = game.shape[:2]
        s = VIEW / max(h, w)
        view = cv2.resize(game, (max(8, int(w * s)), max(8, int(h * s))), interpolation=cv2.INTER_AREA)
        self.prev, self.view, self.t = self.view, view, t
        self.history.append((t, view))
        if self.prev is None or self.prev.shape != view.shape:
            self.prev, self.change = None, 1.0
            self.bg = view.astype(np.float32)
        else:
            self.change = float((cv2.absdiff(view, self.prev).max(-1) > 24).mean())
            if self.change > 0.45:                     # scene cut: restart background and tracks
                self.bg = view.astype(np.float32)
                self.tracker.reset()
            else:
                cv2.accumulateWeighted(view, self.bg, 0.04)
        self.objects = self.tracker.update(self._segment(view), t, held_keys, pointer)

    def _segment(self, view: np.ndarray) -> list[Obj]:
        """Foreground = not a dominant colour; on busy backgrounds = differs from the running background."""
        fg = np.full(view.shape[:2], 255, np.uint8)
        for c in dominant_colors(view):
            lo = np.clip(np.array(c) - 20, 0, 255).astype(np.uint8)
            hi = np.clip(np.array(c) + 20, 0, 255).astype(np.uint8)
            fg[cv2.inRange(view, lo, hi) > 0] = 0
        if fg.mean() > 0.4 * 255 and self.bg is not None:
            fg = ((cv2.absdiff(view, cv2.convertScaleAbs(self.bg)).max(-1) > 30) * 255).astype(np.uint8)
        # split touching objects of different colour with a cheap gradient cut
        return [o for o in _components(fg, view, 3, 60) if o.w * o.h < 250_000]

    def moving(self, tol: int = 30, min_n: int = 3) -> list[Obj]:
        if self.prev is None:
            return []
        m = ((cv2.absdiff(self.view, self.prev).max(-1) > tol) * 255).astype(np.uint8)
        # keep only pixels that differ from the background too: drops the trail left behind
        away = (cv2.absdiff(self.view, cv2.convertScaleAbs(self.bg)).max(-1) > tol // 2) * 255
        return _components(cv2.bitwise_and(m, away.astype(np.uint8)), self.view, min_n, 40)

    def summary(self, k: int = 14) -> str:
        """Text for the coach: palette and the main objects."""
        if self.view is None:
            return ""
        me = self.tracker.me()
        rows = [f"background colours: {', '.join('rgb' + str(c) for c in dominant_colors(self.view)) or 'busy'}"]
        if me is not None:
            rows.append(f"player (moves with the keys): {me!r}, speed x {self.tracker.speed[0]:.0f}/s y {self.tracker.speed[1]:.0f}/s")
        for o in sorted(self.objects, key=lambda o: -(o.n * (0.3 if o.static else 1)))[:k]:
            rows.append(f"  {o!r} v=({o.vx:.0f},{o.vy:.0f})/s")
        return "\n".join(rows)
