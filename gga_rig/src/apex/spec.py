"""The coach's machine-readable reading of a game: controls + what each kind of object means.

This is the bridge between a slow model that understands and fast code that acts: the model
labels colours/sizes with roles once, code finds and tracks those objects at 5 Hz.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import programs
from .vision import Eyes, Obj, find_color

ROLES = ("me", "good", "bad", "shoot", "goal", "solid")
MOVES = ("none", "lr", "ud", "dirs4", "dirs8", "pointer", "pointer_x")
FIRES = ("none", "hold_key", "tap_key", "hold_mouse", "click")

FORMAT = '''{"mode": "skill" | "code" | "actor" | "turns",
 "skills": [{"name": "...", "params": {}}, ...] (best first, 1 to 3, for mode skill),
 "move": "none" | "lr" | "ud" | "dirs4" | "dirs8" | "pointer" | "pointer_x",
 "keys": {"left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown", "fire": "Space"},
 "fire": "none" | "hold_key" | "tap_key" | "hold_mouse" | "click",
 "aim": true if the pointer aims,
 "roles": [{"role": "me|good|bad|shoot|goal|solid", "name": "...", "rgb": [r,g,b], "tol": 30, "min": 4, "max": 200, "moving": true|false|null}],
 "start": "command that starts the game", "restart": "command after a game over",
 "score": number or null, "score_box": [x0,y0,x1,y1] or null, "ended": true if a run is over or a menu shows}'''


@dataclass
class Role:
    role: str
    rgb: tuple[int, int, int]
    tol: int = 30
    min: float = 2
    max: float = 400
    moving: bool | None = None
    name: str = ""


@dataclass
class GameSpec:
    mode: str = "actor"
    move: str = "none"
    keys: dict[str, str] = field(default_factory=dict)
    fire: str = "none"
    aim: bool = False
    roles: list[Role] = field(default_factory=list)
    skills: list[tuple[str, dict]] = field(default_factory=list)
    start: str = ""
    restart: str = ""
    score: float | None = None
    score_box: tuple[float, float, float, float] | None = None
    ended: bool = False

    @property
    def can_reflex(self) -> bool:
        kinds = {r.role for r in self.roles}
        return (self.move != "none" and bool(kinds & {"good", "bad", "goal"})) or (
            self.fire != "none" and "shoot" in kinds)


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:[.,]\d+)*", str(v))
    return float(m.group(0).replace(",", "")) if m else None


def extract_json(text: str) -> dict | None:
    """The last balanced {...} in a reply that parses as JSON."""
    best = None
    for m in re.finditer(r"\{", text or ""):
        depth, in_str, esc = 0, False, False
        for i in range(m.start(), len(text)):
            c = text[i]
            if in_str:
                esc = c == "\\" and not esc
                if c == '"' and not esc:
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        d = json.loads(text[m.start():i + 1])
                        if isinstance(d, dict) and (best is None or len(d) >= len(best)):
                            best = d
                    except ValueError:
                        pass
                    break
    return best


def parse_spec(data: dict | None) -> GameSpec | None:
    """A tolerant reading: wrong fields fall back to their defaults, never raise."""
    if not isinstance(data, dict):
        return None
    s = GameSpec()
    s.mode = data.get("mode") if data.get("mode") in ("skill", "code", "actor", "turns") else "actor"
    from .skills import SKILLS
    for k in data.get("skills") if isinstance(data.get("skills"), list) else []:
        name, par = (k.get("name"), k.get("params")) if isinstance(k, dict) else (k, None)
        if name in SKILLS and name not in [n for n, _ in s.skills]:
            s.skills.append((name, par if isinstance(par, dict) else {}))
    s.move = data.get("move") if data.get("move") in MOVES else "none"
    s.fire = data.get("fire") if data.get("fire") in FIRES else "none"
    s.aim, s.ended = bool(data.get("aim")), data.get("ended") is True
    if isinstance(data.get("keys"), dict):
        s.keys = {str(k).lower(): nk for k, v in data["keys"].items() if v and (nk := programs.norm_key(str(v)))}
    for r in data.get("roles") if isinstance(data.get("roles"), list) else []:
        try:
            rgb = tuple(int(max(0, min(255, float(v)))) for v in r["rgb"][:3])
            if r.get("role") in ROLES and len(rgb) == 3:
                s.roles.append(Role(r["role"], rgb, int(max(8, min(80, _num(r.get("tol")) or 30))),
                                    _num(r.get("min")) or 2, _num(r.get("max")) or 400,
                                    r.get("moving") if isinstance(r.get("moving"), bool) else None,
                                    str(r.get("name", ""))[:30]))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            continue
    for f in ("start", "restart"):
        v = data.get(f)
        if isinstance(v, str) and programs.parse(v):
            setattr(s, f, v)
    s.score = _num(data.get("score"))
    b = data.get("score_box")
    if isinstance(b, (list, tuple)) and len(b) == 4 and all(_num(v) is not None for v in b):
        x0, y0, x1, y1 = (max(0.0, min(999.0, _num(v))) for v in b)
        if x1 - x0 > 4 and y1 - y0 > 4:
            s.score_box = (x0, y0, x1, y1)
    return s


def label(spec: GameSpec, eyes: Eyes) -> dict[str, list[Obj]]:
    """Objects of the current view by role. Velocities come from the matching track when there is one."""
    out: dict[str, list[Obj]] = {r: [] for r in ROLES}
    if eyes.view is None:
        return out
    me = eyes.tracker.me()
    for r in spec.roles:
        for o in find_color(eyes.view, r.rgb, r.tol):
            size = max(o.w, o.h)
            if not (r.min <= size <= r.max):
                continue
            near = min(eyes.objects, key=lambda b: abs(b.x - o.x) + abs(b.y - o.y), default=None)
            if near is not None and abs(near.x - o.x) + abs(near.y - o.y) < 25:
                o.vx, o.vy, o.id, o.static, o.age = near.vx, near.vy, near.id, near.static, near.age
            if r.moving is True and o.static:
                continue
            o.role = r.role
            out[r.role].append(o)
    if out["me"]:
        if me is not None:                       # several blobs of the player's colour: the controlled one
            out["me"].sort(key=lambda o: abs(o.x - me.x) + abs(o.y - me.y))
        out["me"] = out["me"][:1]
    elif me is not None:
        out["me"] = [me]
    if out["me"]:                                # the player's own pixels are neither good nor bad
        m = out["me"][0]
        for k in ("good", "bad", "shoot", "goal"):
            out[k] = [o for o in out[k] if not (abs(o.x - m.x) < m.w * 0.4 and abs(o.y - m.y) < m.h * 0.4)]
    return out
