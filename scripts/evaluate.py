"""Evaluate one or more agents on a game suite.

  python scripts/evaluate.py --agent random --games "toy/*"
  python scripts/evaluate.py --agent noop random oracle --games toy/catch --seconds 120 --seeds 0 1 2
  python scripts/evaluate.py --agent cnn:models/a2c_toy.pt --games "toy/*" --record
"""
import argparse

from ggalab.agents import make_agent
from ggalab.eval.runner import EvalConfig, evaluate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", nargs="+", required=True)
    ap.add_argument("--games", nargs="+", default=["toy/*"])
    ap.add_argument("--seconds", type=float, default=60, help="per game; the competition uses 600")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--mode", choices=["virtual", "sync"], default="virtual")
    ap.add_argument("--latency-scale", type=float, default=1.0)
    ap.add_argument("--grid", type=int, default=8)
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    for spec in a.agent:
        print(f"--- {spec}")
        cfg = EvalConfig(games=a.games, seconds=a.seconds, seeds=a.seeds, mode=a.mode,
                         latency_scale=a.latency_scale, grid=a.grid, record=a.record, tag=a.tag)
        evaluate(make_agent(spec), spec, cfg)


if __name__ == "__main__":
    main()
