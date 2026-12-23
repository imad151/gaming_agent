"""Model-written controllers: `def control(s)` returning one command line per grid point (5 Hz).

The code runs in-process with a small set of builtins, a line budget and a dry run on recent frames.
This keeps a buggy controller from stalling the game; it is not a security boundary.
"""
from __future__ import annotations

import ast
import builtins
import math
import random
import re
import sys
import time

from . import mpc, programs
from .spec import GameSpec, label
from .vision import Eyes, Obj, dominant_colors, find_color

API = '''def control(s): is called every 0.2 s and returns ONE command line ('' keeps the current input, 'DONE' hands back).
  s.me                      the player (None while unknown)        objects have .x .y .w .h .vx .vy .rgb .static .id
  s.good s.bad s.shoot s.goal s.solid   lists of objects by the roles of the JSON spec        s.objs  every object
  s.find((r,g,b), tol=30, min=2, max=400)   objects of a colour       s.moving()   objects that just moved
  s.nearest(objs, x, y)  s.dist(a, b)  s.pixel(x, y) -> (r,g,b)
  s.plan(seek, avoid, dirs="dirs8")   -> (dx, dy) best move now: looks 1.3 s ahead, dodges avoid, collects seek; dirs: lr ud dirs4 dirs8
  s.keys(dx, dy)            -> "ArrowLeft+ArrowUp" for the game's movement keys ('' for no move)
  s.lead(obj, shot_speed)   -> (x, y) to aim at a moving object
  s.t seconds since start   s.mem dict kept between calls   s.last your previous command   s.score last score read or None
  math and random are available; no imports. Coordinates 0-999, y grows downward, velocities per second.
Return the WHOLE input state each time, e.g. "hold ArrowLeft+Space", "hold w+Mouse 610 340", "tap Space", "release".'''

MAX_LINES, MAX_CHARS, SLOW_S = 20_000, 5_000, 0.06
_FILE = "<controller>"


class Budget(BaseException):
    pass


def _range(*a):
    r = range(*a)
    if len(r) > 50_000:
        raise ValueError("range too long")
    return r


_NAMES = ("abs min max len sorted enumerate zip int float round sum any all list dict tuple set bool str isinstance "
          "reversed map filter divmod next iter Exception ValueError IndexError KeyError TypeError "
          "ZeroDivisionError AttributeError").split()
_SAFE = {k: getattr(builtins, k) for k in _NAMES}
_SAFE.update(range=_range, print=lambda *a, **k: None, hasattr=lambda o, n: not str(n).startswith("_") and hasattr(o, n),
             getattr=lambda o, n, d=None: d if str(n).startswith("_") else getattr(o, n, d))
_BAD = (ast.Import, ast.ImportFrom, ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom, ast.Global,
        ast.Nonlocal, ast.ClassDef, ast.With, ast.AsyncWith, ast.AsyncFor)


class S:
    """What a controller sees."""

    def __init__(self, eyes: Eyes, spec: GameSpec, mem: dict, t: float, last: str, score, latency: float, move_last):
        self._e, self._spec, self._lat, self._mv = eyes, spec, latency, move_last
        r = label(spec, eyes)
        self.me = r["me"][0] if r["me"] else None
        self.good, self.bad, self.shoot, self.goal, self.solid = r["good"], r["bad"], r["shoot"], r["goal"], r["solid"]
        self.objs = list(eyes.objects)
        self.t, self.mem, self.last, self.score = t, mem, last, score
        self.dir = (0, 0)

    def find(self, rgb, tol=30, min=2, max=400):
        return [o for o in find_color(self._e.view, rgb, int(tol)) if min <= builtins.max(o.w, o.h) <= max]

    def moving(self, tol=30):
        return self._e.moving(int(tol))

    @staticmethod
    def _xy(a):
        return (a.x, a.y) if isinstance(a, Obj) else (float(a[0]), float(a[1]))

    def dist(self, a, b):
        (x, y), (u, v) = self._xy(a), self._xy(b)
        return math.hypot(x - u, y - v)

    def nearest(self, objs, x, y=None):
        p = self._xy(x) if y is None else (float(x), float(y))
        return min(objs or [], key=lambda o: self.dist(o, p), default=None)

    def pixel(self, x, y):
        v = self._e.view
        h, w = v.shape[:2]
        return tuple(int(c) for c in v[min(h - 1, max(0, int(y * h / 1000))), min(w - 1, max(0, int(x * w / 1000)))])

    def plan(self, seek=(), avoid=(), dirs="dirs8"):
        if self.me is None:
            return 0, 0
        as_obj = lambda a: a if isinstance(a, Obj) else Obj(float(a[0]), float(a[1]), 20, 20, 9, (0, 0, 0))
        d, _ = mpc.plan_move(self.me, [as_obj(a) for a in seek or ()], [as_obj(a) for a in avoid or ()], self.solid,
                             mpc.DIRS.get(dirs, mpc.DIRS["dirs8"]), self._e.tracker.speed, self._lat, self._mv)
        self.dir = d
        return d

    def keys(self, dx, dy):
        k = {**mpc.DEFAULT_KEYS, **self._spec.keys}
        out = [k["left"]] if dx < 0 else [k["right"]] if dx > 0 else []
        out += [k["up"]] if dy < 0 else [k["down"]] if dy > 0 else []
        return "+".join(out)

    def lead(self, obj, shot_speed=900):
        src = (self.me.x, self.me.y) if self.me is not None else (500, 500)
        return mpc.lead_point(src, obj, float(shot_speed))


def _limited(fn, args, max_lines=MAX_LINES):
    left = [max_lines]

    def tracer(frame, event, arg):
        if frame.f_code.co_filename != _FILE:
            return None
        if event == "line":
            left[0] -= 1
            if left[0] < 0:
                raise Budget("too many steps in one call (endless loop?)")
        return tracer
    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        return fn(*args)
    finally:
        sys.settrace(old)


def extract_code(text: str) -> str:
    """The python source holding `def control` in a model reply."""
    for block in re.findall(r"```(?:python|py)?\s*\n(.*?)(?:```|\Z)", text or "", flags=re.S):
        if "def control" in block:
            return block.strip()
    i = (text or "").find("def control")
    return text[i:].strip() if i >= 0 else ""


def compile_controller(src: str):
    """(function, "") or (None, reason)."""
    src = "\n".join(l for l in src.splitlines() if not re.match(r"^\s*(import (math|random)|from (math|random) import .*)\s*$", l))
    if "def control" not in src:
        return None, "no def control(s)"
    if len(src) > MAX_CHARS:
        return None, f"too long ({len(src)} characters)"
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError) as e:
        return None, f"syntax error: {e}"
    for n in ast.walk(tree):
        if isinstance(n, _BAD):
            return None, f"{type(n).__name__} is not allowed"
        if isinstance(n, ast.Attribute) and (n.attr.startswith("_") or n.attr in ("format", "format_map")):
            return None, f"attribute {n.attr} is not allowed"
        if isinstance(n, ast.Name) and n.id.startswith("__"):
            return None, f"{n.id} is not allowed"
        if isinstance(n, ast.ExceptHandler) and n.type is None:
            return None, "bare except is not allowed"
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) and not (
                isinstance(n.right, ast.Constant) and isinstance(n.right.value, (int, float)) and abs(n.right.value) <= 4):
            return None, "only small constant powers are allowed"
    g = {"__builtins__": _SAFE, "math": math, "random": random.Random(0)}
    try:
        _limited(exec, (compile(tree, _FILE, "exec"), g), 5000)
    except (Exception, Budget) as e:
        return None, f"{type(e).__name__}: {e}"
    fn = g.get("control")
    return (fn, "") if callable(fn) else (None, "no def control(s)")


class Controller:
    def __init__(self, fn, src: str, name: str = "code"):
        self.fn, self.src, self.name = fn, src, name
        self.reset()

    def reset(self):
        self.mem: dict = {}
        self.t0 = None
        self.last, self.err = "", ""
        self.errors = self.calls = self.commands = 0
        self.move = (0, 0)

    def call(self, eyes: Eyes, spec: GameSpec, t: float, score=None, latency=0.2) -> str | None:
        """A command line, "" (keep) or None (failed; see .err)."""
        self.t0 = t if self.t0 is None else self.t0
        self.calls += 1
        began = time.perf_counter()
        try:
            s = S(eyes, spec, self.mem, t - self.t0, self.last, score, latency, self.move)
            out = _limited(self.fn, (s,))
            self.move = s.dir
            took = time.perf_counter() - began
            if took > SLOW_S * 3:
                raise ValueError(f"call took {took * 1000:.0f} ms")
            if out is None:
                out = ""
            if not isinstance(out, str):
                raise ValueError(f"returned {type(out).__name__}, not a command line")
            out = out.strip()
            if out and out.upper() != "DONE" and not programs.parse(out):
                raise ValueError(f"unreadable command {out[:60]!r}")
        except (Exception, Budget) as e:
            self.errors += 1
            self.err = f"{type(e).__name__}: {str(e)[:140]}"
            return None
        self.errors = 0
        if out:
            self.last = out
            self.commands += 1
        return out


def dry_run(ctl: Controller, eyes: Eyes, spec: GameSpec, n: int = 12) -> str:
    """Replays recent views through the controller; "" when it is usable, else what went wrong."""
    shadow = Eyes()
    shadow.box = eyes.box
    samples = list(eyes.history)[-n:]
    if not samples:
        return ""
    for t, view in samples:
        shadow.prev, shadow.view, shadow.t = shadow.view, view, t
        if shadow.prev is not None and shadow.prev.shape != view.shape:
            shadow.prev = None
        shadow.bg = eyes.bg if eyes.bg is not None and eyes.bg.shape == view.shape else view.astype("float32")
        shadow.objects = shadow.tracker.update(shadow._segment(view), t)
        shadow.tracker.speed = eyes.tracker.speed
        if ctl.call(shadow, spec, t) is None:
            return ctl.err
    err = "" if ctl.commands else "it never returned a command on the recent frames"
    ctl.reset()
    return err
