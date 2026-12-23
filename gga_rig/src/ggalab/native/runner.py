"""Plays an official-contract agent (agent.py, `Agent.step(obs, tools) -> Action`) on a native
third-party game, in real time, and writes results in the official runner's layout:

  <out>/<game>/episode.json  steps.jsonl  final.jpg  game.log  [video.mp4]

Timing follows the official rules as far as a wall-clock runner can: a decision point every
4 frames (200 ms at 20 fps); a reply counts as received at the frame reached when it arrives
and takes effect at the first grid point after it; the next observation is that grid point.
Differences from Kaggle: the game is not paused or stepped (no lockstep), so capture and input
jitter apply; the agent runs in this process (a step over 90 s is replaced by skip).
"""
from __future__ import annotations

import collections
import importlib.util
import io
import json
import math
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Optional

from ggalab.native.drivers import make_driver
from ggalab.native.programs import FPS, WATCHDOG_S, HeldState, Program, compile_action
from ggalab.thirdparty.harness import COMP_DIR
from ggalab.thirdparty.registry import DEFAULT_STDOUT_RE, TPGame

GRID = 4
GRID_S = GRID / FPS
DECISION_LIMIT_S = 90.0
HISTORY_FRAMES = 8


def _harness_on_path() -> None:
    p = str(COMP_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)


def load_agent(path: Path):
    _harness_on_path()
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("ggalab_native_agent", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Agent()


class Scorer:
    """Best raw value seen, from the game's stdout (regex) or a file it writes."""

    def __init__(self, game: TPGame, folder: Path):
        self.cfg = game.score or {"source": "none"}
        self.minimize = (game.scoring or {}).get("direction") == "minimize"
        self.re = re.compile(self.cfg.get("regex") or DEFAULT_STDOUT_RE)
        self.file = folder / self.cfg["path"] if self.cfg.get("source") == "file" else None
        self.best: Optional[float] = None
        self.last: Optional[float] = None
        self.frozen = False                    # set when the episode's time is up

    def _offer(self, v: float) -> None:
        if self.frozen:
            return
        self.last = v
        if self.best is None or (v < self.best if self.minimize else v > self.best):
            self.best = v

    def on_stdout(self, line: str) -> None:
        if self.cfg.get("source") == "stdout":
            m = self.re.search(line)
            if m:
                self._offer(float(m.group(1)))

    def poll(self) -> None:
        if self.file is not None and self.file.exists():
            try:
                self._offer(float(self.file.read_text().strip().split()[-1]))
            except (ValueError, IndexError, OSError):
                pass

    def normalized(self, scoring: Optional[dict]) -> Optional[float]:
        if self.best is None or not scoring or "reference" not in scoring:
            return None
        ref, floor = float(scoring["reference"]), float(scoring.get("floor") or 0.0)
        if scoring.get("direction") == "minimize":
            frac = ref / self.best if self.best > 0 else 0.0
        else:
            frac = (self.best - floor) / (ref - floor) if ref > floor else 0.0
        return min(1.0, max(0.0, frac))


class Executor:
    """Plays programs against the driver on its own thread; tracks what is held."""

    def __init__(self, driver):
        self.d = driver
        self.held = HeldState()
        self.lock = threading.Lock()
        self.pending: list = []
        self.prog: Optional[Program] = None
        self.prog_t0 = 0.0
        self.watchdog_at: Optional[float] = None
        self.errors: list[str] = []
        self.stop = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _do(self, op: str, arg: Any) -> None:
        h = self.held
        try:
            with self.d.io_lock:
                if op == "key_down" and arg not in h.keys:
                    self.d.key(arg, True); h.keys.add(arg)
                elif op == "key_up" and arg in h.keys:
                    self.d.key(arg, False); h.keys.discard(arg)
                elif op == "btn_down" and arg not in h.buttons:
                    self.d.button(arg, True); h.buttons.add(arg)
                elif op == "btn_up" and arg in h.buttons:
                    self.d.button(arg, False); h.buttons.discard(arg)
                elif op == "move":
                    self.d.move(*arg); h.pointer = tuple(arg)
                elif op == "wheel":
                    self.d.wheel(*arg)
                elif op == "release_all":
                    self.release_all()
        except Exception as e:                    # an input failed: report like the harness
            self.errors.append(f"{op} {arg}: {e}")

    def release_all(self) -> None:
        for k in list(self.held.keys):
            self._do("key_up", k)
        for b in list(self.held.buttons):
            self._do("btn_up", b)

    def start(self, prog: Optional[Program]) -> Optional[dict]:
        """Replace the running program (skip: prog None, keep it). Returns 'replaced' info."""
        if prog is None:
            return None
        with self.lock:
            replaced = None
            if self.prog is not None and self.pending:
                rel = {(("key" if e.op == "key_up" else "btn"), e.arg) for e in self.pending
                       if e.op in ("key_up", "btn_up")}
                released = []
                for kind, name in sorted(rel):
                    if name in (self.held.keys if kind == "key" else self.held.buttons):
                        self._do("key_up" if kind == "key" else "btn_up", name)
                        released.append(name)
                replaced = {"tool": self.prog.tool, "released": released}
            now = time.monotonic()
            self.prog, self.prog_t0 = prog, now
            self.pending = [e for e in prog.events]
            self.watchdog_at = now + prog.end_t + WATCHDOG_S
            while self.pending and self.pending[0].t <= 0:
                e = self.pending.pop(0)
                self._do(e.op, e.arg)
            return replaced

    def left_s(self) -> float:
        if self.prog is None:
            return 0.0
        return max(0.0, self.prog_t0 + self.prog.end_t - time.monotonic())

    def _loop(self) -> None:
        while not self.stop:
            with self.lock:
                now = time.monotonic()
                while self.pending and self.prog_t0 + self.pending[0].t <= now:
                    e = self.pending.pop(0)
                    self._do(e.op, e.arg)
                if self.watchdog_at is not None and now >= self.watchdog_at:
                    self.release_all()
                    self.watchdog_at, self.prog = None, None
            time.sleep(0.005)


class Grabber:
    """Captures the window at 20 fps on its own thread: (frame_idx, elapsed_s, jpeg)."""

    def __init__(self, driver, t0: float, quality: int = 85, keep_video: bool = False):
        self.d, self.t0, self.q = driver, t0, quality
        self.frames: collections.deque = collections.deque(maxlen=FPS * 30)
        self.video: Optional[list] = [] if keep_video else None
        self.lock = threading.Lock()
        self.stop = False
        self.late = 0
        threading.Thread(target=self._loop, daemon=True).start()

    def grab_now(self) -> tuple[int, float, bytes]:
        el = time.monotonic() - self.t0
        with self.d.io_lock:
            img = self.d.capture()
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=self.q)
        item = (round(el * FPS), el, buf.getvalue())
        with self.lock:
            if not self.frames or self.frames[-1][0] < item[0]:
                self.frames.append(item)
                if self.video is not None:
                    self.video.append(item)
        return item

    def _loop(self) -> None:
        nxt = time.monotonic()
        while not self.stop:
            try:
                self.grab_now()
            except Exception:
                pass
            nxt += 1 / FPS
            delay = nxt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                self.late += 1
                nxt = time.monotonic()

    def between(self, after_frame: int, before_frame: int) -> list[tuple[int, float, bytes]]:
        with self.lock:
            return [f for f in self.frames if after_frame < f[0] < before_frame]


def _spread(items: list, n: int) -> list:
    if len(items) <= n:
        return items
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def play(game: TPGame, agent_path: Path, out_dir: Path, minutes: Optional[float] = None,
         agent=None, record: bool = False, published: bool = False) -> dict:
    _harness_on_path()
    from gga.protocol import Action, Observation, fallback_action, normalize_key, tools as make_tools, validate

    gdir = out_dir / game.id
    gdir.mkdir(parents=True, exist_ok=True)
    minutes = minutes or game.minutes
    budget = minutes * 60.0
    scorer = Scorer(game, game.folder)
    exe = game.executable()
    cmd = ([str(exe)] if exe.suffix.lower() != ".sh" else ["bash", str(exe)]) + list(game.args)
    driver = make_driver(cmd, exe.parent, tuple(game.viewport), scorer.on_stdout, gdir / "game.log")
    agent = agent or load_agent(agent_path)
    status, steps, relaunches = "ok", 0, 0
    steps_f = open(gdir / "steps.jsonl", "w")
    try:
        driver.start()
        w, h = driver.size
        tool_specs = make_tools(w, h)
        info_base = {"description": game.description, "controls": game.controls or "",
                     "width": w, "height": h, "fps": FPS, "grid_frames": GRID,
                     "watchdog_frames": int(WATCHDOG_S * FPS), "max_keys": 8, "max_steps": 200}
        if published:
            info_base.update(game_id=game.id, title=game.title, genre=game.genre)
        t0 = time.monotonic()
        grab = Grabber(driver, t0, keep_video=record)
        ex = Executor(driver)
        last_action: dict[str, Any] = {}
        prev_obs_frame = -1
        grid_frame = 0
        while True:
            # wait for the grid point, then observe it
            target = t0 + grid_frame / FPS
            time.sleep(max(0.0, target - time.monotonic()))
            el = time.monotonic() - t0
            if el >= budget:
                break
            if not driver.alive():                  # crashed / quit: relaunch, like the harness
                relaunches += 1
                if relaunches > 3:
                    status = "crashed"
                    break
                driver.close()
                driver.start()
                last_action = {**last_action, "dropped": [{"tool": None, "code": "relaunch",
                               "reason": "the game process exited and was started again"}]}
            scorer.poll()
            cur = grab.grab_now()
            recent = grab.between(cur[0] - GRID, cur[0]) + [cur]
            hist = _spread(grab.between(prev_obs_frame, recent[0][0]), HISTORY_FRAMES)
            obs = Observation(
                image=cur[2], elapsed_s=round(cur[1], 3), frame=cur[0],
                info={**info_base, "remaining_s": round(budget - cur[1], 2)},
                frames=[(round(e, 3), j) for _, e, j in recent[-GRID:]],
                history=[(round(e, 3), j) for _, e, j in hist],
                held={"keys": sorted(ex.held.keys), "buttons": sorted(ex.held.buttons),
                      "pointer": list(ex.held.pointer) if ex.held.pointer else None},
                program_left_s=round(ex.left_s(), 3), last_action=last_action, program=[])
            prev_obs_frame = cur[0]

            handout = time.monotonic()
            box: dict[str, Any] = {}

            def call():
                try:
                    box["a"] = agent.step(obs, tool_specs)
                except Exception as e:
                    box["e"] = e
                    box["tb"] = traceback.format_exc()
            th = threading.Thread(target=call, daemon=True)
            th.start()
            th.join(DECISION_LIMIT_S)
            arrived = time.monotonic()
            notice = None
            if th.is_alive():
                act, notice = fallback_action(), "decision_timeout"
            elif "e" in box:
                act, notice = fallback_action(), "agent_exception"
                (gdir / "agent_errors.log").open("a").write(box["tb"] + "\n")
            else:
                act = box["a"]
            recv_frame = math.ceil((arrived - t0) * FPS)
            grid_frame = (recv_frame // GRID + 1) * GRID          # first grid point after it
            time.sleep(max(0.0, t0 + grid_frame / FPS - time.monotonic()))

            ok, err, replaced = True, None, None
            try:
                params = validate(act.tool, act.params, w, h)
                prog = compile_action(act.tool, params, ex.held, norm_key=normalize_key)
                replaced = ex.start(prog)
            except Exception as e:
                ok, err = False, str(e)
            last_action = {"tool": act.tool, "ok": ok, "error": err, "received_frame": recv_frame,
                           "frame": grid_frame, "wall_latency_s": round(arrived - handout, 4)}
            if replaced:
                last_action["replaced"] = replaced
            if ex.errors:
                last_action["dropped"] = [{"tool": act.tool, "code": "input_failed", "reason": e}
                                          for e in ex.errors]
                ex.errors.clear()
            if notice:
                last_action["notice"] = notice
            steps += 1
            steps_f.write(json.dumps({"step": steps, "frame": grid_frame, "tool": act.tool,
                                      "params": act.params, "meta": getattr(act, "meta", {}),
                                      "ok": ok, "error": err, "latency_s": last_action["wall_latency_s"],
                                      "score": scorer.last}) + "\n")
        scorer.poll()
        scorer.frozen = True                        # nothing after the budget counts
        grab.stop = ex.stop = True
        ex.release_all()
        final = grab.grab_now() if driver.alive() else (grab.frames[-1] if grab.frames else None)
        if final:
            (gdir / "final.jpg").write_bytes(final[2])
        if record and grab.video:
            _write_video(grab.video, gdir / "video.mp4")
        late = grab.late
    except Exception as e:
        status, late = f"error: {e}", 0
        traceback.print_exc()
    finally:
        steps_f.close()
        driver.close()
    scorer.poll()
    ep = {"game": game.id, "agent": str(agent_path), "minutes": minutes, "steps": steps,
          "status": status, "score": scorer.normalized(game.scoring) if steps else None,
          "raw_best": scorer.best if steps else None,
          "backend": "native", "render_stats": {"speed": 1.0, "late_captures": late,
                                                "relaunches": relaunches}}
    (gdir / "episode.json").write_text(json.dumps(ep, indent=2))
    return ep


def _write_video(frames, path: Path) -> None:
    try:
        import cv2
        import numpy as np
    except ImportError:
        return
    first = cv2.imdecode(np.frombuffer(frames[0][2], np.uint8), cv2.IMREAD_COLOR)
    h, w = first.shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (w, h))
    for _, _, j in frames:
        img = cv2.imdecode(np.frombuffer(j, np.uint8), cv2.IMREAD_COLOR)
        if img.shape[:2] != (h, w):
            img = cv2.resize(img, (w, h))
        vw.write(img)
    vw.release()
