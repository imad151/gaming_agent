"""Scripted probe used to verify the open-game integrations (does the start input work, does the
score reader follow the on-screen score?). Not a competitive agent.

  GGA_PROBE=<id> [GGA_PROBE_OUT=<dir>] python scripts/play.py --agent agents/probes/probe_agent.py --games <id> --minutes 0.5

scripts.json: {"<id>": {"start": [step...], "loop": [step...]}}. A step is [tool, params] with the
official tool names, or ["rand", {"keys": [...], "hold": [lo, hi], "clicks": [x0, y0, x1, y1],
"p_click": 0.5, "drag": false}] for one random action. "start" plays once, then "loop" repeats. Each step waits for the
previous one's program to end. Frames are saved every 2 s of game time in GGA_PROBE_OUT.
"""
import json
import os
import random
from pathlib import Path

from gga.protocol import Action

HERE = Path(__file__).resolve().parent


class Agent:
    def __init__(self):
        self.script = json.loads((HERE / "scripts.json").read_text(encoding="utf-8"))[os.environ["GGA_PROBE"]]
        self.out = Path(os.environ["GGA_PROBE_OUT"]) if os.environ.get("GGA_PROBE_OUT") else None
        if self.out:
            self.out.mkdir(parents=True, exist_ok=True)
        self.i, self.next_save, self.busy_until = 0, 0.0, 0.0
        self.rng = random.Random(int(os.environ.get("GGA_PROBE_SEED", "0")))
        self.every = float(os.environ.get("GGA_PROBE_EVERY", "2"))

    def rand(self, p):
        r = self.rng
        if p.get("clicks") and (not p.get("keys") or r.random() < p.get("p_click", 0.5)):
            x0, y0, x1, y1 = p["clicks"]
            x, y = r.randint(x0, x1), r.randint(y0, y1)
            if p.get("drag"):
                return Action("drag", {"x": x, "y": y, "x2": r.randint(x0, x1), "y2": r.randint(y0, y1), "hold_ms": 100})
            return Action("click", {"x": x, "y": y})
        return Action("press_key", {"key": r.choice(p["keys"]), "hold_ms": r.randint(*p.get("hold", [100, 400]))})

    def step(self, obs, tools):
        if self.out and obs.elapsed_s >= self.next_save:
            (self.out / f"t{obs.elapsed_s:06.1f}.jpg").write_bytes(obs.image)
            self.next_save += self.every
        if obs.program_left_s > 0.02 or obs.elapsed_s < self.busy_until:
            return Action("skip", {})
        start, loop = self.script.get("start", []), self.script.get("loop", [])
        if self.i < len(start):
            s = start[self.i]
        elif loop:
            s = loop[(self.i - len(start)) % len(loop)]
        else:
            return Action("skip", {})
        self.i += 1
        if s[0] == "sleep":
            self.busy_until = obs.elapsed_s + s[1]
            return Action("skip", {})
        self.busy_until = obs.elapsed_s + 0.35
        return self.rand(s[1]) if s[0] == "rand" else Action(s[0], dict(s[1]))
