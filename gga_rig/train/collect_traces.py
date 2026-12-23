"""Expert iteration: keeps the model calls of the agent's own BEST episodes as training data.

For every game played several times (scripts/bench.py --record), only episodes well above that game's
average are kept, so the model is trained toward what it did when it scored. Holdout games are refused.

  python scripts/bench.py --arms a=configs/vlm_27b.json --split train --repeats 6 --record --name iter1
  python train/collect_traces.py experiments/bench/iter1 --out data/traces/iter1
  torchrun --nproc_per_node 2 train/sft_vlm.py --qlora --data data/vlm/train data/traces/iter1 --out models/coach_iter1
"""
import argparse
import json
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np

from apex import programs
from apex.controllers import compile_controller, extract_code
from apex.spec import extract_json, parse_spec
from ggalab.thirdparty.registry import load_registry


def usable(r) -> bool:
    """Drop replies the agent itself could not use."""
    if r["kind"] == "actor":
        return bool(programs.parse(r["assistant"]))
    if r["kind"] == "coach":
        return parse_spec(extract_json(r["assistant"])) is not None and "NOTES:" in r["assistant"]
    if r["kind"] == "coder":
        return compile_controller(extract_code(r["assistant"]))[0] is not None
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", help="experiments/bench/<name> folders")
    ap.add_argument("--out", required=True)
    ap.add_argument("--top", type=float, default=0.34, help="share of a game's episodes that is kept")
    ap.add_argument("--min-gain", type=float, default=0.03, help="an episode must beat the game's mean by this much")
    ap.add_argument("--per-episode", type=int, default=150)
    a = ap.parse_args()
    reg = load_registry()
    eps = defaultdict(list)
    for run in a.runs:
        for line in (Path(run) / "rows.jsonl").read_text().splitlines():
            r = json.loads(line)
            if r["score"] is None:
                continue
            if reg.get(r["game"]) is None or reg[r["game"]].split != "train":
                continue
            eps[r["game"]].append((r["score"], Path(run) / f"{r['arm']}__{r['game']}__{r['rep']}" / "calls"))
    out = Path(a.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    kept = n = 0
    rng = np.random.default_rng(0)
    with open(out / "samples.jsonl", "w", encoding="utf-8") as f:
        for game, rows in sorted(eps.items()):
            mean = np.mean([s for s, _ in rows])
            best = sorted(rows, key=lambda r: -r[0])[:max(1, int(len(rows) * a.top))]
            for score, folder in best:
                if len(rows) < 2 or score < mean + a.min_gain or not (folder / "samples.jsonl").exists():
                    continue
                calls = [c for c in map(json.loads, (folder / "samples.jsonl").read_text(encoding="utf-8").splitlines()) if usable(c)]
                if len(calls) > a.per_episode:
                    must = [c for c in calls if c["kind"] != "actor"]
                    act = [c for c in calls if c["kind"] == "actor"]
                    left = max(0, a.per_episode - len(must))
                    calls = must + [act[i] for i in rng.choice(len(act), min(left, len(act)), replace=False)]
                for c in calls:
                    for im in c["images"]:
                        shutil.copy2(folder / im, out / "images" / f"{game}_{Path(im).name}")
                    c["images"] = [f"images/{game}_{Path(im).name}" for im in c["images"]]
                    c["episode_score"] = score
                    f.write(json.dumps(c) + "\n")
                    n += 1
                kept += 1
    print(f"kept {kept} of {sum(map(len, eps.values()))} episodes from {len(eps)} training games: {n} samples -> {out}")


if __name__ == "__main__":
    main()
