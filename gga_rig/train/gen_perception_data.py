"""Rolls out ProcArcade games and stores labelled frames for the perception network.

  python train/gen_perception_data.py --frames 200000 --seeds 0-400 --out data/perception/train --split train
  python train/gen_perception_data.py --frames 10000 --seeds 0-40 --out data/perception/dev --split dev
Shards: npz with JPEG frame pairs (now, 0.2 s before), boxes on the 0-999 grid of the picture, state.
"""
import argparse
import random
import time
from pathlib import Path

import cv2
import numpy as np

from apex.nets import P_CLASSES
from procarcade.env import HOLDOUT_SEED, SPLITS, VecProcArcade

STATES = ("menu", "playing", "terminal")


def jpeg(a, q):
    return cv2.imencode(".jpg", cv2.cvtColor(a, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


def boxes_of(info) -> np.ndarray:
    """(class, centre x, centre y, w, h) on the 0-999 grid. ProcArcade gives the top-left corner in page pixels."""
    vw, vh = info["viewport"]
    return np.array([[P_CLASSES.index(o["cls"]), (o["x"] + o["w"] / 2) * 1000 / vw, (o["y"] + o["h"] / 2) * 1000 / vh,
                      o["w"] * 1000 / vw, o["h"] * 1000 / vh] for o in info["objects"] if o["cls"] in P_CLASSES], np.float32).reshape(-1, 5)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames", type=int, default=20000)
    ap.add_argument("--split", default="train", choices=list(SPLITS))
    ap.add_argument("--families", nargs="*")
    ap.add_argument("--seeds", default="0-200", help="first-last")
    ap.add_argument("--envs", type=int, default=16)
    ap.add_argument("--pages", type=int, default=4)
    ap.add_argument("--steps", type=int, default=150, help="grid points per episode")
    ap.add_argument("--shard", type=int, default=2000)
    ap.add_argument("--out", default="data/perception/train")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    lo, hi = (int(v) for v in a.seeds.split("-"))
    if a.split != "holdout" and hi >= HOLDOUT_SEED:
        raise SystemExit(f"seeds from {HOLDOUT_SEED} on are holdout")
    rng = random.Random(a.seed)
    fams = a.families or SPLITS[a.split]
    out = Path(a.out)
    if list(out.glob("*.npz")):
        raise SystemExit(f"{out} already holds shards (the same --seed would repeat them): choose another --out")
    out.mkdir(parents=True, exist_ok=True)
    rows, n, shard, t0 = [], 0, len(list(out.glob("*.npz"))), time.time()

    def flush():
        nonlocal rows, shard
        if not rows:
            return
        now, prev, boxes, count, state, fam = zip(*rows)
        np.savez(out / f"shard_{shard:05d}.npz", now=np.array(now, dtype=object), prev=np.array(prev, dtype=object),
                 boxes=np.concatenate(boxes) if sum(count) else np.zeros((0, 5), np.float32), count=np.array(count),
                 state=np.array(state), family=np.array(fam))
        shard += 1
        rows = []

    with VecProcArcade(a.envs, pages=a.pages, size=(640, 400)) as vec:
        while n < a.frames:
            specs = [(rng.choice(fams), rng.randint(lo, hi)) for _ in range(a.envs)]
            obs, infos = vec.reset(specs)
            prev = [o.copy() for o in obs]
            wander = [rng.choice([0.0, 0.1, 0.3, 0.7]) for _ in specs]           # share of random inputs
            for step in range(a.steps):
                acts = []
                for i, info in enumerate(infos):
                    ora = info.get("oracle")
                    if rng.random() < wander[i] or ora is None:
                        vw, vh = info["viewport"]
                        ora = {"keys": rng.sample(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "a", "d", "w", "s", "Space"], 1),
                               "pointer": [rng.random() * vw, rng.random() * vh], "buttons": []}
                    acts.append(ora)
                obs, infos = vec.step(acts)
                for i, (o, info) in enumerate(zip(obs, infos)):
                    if step % 3 == i % 3:                                         # neighbouring frames are near copies
                        b = boxes_of(info)
                        q = rng.randint(70, 95)
                        rows.append((jpeg(o, q), jpeg(prev[i], q), b, len(b),
                                     STATES.index(info["state"]) if info["state"] in STATES else 1, specs[i][0]))
                        n += 1
                    prev[i] = o.copy()
                if len(rows) >= a.shard:
                    flush()
                    print(f"{n} frames, {n / (time.time() - t0):.0f}/s", flush=True)
                if n >= a.frames:
                    break
    flush()
    print(f"done: {n} frames in {shard} shard(s), {n / (time.time() - t0):.0f}/s -> {out}")


if __name__ == "__main__":
    main()
