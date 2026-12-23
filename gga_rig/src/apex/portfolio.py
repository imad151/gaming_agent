"""Choosing between policies inside one episode by their measured score.

The competition keeps the BEST reading of the episode, so weak trials cost only time: try the
candidates early, then spend the rest of the episode on the best one.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Arm:
    name: str
    kind: str                          # actor | skill | net | code
    payload: object = None
    prior: float = 0.0                 # the coach's belief; breaks ties and orders the first trials
    trials: list[tuple[float, float]] = field(default_factory=list)      # (reward, seconds)
    attempts: int = 0                  # trials started, scored or not
    dead: str = ""                     # why it was withdrawn
    per_run: bool | None = None        # unit of its trials: score per run, or per minute

    @property
    def mean(self) -> float:
        w = sum(s for _, s in self.trials)
        return sum(r * s for r, s in self.trials) / w if w else 0.0


class ScoreTrack:
    """Plausible score readings of the current run; tolerant of misreads."""

    def __init__(self):
        self.points: deque = deque(maxlen=400)       # (t, value) accepted, current run
        self.pending: deque = deque(maxlen=3)
        self.best = None
        self.reads = 0

    def new_run(self):
        self.points.clear()
        self.pending.clear()

    def add(self, t: float, v: float | None) -> bool:
        if v is None or not math.isfinite(v):
            return False
        self.reads += 1
        last = self.points[-1][1] if self.points else None
        jump = last is not None and (v < last * 0.5 - 5 or v > last * 4 + 200)
        if jump:                                      # believe a jump only when it repeats
            self.pending.append(v)
            if len(self.pending) < 2 or abs(self.pending[-1] - self.pending[-2]) > 0.2 * abs(v) + 5:
                return False
        self.pending.clear()
        self.points.append((t, float(v)))
        self.best = v if self.best is None else max(self.best, v)
        return True

    @property
    def last(self):
        return self.points[-1][1] if self.points else None

    def peak(self):
        return max((v for _, v in self.points), default=None)

    def gain(self, t0: float):
        """(score gained since t0, seconds covered) from readings, or None."""
        pts = [p for p in self.points if p[0] >= t0 - 1.0]
        return (pts[-1][1] - pts[0][1], pts[-1][0] - pts[0][0]) if len(pts) >= 2 and pts[-1][0] > pts[0][0] else None


class Portfolio:
    def __init__(self, explore_frac: float = 0.55, slice_s: float = 25.0, total_s: float = 600.0):
        self.explore_frac, self.slice_s, self.total_s = explore_frac, slice_s, total_s
        self.arms: dict[str, Arm] = {}
        self.current: str | None = None
        self.t0 = 0.0
        self.runs_end = False              # a run of this game has ended at least once
        self.log: list[str] = []

    def add(self, arm: Arm, switch: bool = False) -> None:
        old = self.arms.get(arm.name)
        if old is not None:
            arm.trials, arm.attempts, arm.per_run = old.trials, old.attempts, old.per_run
        self.arms[arm.name] = arm
        if self.current is None or switch:
            self.current = arm.name if switch else self.current

    def live(self) -> list[Arm]:
        return [a for a in self.arms.values() if not a.dead]

    def withdraw(self, name: str, why: str) -> None:
        if name in self.arms:
            self.arms[name].dead = why
            self.log.append(f"{name} withdrawn: {why}")
        if self.current == name:
            self.current = None

    def close_trial(self, t: float, score: ScoreTrack, ended: bool) -> None:
        """Book the running trial. Reward: the run's peak score when runs end, else score per minute;
        with no score reading, survival seconds (runs that end) or nothing."""
        arm = self.arms.get(self.current or "")
        dur = t - self.t0
        if arm is not None and dur >= 3.0:
            reward = None
            if ended:
                self.runs_end = True
                peak = score.peak()
                reward = peak if peak is not None else (dur if score.reads == 0 else None)
            else:
                g = score.gain(self.t0)
                if g is not None and g[1] >= 0.4 * dur:
                    reward = 60.0 * g[0] / g[1]
            if reward is not None:
                if ended and any(a.per_run is False for a in self.arms.values()):
                    for a in self.arms.values():           # rewards change unit: forget per-minute trials
                        a.trials.clear()
                        a.per_run = True
                if ended or not self.runs_end:
                    arm.per_run = ended
                    arm.trials.append((float(reward), dur))
                    self.log.append(f"{t:.0f}s {arm.name}: {'run' if ended else 'slice'} reward {reward:.1f} in {dur:.0f}s")
        self.t0 = t

    def choose(self, t: float) -> Arm | None:
        """The arm for the next trial."""
        arms = self.live()
        if not arms:
            self.current = None
            return None
        exploring = t < self.explore_frac * self.total_s
        fresh = [a for a in arms if not a.trials]
        tried = [a for a in arms if a.trials]
        if fresh and (exploring or not tried):
            pick = max(fresh, key=lambda a: (-a.attempts if exploring else 0, a.prior))
        else:
            tried = tried or arms
            spread = max((a.mean for a in tried), default=0) - min((a.mean for a in tried), default=0)
            n = sum(len(a.trials) for a in tried)
            c = 0.6 * (spread or 1.0) if exploring else 0.0
            pick = max(tried, key=lambda a: a.mean + c * math.sqrt(math.log(n + 1) / max(1, len(a.trials)))
                       + 1e-6 * a.prior)
        pick.attempts += 1
        self.current, self.t0 = pick.name, t
        return pick

    def slice_over(self, t: float) -> bool:
        """In games whose runs never end, trials are time slices, and only while there is a rival to test."""
        return (not self.runs_end and len(self.live()) > 1 and t - self.t0 >= self.slice_s
                and t < self.explore_frac * self.total_s)

    def report(self) -> str:
        rows = [f"{a.name}: " + (f"mean {a.mean:.1f} over {len(a.trials)} trial(s)" if a.trials else "untested")
                + (f" WITHDRAWN ({a.dead})" if a.dead else "") for a in self.arms.values()]
        return "\n".join(rows)
