"""Getting a game going and keeping it going: start inputs, stuck screens, game over, restarts."""
from __future__ import annotations

import re

import numpy as np

_WORDS = {"space": "Space", "spacebar": "Space", "enter": "Enter", "return": "Enter", "escape": "Escape", "esc": "Escape",
          "up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", "tab": "Tab", "shift": "Shift"}
_START = re.compile(r"\b(start|begin|play|launch|continue|any key|skip)\b", re.I)
_AGAIN = re.compile(r"\b(restart|again|retry|after (dying|death|a game over|a defeat|losing)|replay|new game)\b", re.I)
CLICKS = ["click 500 500", "click 500 600", "click 500 700", "click 500 420", "click 500 800", "click 330 600",
          "click 670 600", "click 500 330", "click 500 900"]


def commands_for(controls: str, pattern: re.Pattern) -> list[str]:
    """Inputs that the controls text ties to starting (or restarting), most likely first."""
    out: list[str] = []
    for s in re.split(r"(?<=[.;,])\s+|\bthen\b", controls or ""):
        if not pattern.search(s):
            continue
        low = s.lower()
        for w, k in _WORDS.items():
            if re.search(rf"\b(press|hit|tap|with|or|use)\b[^.;]*\b{w}\b", low) or re.fullmatch(rf"{w}\W*", low):
                out.append(f"tap {k}")
        if "any key" in low:
            out.append("tap Space")
        out += [f"tap {m.lower()}" for m in re.findall(r"\b(?:press|hit|or|tap)\s+['\"]?([A-Za-z])['\"]?(?![A-Za-z])", s, re.I)]
        if "click" in low or "button" in low or "mouse" in low:
            out += CLICKS
    return list(dict.fromkeys(out))


class Lifecycle:
    """States: "start" (leave the opening screen), "play", "over" (a run ended, get back in)."""
    START_S, OVER_S = 25.0, 12.0

    def __init__(self, controls: str, frozen_eps: float, frozen_steps: int):
        self.starts = commands_for(controls, _START)
        self.start_s = self.START_S
        if not self.starts:                # the brief names no start input: the game may be running already
            low = (controls or "").lower()
            keys = ["tap d", "tap s"] if "wasd" in low and "arrow" not in low else ["tap ArrowRight", "tap ArrowDown"]
            self.starts = ["tap Space", keys[0], CLICKS[0], keys[1], "tap Enter"] + CLICKS[1:]
            self.start_s = 6.0
        self.agains = commands_for(controls, _AGAIN) or self.starts
        self.eps, self.need = frozen_eps, frozen_steps
        self.state, self.since = "start", 0.0
        self.i = self.wait = 0
        self.still = 0
        self.ever_moved = False
        self.opening = None                # small view of the first screen
        self.worked: list[str] = []        # commands after which play began
        self.sent = ""
        self.hint = ""                     # the coach's start / restart command
        self.runs_ended = 0
        self.live = 0

    def _enter(self, state: str, t: float):
        self.state, self.since, self.i, self.wait, self.live = state, t, 0, 0, 0

    def mark_over(self, t: float) -> bool:
        """The coach (or the perception net) sees a game-over screen or menu."""
        if self.state != "play" or t - self.since < 2.0:
            return False
        self._enter("over", t)
        self.runs_ended += 1
        return True

    @staticmethod
    def _small(view):
        return view[::8, ::8].astype(np.int16)

    def observe(self, view, change: float, t: float, turns: bool) -> str:
        """"", "began" (play started) or "ended" (a run is over)."""
        if self.opening is None:
            self.opening = self._small(view)
        still = change <= self.eps
        self.still = self.still + 1 if still else 0
        self.live = 0 if still else self.live + 1
        if self.state == "play":
            self.ever_moved = self.ever_moved or change > 1.5e-3
            back = self.opening.shape == self._small(view).shape and self.runs_ended + t > 0 and t - self.since > 4 \
                and float((np.abs(self._small(view) - self.opening).max(-1) > 24).mean()) < 0.004
            if (self.still >= self.need and self.ever_moved and not turns) or (back and self.still >= 3):
                self._enter("over", t)
                self.runs_ended += 1
                return "ended"
            return ""
        away = self.opening.shape != self._small(view).shape or \
            float((np.abs(self._small(view) - self.opening).max(-1) > 24).mean()) > 0.03
        limit = self.start_s if self.state == "start" else self.OVER_S
        # play has begun when the screen left the opening picture, or keeps moving after our input
        if self.sent and self.wait <= 0 and ((away and self.state == "start") or self.live >= 6
                                             or (self.state == "over" and change > 0.02)):
            if self.sent not in self.worked:
                self.worked.insert(0, self.sent)
            self._enter("play", t)
            return "began"
        if t - self.since > limit:
            self._enter("play", t)             # give up the ritual: the policies (and the actor) take over
            return "began"
        return ""

    def mark_playing(self, t: float) -> bool:
        """The coach sees a running game although the start ritual is still going on."""
        if self.state == "play":
            return False
        self._enter("play", t)
        return True

    def command(self) -> str | None:
        """The next start / restart input; None between two inputs (the last one takes effect a turn late)."""
        if self.wait > 0:
            self.wait -= 1
            return None
        base = self.starts if self.state == "start" else self.agains + self.starts
        order = list(dict.fromkeys(([self.hint] if self.hint else []) + (self.worked if self.state == "over" else []) + base))
        self.sent = order[self.i % len(order)]
        self.i += 1
        self.wait = 3
        return self.sent
