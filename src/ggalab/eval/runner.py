"""Evaluation harness: plays an agent through a suite of games and writes results to disk.

Timing modes
  virtual : (default) the agent's real compute time is measured and the game advances by
            ceil(latency * fps) ticks while it "thinks"; frames in between are missed and the
            action lands late, as in the real-time competition. No sleeping, so fast games
            run faster than real time while a slow agent is still penalised.
  sync    : one tick per action, ignoring latency. Debugging and training only: it hides
            the real-time constraint.
--latency-scale multiplies measured latency (e.g. 0.5 to approximate the faster Kaggle GPU,
2.0 to stress-test).
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from ggalab import envs
from ggalab.agents.base import Agent
from ggalab.core import Action, ActionSpace, Observation, normalize_score

RUNS_DIR = envs.ROOT / "experiments" / "runs"


@dataclass
class EvalConfig:
    games: list[str]
    seconds: float = 60.0          # competition: 600
    seeds: list[int] = field(default_factory=lambda: [0])
    mode: str = "virtual"          # virtual | sync
    latency_scale: float = 1.0
    grid: int = 8                  # pointer grid of the action space
    record: bool = False           # write an mp4 per game (first seed only)
    tag: str = ""


@dataclass
class GameResult:
    game: str
    seed: int
    raw_score: float
    normalized: Optional[float]
    actions: int
    ticks: int
    missed_frac: float
    latency_ms_mean: float
    latency_ms_p95: float
    wall_s: float


def _to_action(out, space: ActionSpace, rng: np.random.Generator) -> Action:
    if isinstance(out, Action):
        return out
    if isinstance(out, np.ndarray):
        p = out.astype(np.float64)
        p = p / p.sum()
        return space[int(rng.choice(len(p), p=p))]
    return space[int(out)]


def play_game(agent: Agent, game_name: str, seed: int, cfg: EvalConfig, space: ActionSpace,
              rng: np.random.Generator, video_path: Optional[Path] = None) -> GameResult:
    game = envs.make(game_name)
    info = game.info()
    frame = game.reset(seed)
    if hasattr(agent, "bind"):
        agent.bind(game)
    agent.begin_game(info)

    total = int(cfg.seconds * info.fps)
    tick, prev, actions, lat = 0, None, 0, []
    writer = None
    if video_path is not None:
        import cv2
        writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), info.fps,
                                 (info.width, info.height))

    def advance(a):
        nonlocal frame, tick
        frame = game.tick(a)
        tick += 1
        if writer is not None:
            writer.write(frame[:, :, ::-1])

    t_start = time.perf_counter()
    while tick < total:
        obs = Observation(frame=frame, prev_frame=prev, t=tick / info.fps, frame_idx=tick, brief=info.brief)
        t0 = time.perf_counter()
        out = agent.act(obs)
        dt = (time.perf_counter() - t0) * cfg.latency_scale
        lat.append(dt)
        action = _to_action(out, space, rng)
        prev = frame
        if cfg.mode == "virtual":
            late = max(1, math.ceil(dt * info.fps))
            for _ in range(min(late, total - tick) - 1):
                advance(None)  # the game keeps running while the agent thinks
        if tick < total:
            advance(action)
        actions += 1
    wall = time.perf_counter() - t_start
    if writer is not None:
        writer.release()

    raw = game.raw_score
    bounds = envs.score_bounds(game_name, cfg.seconds)
    norm = normalize_score(raw, *bounds) if bounds else None
    agent.end_game(raw, norm)
    game.close()
    lat_ms = np.array(lat) * 1000
    return GameResult(game_name, seed, float(raw), norm, actions, total,
                      float(1 - actions / max(total, 1)),
                      float(lat_ms.mean()), float(np.percentile(lat_ms, 95)), wall)


def evaluate(agent: Agent, agent_spec: str, cfg: EvalConfig, out_root: Path = RUNS_DIR,
             verbose: bool = True) -> Path:
    names = envs.resolve(cfg.games)
    space = ActionSpace(grid=cfg.grid)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in agent.name)
    run_dir = out_root / f"{stamp}_{safe}{'_' + cfg.tag if cfg.tag else ''}"
    run_dir.mkdir(parents=True, exist_ok=True)

    results: list[GameResult] = []
    for seed in cfg.seeds:
        agent.setup(space, seed)  # one agent per seed-run; memory carries over across games
        rng = np.random.default_rng(seed + 10_000)
        for name in names:
            vid = run_dir / f"{name.replace('/', '_')}_s{seed}.mp4" if cfg.record and seed == cfg.seeds[0] else None
            r = play_game(agent, name, seed, cfg, space, rng, vid)
            results.append(r)
            if verbose:
                n = f"{r.normalized:.3f}" if r.normalized is not None else "  n/a"
                print(f"  {name:<22} seed={seed}  raw={r.raw_score:8.2f}  norm={n}  "
                      f"lat={r.latency_ms_mean:6.1f}ms  missed={r.missed_frac:5.1%}")

    with open(run_dir / "games.jsonl", "w") as f:
        for r in results:
            f.write(json.dumps(asdict(r)) + "\n")
    norms = [r.normalized for r in results if r.normalized is not None]
    per_game = {}
    for name in names:
        rs = [r for r in results if r.game == name]
        ns = [r.normalized for r in rs if r.normalized is not None]
        per_game[name] = {"raw": float(np.mean([r.raw_score for r in rs])),
                          "norm": float(np.mean(ns)) if ns else None}
    summary = {
        "agent": agent.name, "agent_spec": agent_spec, "time": stamp,
        "config": asdict(cfg), "games": names,
        "mean_normalized": float(np.mean(norms)) if norms else None,
        "uncalibrated_games": sorted({r.game for r in results if r.normalized is None}),
        "per_game": per_game,
        "latency_ms_mean": float(np.mean([r.latency_ms_mean for r in results])),
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    if verbose:
        m = summary["mean_normalized"]
        print(f"==> {agent.name}: mean normalized = {m if m is None else round(m, 4)}  ({run_dir})")
    return run_dir
