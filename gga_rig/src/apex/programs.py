"""The command language models and controllers speak, and its compiler to one harness Action.

  tap KEY [N] | hold KEYS [MS] | hold KEYS+Mouse X Y [MS] | click X Y | rclick X Y | clicks X Y N
  move X Y [MS] | drag X1 Y1 X2 Y2 [MS] | scroll X Y DY | wait MS | type TEXT          joined by ";"

Coordinates are 0-999 over the game area (`box`, page pixels). A final `hold`/`move` without MS
stays held until the next reply. Everything becomes one `sequence` of whole frames (50 ms).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FRAME_MS = 50
MAX_STEPS = 200
_ALIAS = {
    "space": "Space", "spacebar": "Space", "enter": "Enter", "return": "Enter", "esc": "Escape",
    "escape": "Escape", "tab": "Tab", "shift": "Shift", "ctrl": "Control", "control": "Control",
    "alt": "Alt", "backspace": "Backspace", "delete": "Delete", "up": "ArrowUp", "down": "ArrowDown",
    "left": "ArrowLeft", "right": "ArrowRight", "arrowup": "ArrowUp", "arrowdown": "ArrowDown",
    "arrowleft": "ArrowLeft", "arrowright": "ArrowRight", "pageup": "PageUp", "pagedown": "PageDown",
    "home": "Home", "end": "End",
}
_LMB = {"mouse", "lmb", "leftmouse", "mouseleft", "click"}
_RMB = {"rmb", "rightmouse", "mouseright"}
_NUM = re.compile(r"^-?\d+(\.\d+)?$")
VERBS = ("tap", "press", "hold", "click", "rclick", "clicks", "move", "drag", "scroll", "wait", "type", "release")


def norm_key(tok: str) -> str | None:
    t = tok.strip().strip("'\"`")
    if len(t) == 1 and "!" <= t <= "~":
        return t.lower()
    low = t.lower()
    if low in _ALIAS:
        return _ALIAS[low]
    if re.fullmatch(r"key[a-z]", low):
        return low[3]
    if re.fullmatch(r"digit[0-9]", low):
        return low[5]
    if re.fullmatch(r"f([1-9]|1[0-2])", low):
        return low.upper()
    return None


@dataclass
class Op:
    verb: str
    keys: tuple[str, ...] = ()
    buttons: tuple[str, ...] = ()
    x: float | None = None
    y: float | None = None
    x2: float | None = None
    y2: float | None = None
    n: int = 1
    ms: int | None = None
    text: str = ""


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _coord(tok: str) -> float:
    return _clamp(float(tok), 0.0, 999.0)


def parse(text: str, limit: int = 24) -> list[Op]:
    """Ops of the first line that holds commands; [] when nothing is usable. Bad parts are dropped."""
    if not text:
        return []
    for line in str(text).splitlines():
        line = re.sub(r"^\s*(ACT|COMMANDS?)\s*:\s*", "", line.strip().strip("`"), flags=re.I)
        ops = [op for part in line.split(";") if (op := _parse_one(part)) is not None][:limit]
        if ops:
            return ops
    return []


_LOOSE = re.compile(r"^(?:[-*\u2022]\s+|\d+[.)]\s+)?(click|rclick|clicks|move|drag|scroll|hold|tap|press|wait)\b(.*)$", re.I | re.S)


def _tidy(part: str) -> str:
    """How models really write it: "- click(500, 300)", "hold a 500ms", "wait 1.5s"."""
    m = _LOOSE.match(part.strip().strip("`"))
    if not m:
        return part
    verb, rest = m.groups()
    rest = re.sub(r"(\d+(?:\.\d+)?)\s*s(?:ec(?:onds?)?)?\b", lambda k: str(round(float(k[1]) * 1000)), rest, flags=re.I)
    rest = re.sub(r"(\d)\s*ms\b", r"\1", rest, flags=re.I)
    if verb.lower() not in ("tap", "press", "hold") or "(" in rest:
        rest = re.sub(r"[(),]", " ", rest)
    else:
        rest = re.sub(r"(\d)\s*,\s*(?=\d)", r"\1 ", rest)
    return f"{verb} {rest.strip()}"


def _parse_one(part: str) -> Op | None:
    part = _tidy(part)
    part = part.strip().rstrip(".")
    if not part:
        return None
    verb, _, rest = part.partition(" ")
    verb = verb.lower()
    if verb not in VERBS:
        return None
    if verb == "type":
        return Op("type", text=rest.strip().strip("'\"")[:40]) if rest.strip() else None
    toks = [t for t in re.split(r"[\s,()]+", rest) if t] or [t for t in [rest.strip()] if len(t) == 1]
    nums = [t for t in toks if _NUM.match(t)]
    try:
        if verb in ("tap", "press"):
            if not toks:
                return None
            keys = tuple(k for t in toks[0].split("+") if (k := norm_key(t)))
            n = int(float(toks[1])) if len(toks) > 1 and _NUM.match(toks[1]) else 1
            return Op("tap", keys=keys, n=int(_clamp(n, 1, 40))) if keys else None
        if verb == "hold":
            if not toks:
                return None
            keys, buttons = [], []
            for t in toks[0].split("+"):
                if t.lower() in _LMB:
                    buttons.append("left")
                elif t.lower() in _RMB:
                    buttons.append("right")
                elif (k := norm_key(t)) and k not in keys:
                    keys.append(k)
            if not keys and not buttons:
                return None
            nums = [t for t in toks[1:] if _NUM.match(t)]
            op = Op("hold", keys=tuple(keys[:7]), buttons=tuple(buttons))
            if len(nums) >= 2:
                op.x, op.y = _coord(nums[0]), _coord(nums[1])
                nums = nums[2:]
            if nums:
                op.ms = int(_clamp(float(nums[0]), 50, 8000))
            return op
        if verb in ("click", "rclick", "clicks"):
            if len(nums) < 2:
                return None
            n = int(float(nums[2])) if verb == "clicks" and len(nums) > 2 else (10 if verb == "clicks" else 1)
            return Op("click", x=_coord(nums[0]), y=_coord(nums[1]), n=int(_clamp(n, 1, 60)),
                      buttons=("right",) if verb == "rclick" else ("left",))
        if verb == "move":
            if len(nums) < 2:
                return None
            return Op("move", x=_coord(nums[0]), y=_coord(nums[1]),
                      ms=int(_clamp(float(nums[2]), 50, 8000)) if len(nums) > 2 else None)
        if verb == "drag":
            if len(nums) < 4:
                return None
            c = [_coord(v) for v in nums[:4]]
            return Op("drag", x=c[0], y=c[1], x2=c[2], y2=c[3],
                      ms=int(_clamp(float(nums[4]), 100, 4000)) if len(nums) > 4 else 400)
        if verb == "scroll":
            if len(nums) < 3:
                return None
            return Op("scroll", x=_coord(nums[0]), y=_coord(nums[1]), n=int(_clamp(float(nums[2]), -3000, 3000)))
        if verb == "wait":
            return Op("wait", ms=int(_clamp(float(nums[0]) if nums else 200, 50, 8000)))
        if verb == "release":
            return Op("wait", ms=50)
    except (ValueError, IndexError):
        return None
    return None


@dataclass
class Compiled:
    tool: str
    params: dict = field(default_factory=dict)
    timed_ms: int = 0          # the part that should play before it is replaced
    pointer: tuple[int, int] | None = None


class Compiler:
    def __init__(self, width: int, height: int, box: tuple[int, int, int, int] | None = None):
        self.W, self.H = int(width), int(height)
        self.box = box or (0, 0, self.W, self.H)

    def px(self, x: float, y: float) -> tuple[int, int]:
        x0, y0, x1, y1 = self.box
        return (int(_clamp(round(x0 + (x + 0.5) * (x1 - x0) / 1000.0), 0, self.W - 1)),
                int(_clamp(round(y0 + (y + 0.5) * (y1 - y0) / 1000.0), 0, self.H - 1)))

    def grid(self, px: float, py: float) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        return (_clamp((px - x0) * 1000.0 / max(1, x1 - x0), 0, 999), _clamp((py - y0) * 1000.0 / max(1, y1 - y0), 0, 999))

    def compile(self, ops: list[Op]) -> Compiled:
        if not ops:
            return Compiled("skip")
        if len(ops) == 1 and ops[0].verb == "scroll" and ops[0].n:
            x, y = self.px(ops[0].x, ops[0].y)
            return Compiled("scroll", {"x": x, "y": y, "dy": ops[0].n}, 100, (x, y))
        steps: list[dict] = []
        ptr = None

        def add(keys=(), buttons=(), xy=None, frames=1):
            s = {"keys": list(keys), "buttons": list(buttons), "duration_frames": int(frames)}
            if xy is not None:
                s["x"], s["y"] = xy
            steps.append(s)

        fr = lambda ms: max(1, round(ms / FRAME_MS))
        open_end = False
        for i, op in enumerate(ops):
            last = i == len(ops) - 1
            if op.verb == "tap":
                for _ in range(op.n):
                    add(op.keys, frames=2)
                    add(frames=1)
            elif op.verb == "hold":
                xy = self.px(op.x, op.y) if op.x is not None else None
                if op.buttons and xy is not None and xy != ptr:
                    add(op.keys, xy=xy, frames=1)          # move first: press lands on the target
                ptr = xy or ptr
                if op.ms is None and last:
                    add(op.keys, op.buttons, xy, 0)
                    open_end = True
                else:
                    add(op.keys, op.buttons, xy, fr(op.ms or 300))
            elif op.verb == "click":
                xy = self.px(op.x, op.y)
                if xy != ptr:
                    add(xy=xy, frames=1)
                ptr = xy
                for _ in range(op.n):
                    add(buttons=op.buttons, xy=xy, frames=1)
                    add(xy=xy, frames=1)
            elif op.verb == "move":
                ptr = self.px(op.x, op.y)
                if op.ms is None and last:
                    add(xy=ptr, frames=0)
                    open_end = True
                else:
                    add(xy=ptr, frames=fr(op.ms or 100))
            elif op.verb == "drag":
                a, b = self.px(op.x, op.y), self.px(op.x2, op.y2)
                add(xy=a, frames=1)
                add(buttons=("left",), xy=a, frames=2)
                n = max(3, fr(op.ms))
                for k in range(1, n + 1):
                    add(buttons=("left",), xy=(round(a[0] + (b[0] - a[0]) * k / n), round(a[1] + (b[1] - a[1]) * k / n)))
                add(buttons=("left",), xy=b, frames=2)
                add(xy=b, frames=1)
                ptr = b
            elif op.verb == "wait":
                add(frames=fr(op.ms))
            elif op.verb == "type":
                for ch in op.text:
                    k = "Space" if ch == " " else ch.lower()
                    add((("Shift", k) if ch.isupper() else (k,)), frames=1)
                    add(frames=1)
        if not steps:
            return Compiled("skip")
        steps = steps[:MAX_STEPS - 1]
        if not open_end:
            add(frames=0)                                  # end with everything released
        timed = sum(s["duration_frames"] for s in steps) * FRAME_MS
        return Compiled("sequence", {"steps": steps}, timed, ptr)


def fmt(ops: list[Op]) -> str:
    out = []
    for o in ops:
        if o.verb == "tap":
            out.append(f"tap {'+'.join(o.keys)}" + (f" {o.n}" if o.n > 1 else ""))
        elif o.verb == "hold":
            names = list(o.keys) + (["Mouse"] if "left" in o.buttons else []) + (["RMB"] if "right" in o.buttons else [])
            out.append(f"hold {'+'.join(names)}" + (f" {o.x:.0f} {o.y:.0f}" if o.x is not None else "")
                       + (f" {o.ms}" if o.ms else ""))
        elif o.verb == "click":
            v = "rclick" if o.buttons == ("right",) else "click" if o.n == 1 else "clicks"
            out.append(f"{v} {o.x:.0f} {o.y:.0f}" + (f" {o.n}" if o.n > 1 else ""))
        elif o.verb == "move":
            out.append(f"move {o.x:.0f} {o.y:.0f}" + (f" {o.ms}" if o.ms else ""))
        elif o.verb == "drag":
            out.append(f"drag {o.x:.0f} {o.y:.0f} {o.x2:.0f} {o.y2:.0f}")
        elif o.verb == "scroll":
            out.append(f"scroll {o.x:.0f} {o.y:.0f} {o.n}")
        elif o.verb == "wait":
            out.append(f"wait {o.ms}")
        elif o.verb == "type":
            out.append(f"type {o.text}")
    return "; ".join(out)
