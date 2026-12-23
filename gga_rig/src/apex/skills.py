"""Tested closed-loop skills. The coach picks one by name and fills in a few parameters; it does not
have to write (and debug) control code for the common genres. Each skill: act(ctx) -> command line.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .mpc import DEFAULT_KEYS, DIRS, Reflex, lead_point, plan_move
from .spec import GameSpec
from .vision import Obj


@dataclass
class Ctx:
    spec: GameSpec
    roles: dict[str, list[Obj]]
    speed: tuple[float, float]
    t: float
    params: dict
    latency: float = 0.2

    @property
    def me(self):
        return self.roles["me"][0] if self.roles["me"] else None

    @property
    def keys(self):
        return {**DEFAULT_KEYS, **self.spec.keys}

    def num(self, name, default):
        v = self.params.get(name)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


class Skill:
    doc = ""

    def __init__(self):
        self.tick = 0

    def act(self, c: Ctx) -> str:
        raise NotImplementedError


class AvoidCollect(Skill):
    doc = "dodge bad, touch good/goal, fire at shoot; params: margin (default 14), greed (default 1)"

    def __init__(self):
        super().__init__()
        self.r = Reflex()

    def act(self, c):
        self.r.margin, self.r.greed = c.num("margin", 14.0), c.num("greed", 1.0)
        self.r.shot_speed = c.num("shot_speed", 900.0)
        return self.r.act(c.spec, c.roles, c.speed, c.latency)


class Arena(Skill):
    doc = "top-down shooter with mouse aim: strafe around the nearest enemy at a distance, dodge, keep firing with lead; params: shot_speed, distance (default 260)"

    def __init__(self):
        super().__init__()
        self.side, self.last, self.flip_t = 1, (0, 0), 0.0

    def act(self, c):
        self.tick += 1
        k, me = c.keys, c.me
        foes = c.roles["shoot"] or c.roles["bad"]
        dirs = DIRS["dirs8"] if c.spec.move in ("dirs8", "dirs4", "none") else DIRS[c.spec.move] if c.spec.move in DIRS else DIRS["dirs8"]
        if me is None:
            d = dirs[1 + (self.tick // 3) % (len(dirs) - 1)]
            tgt = min(foes, key=lambda o: math.hypot(o.x - 500, o.y - 500), default=None)
        else:
            tgt = min(foes, key=lambda o: math.hypot(o.x - me.x, o.y - me.y), default=None)
            seek = list(c.roles["good"])
            if tgt is not None:
                if c.t - self.flip_t > 2.5:
                    self.side, self.flip_t = -self.side, c.t
                a, dist = math.atan2(me.y - tgt.y, me.x - tgt.x) + 0.6 * self.side, c.num("distance", 260.0)
                x, y = tgt.x + dist * math.cos(a), tgt.y + dist * math.sin(a)
                seek.append(Obj(min(900, max(100, x)), min(900, max(100, y)), 30, 30, 9, (0, 0, 0)))
            d, _ = plan_move(me, seek, c.roles["bad"] + c.roles["shoot"], c.roles["solid"], dirs, c.speed, c.latency,
                             self.last, c.num("margin", 40.0), 0.7)
        self.last = d
        held = ([k["left"]] if d[0] < 0 else [k["right"]] if d[0] > 0 else []) + \
               ([k["up"]] if d[1] < 0 else [k["down"]] if d[1] > 0 else [])
        aim = ""
        if tgt is not None:
            p = lead_point((me.x, me.y) if me else (500, 500), tgt, c.num("shot_speed", 900.0) if me else 0)
            aim = f" {p[0]:.0f} {p[1]:.0f}"
        if c.spec.fire in ("hold_key", "tap_key"):
            if c.spec.fire == "hold_key" or self.tick % 2:
                held.append(k["fire"])
            if held:
                return "hold " + "+".join(held) + aim
            return ("move" + aim) if aim else "release"
        return "hold " + "+".join(held + ["Mouse"]) + (aim or " 500 300")


class Flappy(Skill):
    doc = "one-button flyer: each press gives an upward kick, gravity pulls down; flies through gaps between solid/bad obstacles; params: bias (aim offset in grid units, + is lower)"

    def __init__(self):
        super().__init__()
        self.hist: deque = deque(maxlen=12)
        self.last_press = -1.0

    def act(self, c):
        self.tick += 1
        me, k = c.me, c.keys
        press = "click 500 500" if c.spec.fire in ("click", "hold_mouse") else f"tap {k.get('jump') or k['fire']}"
        walls = c.roles["solid"] + c.roles["bad"]
        if me is None:
            return press if self.tick % 3 == 0 else ""
        self.hist.append((c.t, me.y))
        vy = me.vy
        ahead = [w for w in walls if w.x + w.w / 2 > me.x - me.w and w.x - w.w / 2 < me.x + 420 and w.h > 25]
        target = 480.0
        if ahead:
            front = min(w.x - w.w / 2 for w in ahead)
            col = [w for w in ahead if w.x - w.w / 2 < front + 70]
            spans = sorted((max(0.0, w.y - w.h / 2), min(999.0, w.y + w.h / 2)) for w in col)
            free, y = [], 0.0
            for a, b in spans + [(999.0, 999.0)]:
                if a - y > me.h * 1.5:
                    free.append((y, a))
                y = max(y, b)
            if free:
                gap = max(free, key=lambda g: (g[1] - g[0]) - 0.3 * abs((g[0] + g[1]) / 2 - me.y))
                target = (gap[0] + gap[1]) / 2
        target += c.num("bias", 25.0)
        ahead_y = me.y + vy * (c.latency + 0.1) + 0.5 * c.num("gravity", 1500.0) * (c.latency + 0.1) ** 2
        if ahead_y > target and c.t - self.last_press > 0.19:
            self.last_press = c.t
            return press
        return ""


class Runner(Skill):
    doc = "auto-runner / side view: jump (or duck under high ones) as an obstacle reaches the player; params: jump_at (seconds before contact, default 0.35), hold_ms (default 200)"

    def __init__(self):
        super().__init__()
        self.until = 0.0

    def act(self, c):
        self.tick += 1
        me, k = c.me, c.keys
        jump = c.keys.get("jump") or (k["up"] if c.spec.fire == "none" else k["fire"])
        go = k["right"] if c.params.get("run") else ""
        rest = f"hold {go}" if go else "release"
        if me is None:
            me = Obj(200, 700, 40, 60, 9, (0, 0, 0))
        if c.t < self.until:
            return ""
        for o in sorted(c.roles["bad"] + c.roles["solid"], key=lambda o: o.x):
            gap = (o.x - o.w / 2) - (me.x + me.w / 2)
            if gap < -me.w or o.w > 400:
                continue
            v = max(80.0, -(o.vx - me.vx) if go else -o.vx)
            if gap / v < c.num("jump_at", 0.35) + c.latency:
                bottom, top = o.y + o.h / 2, o.y - o.h / 2
                if bottom < me.y and "down" in c.spec.keys:              # passes overhead
                    self.until = c.t + 0.4
                    return f"hold {k['down']} 400"
                if bottom < me.y - me.h or top > me.y + me.h:
                    continue
                self.until = c.t + 0.3
                return f"hold {'+'.join(x for x in (go, jump) if x)} {int(c.num('hold_ms', 200))}; {'hold ' + go if go else 'wait 50'}"
        return rest


class Platformer(Skill):
    doc = "side-view platformer: run toward goal/good (default right), jump at walls, hazards and when stuck; params: dir (1 right, -1 left), hold_ms (jump length, default 350)"

    def __init__(self):
        super().__init__()
        self.hist: deque = deque(maxlen=10)
        self.until, self.back_until, self.stuck = 0.0, 0.0, 0

    def act(self, c):
        self.tick += 1
        me, k = c.me, c.keys
        jump = k.get("jump") or (k["up"] if c.spec.fire != "none" else k["fire"])
        d = 1 if c.num("dir", 1) >= 0 else -1
        if me is None:
            return f"hold {k['right'] if d > 0 else k['left']}+{jump} 300; hold {k['right'] if d > 0 else k['left']} 200"
        self.hist.append(me.x)
        goals = c.roles["goal"] + c.roles["good"]
        if goals:
            g = min(goals, key=lambda o: abs(o.x - me.x) + 0.7 * abs(o.y - me.y))
            if abs(g.x - me.x) > 15:
                d = 1 if g.x > me.x else -1
        if c.t < self.back_until:
            d = -d
        go = k["right"] if d > 0 else k["left"]
        if c.t < self.until:
            return ""
        still = len(self.hist) == 10 and max(self.hist) - min(self.hist) < 6
        danger = any(0 < d * (o.x - me.x) < 60 + 0.45 * max(c.speed[0], 150) and abs(o.y - me.y) < me.h + o.h / 2
                     for o in c.roles["bad"])
        above = bool(goals) and g.y < me.y - 60 and abs(g.x - me.x) < 200
        if still or danger or above or self.tick % 9 == 0:
            self.stuck = self.stuck + 1 if still else 0
            if self.stuck >= 3:
                self.stuck, self.back_until = 0, c.t + 0.8
            self.until = c.t + 0.45
            return f"hold {go}+{jump} {int(c.num('hold_ms', 350))}; hold {go}"
        return f"hold {go}"


class Steer(Skill):
    doc = "vehicle or ship that ROTATES with left/right and accelerates with up: drive toward goal/good, away from bad, optionally fire when lined up with shoot; params: brake (true to slow in turns)"

    def __init__(self):
        super().__init__()
        self.head = -math.pi / 2
        self.slow = 0

    def act(self, c):
        self.tick += 1
        me, k = c.me, c.keys
        if me is None:
            return f"hold {k['up']}+{k['left'] if (self.tick // 6) % 2 else k['right']} 300; hold {k['up']}"
        sp = math.hypot(me.vx, me.vy)
        if sp > 40:
            self.head = math.atan2(me.vy, me.vx)
        self.slow = self.slow + 1 if sp < 20 else 0
        if self.slow > 10:
            self.slow = 0
            return f"hold {k['down']}+{k['left']} 600; hold {k['up']}"
        fx = fy = 0.0
        tg = c.roles["goal"] + c.roles["good"] + c.roles["shoot"]
        if tg:
            g = min(tg, key=lambda o: math.hypot(o.x - me.x, o.y - me.y))
            n = math.hypot(g.x - me.x, g.y - me.y) or 1.0
            fx, fy = (g.x - me.x) / n, (g.y - me.y) / n
        for o in c.roles["bad"] + c.roles["solid"]:
            dx, dy = me.x - o.x, me.y - o.y
            n = math.hypot(dx, dy) or 1.0
            if n < 260:
                w = 1.6 * (1 - n / 260)
                fx, fy = fx + w * dx / n, fy + w * dy / n
        err = (math.atan2(fy, fx) - self.head + math.pi) % (2 * math.pi) - math.pi if fx or fy else 0.0
        held = [k["up"]] if abs(err) < 1.0 or not c.params.get("brake") else []
        if abs(err) > 0.15:
            held.append(k["right"] if err > 0 else k["left"])
        if c.spec.fire in ("hold_key", "tap_key") and c.roles["shoot"] and abs(err) < 0.35 and self.tick % 2:
            held.append(k["fire"])
        return "hold " + "+".join(held) if held else "release"


class Paddle(Skill):
    doc = "paddle / catcher along one axis: be where the good object (ball, falling item) will cross the paddle, with wall bounces"

    def __init__(self):
        super().__init__()
        self.sent = (0, 0.0)                             # direction and length (s) of the last pulse

    def act(self, c):
        self.tick += 1
        me, k = c.me, c.keys
        pointer = c.spec.move in ("pointer", "pointer_x")
        if me is None:
            me = Obj(500, 900, 120, 20, 9, (0, 0, 0))
        side = c.spec.move == "ud"
        pos, vel, tpos, tvel = ("y", "vy", "x", "vx") if side else ("x", "vx", "y", "vy")
        best, eta = None, 9.0
        for o in c.roles["good"] + c.roles["goal"]:
            v, gap = getattr(o, tvel), getattr(me, tpos) - getattr(o, tpos)
            t = gap / v if abs(v) > 20 and gap * v > 0 else 4.0 + abs(gap) / 1000
            if t < eta:
                best, eta = o, t
        if best is None:
            return "release" if not pointer else ""
        x = getattr(best, pos) + getattr(best, vel) * min(eta, 3.0) * (eta < 4)
        x = abs(x) % 1998
        x = 1998 - x if x > 999 else x
        if pointer:
            return f"move {x:.0f} {me.y:.0f}"
        speed = c.speed[1 if side else 0] or 500.0
        # the last pulse landed about 50 ms before this picture; the rest of it is still to come
        now = getattr(me, pos) + self.sent[0] * speed * min(0.15, max(0.0, self.sent[1] - 0.05))
        span = max(8.0, 0.12 * (me.h if side else me.w))
        off = x - now
        if abs(off) < span:
            self.sent = (0, 0.0)
            return "release"
        neg, posk = (k["up"], k["down"]) if side else (k["left"], k["right"])
        ms = max(50, round(abs(off) / speed * 20) * 50)
        self.sent = (1 if off > 0 else -1, min(ms, 200) / 1000.0)
        key = posk if off > 0 else neg
        return f"hold {key}" if ms > 220 else f"hold {key} {ms}"     # exact pulses: whole grid points overshoot


class Rhythm(Skill):
    doc = "lanes: press a lane's key when its note (good) reaches the hit line; params: line (0-999 position), axis (\"y\" falling or \"x\" sideways), lanes ([[centre, \"key\"], ...])"

    def __init__(self):
        super().__init__()
        self.done: dict[int, float] = {}

    def act(self, c):
        self.tick += 1
        line, axis = c.num("line", 850.0), c.params.get("axis", "y")
        a, va, b = ("y", "vy", "x") if axis != "x" else ("x", "vx", "y")
        lanes = [(float(p), str(q)) for p, q in c.params.get("lanes") or [] if isinstance(p, (int, float))]
        hits = []
        for o in c.roles["good"]:
            v = getattr(o, va)
            if abs(v) < 30 or not lanes:
                continue
            eta = (line - getattr(o, a)) / v
            if c.latency * 0.6 <= eta <= c.latency + 0.22 and c.t - self.done.get(o.id, -9) > 0.6:
                self.done[o.id] = c.t
                hits.append((eta, min(lanes, key=lambda l: abs(l[0] - getattr(o, b)))[1]))
        if not hits:
            return ""
        out, now = [], c.latency
        for eta, key in sorted(hits):
            if eta - now > 0.04:
                out.append(f"wait {int((eta - now) * 1000)}")
                now = eta
            out.append(f"tap {key}")
            now += 0.15
        return "; ".join(out)


class Clicker(Skill):
    doc = "fast clicking on the main button, visiting upgrade buttons in turn; params: main ([x,y]), buttons ([[x,y], ...])"

    def act(self, c):
        self.tick += 1
        xy = lambda p: f"{max(0, min(999, float(p[0]))):.0f} {max(0, min(999, float(p[1]))):.0f}"
        try:
            main = xy(c.params["main"]) if c.params.get("main") else None
            btn = [xy(p) for p in c.params.get("buttons") or []]
        except (TypeError, ValueError, IndexError, KeyError):
            main, btn = None, []
        if self.tick % 5 != 1:
            return ""                                 # one-second programs
        i = self.tick // 5
        parts = [f"clicks {main} 8"] if main else []
        if btn:
            parts.append(f"click {btn[i % len(btn)]}")
        return "; ".join(parts) or f"click {500 + 60 * (i % 3 - 1)} 500"


class Cycle(Skill):
    doc = "repeat a fixed list of commands (2048-like slides, timed loops); params: commands ([\"tap ArrowDown\", \"tap ArrowLeft\", ...]), every (seconds, default 0.2)"

    def __init__(self):
        super().__init__()
        self.i, self.next = 0, 0.0

    def act(self, c):
        cmds = [str(x) for x in c.params.get("commands") or [] if isinstance(x, str)]
        if not cmds or c.t < self.next:
            return ""
        self.next = c.t + max(0.2, c.num("every", 0.2)) - 0.05
        self.i += 1
        return cmds[(self.i - 1) % len(cmds)]


SKILLS: dict[str, type[Skill]] = {"avoid_collect": AvoidCollect, "arena": Arena, "flappy": Flappy, "runner": Runner,
                                  "platformer": Platformer, "steer": Steer, "paddle": Paddle, "rhythm": Rhythm,
                                  "clicker": Clicker, "cycle": Cycle}
MENU = "\n".join(f"  {n}: {s.doc}" for n, s in SKILLS.items())
