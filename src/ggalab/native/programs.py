"""Turns an official Action (gga.protocol tools) into a timed program of low-level input events,
following the tool descriptions in gga/protocol.py as closely as a wall-clock runner can.

Pure Python (no OS calls), so it is unit-tested on any machine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

FPS = 20
FRAME_S = 1 / FPS
WATCHDOG_S = 10.0


@dataclass(order=True)
class Event:
    t: float                               # seconds after the program starts
    seq: int                               # tie-breaker: keep compile order
    op: str = field(compare=False)         # key_down key_up btn_down btn_up move wheel release_all
    arg: Any = field(compare=False, default=None)


@dataclass
class Program:
    tool: str
    events: list[Event]
    end_t: float                           # when its last step starts/ends (watchdog counts from here)

    @property
    def releases(self) -> set[tuple[str, str]]:
        """(kind, name) the program itself would release later: released early if it is replaced."""
        return {("key" if e.op == "key_up" else "btn", e.arg) for e in self.events if e.op in ("key_up", "btn_up")}


@dataclass
class HeldState:
    keys: set[str] = field(default_factory=set)
    buttons: set[str] = field(default_factory=set)
    pointer: Optional[tuple[int, int]] = None


def _dur(step: dict[str, Any]) -> float:
    if step.get("duration_frames") is not None:
        return step["duration_frames"] * FRAME_S
    return (step.get("duration_ms") or 0) / 1000.0


def compile_action(tool: str, p: dict[str, Any], held: HeldState,
                   norm_key=lambda k: k) -> Optional[Program]:
    """None for `skip` (the running program plays on)."""
    ev: list[Event] = []
    add = lambda t, op, arg=None: ev.append(Event(round(t, 4), len(ev), op, arg))
    btn = p.get("button") or "left"

    if tool == "skip":
        return None
    if tool == "click":
        add(0, "move", (p["x"], p["y"])); add(0, "btn_down", btn); add(FRAME_S, "btn_up", btn)
    elif tool == "move":
        add(0, "move", (p["x"], p["y"]))
    elif tool == "drag":
        x, y, x2, y2 = p["x"], p["y"], p["x2"], p["y2"]
        hold = (p.get("hold_ms") or 100) / 1000.0
        add(0, "move", (x, y)); add(0, "btn_down", btn)
        n = 0 if (x, y) == (x2, y2) else max(1, math.ceil(math.hypot(x2 - x, y2 - y) / 40))
        for i in range(1, n + 1):
            add(hold + (i - 1) * FRAME_S, "move", (round(x + (x2 - x) * i / n), round(y + (y2 - y) * i / n)))
        add(hold + n * FRAME_S, "btn_up", btn)
    elif tool == "scroll":
        add(0, "move", (p["x"], p["y"])); add(0, "wheel", (p.get("dx") or 0, p["dy"]))
    elif tool == "press_key":
        k = norm_key(p["key"])
        add(0, "key_down", k); add((p.get("hold_ms") or 100) / 1000.0, "key_up", k)
    elif tool == "hold_keys":
        ks = [norm_key(k) for k in p["keys"]]
        for k in ks:
            add(0, "key_down", k)
        for k in ks:
            add(p["duration_ms"] / 1000.0, "key_up", k)
    elif tool == "key_down":
        add(0, "key_down", norm_key(p["key"]))
    elif tool == "key_up":
        add(0, "key_up", norm_key(p["key"]))
    elif tool == "wait":
        if p.get("release_inputs"):
            add(0, "release_all")
    elif tool == "sequence":
        t, keys, buttons = 0.0, set(held.keys), set(held.buttons)
        for st in p["steps"]:
            want_k = {norm_key(k) for k in st.get("keys") or []}
            want_b = set(st.get("buttons") or [])
            for k in sorted(keys - want_k):
                add(t, "key_up", k)
            for b in sorted(buttons - want_b):
                add(t, "btn_up", b)
            if st.get("x") is not None:
                add(t, "move", (st["x"], st["y"]))
            for k in sorted(want_k - keys):
                add(t, "key_down", k)
            for b in sorted(want_b - buttons):
                add(t, "btn_down", b)
            keys, buttons = want_k, want_b
            t += _dur(st)
        return Program(tool, sorted(ev), t)
    else:
        raise ValueError(f"unknown tool {tool}")
    return Program(tool, sorted(ev), max((e.t for e in ev), default=0.0))
