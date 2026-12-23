"""Print a leaderboard of all runs in experiments/runs (and optionally plot it).

  python scripts/compare.py                 # all runs
  python scripts/compare.py --seconds 60 --last 10 --plot
"""
import argparse

import pandas as pd

from ggalab.eval.leaderboard import load_runs
from ggalab.envs import ROOT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--agent", help="substring filter")
    ap.add_argument("--last", type=int, help="only the N most recent runs")
    ap.add_argument("--plot", action="store_true")
    a = ap.parse_args()
    df = load_runs()
    if df.empty:
        print("No runs yet. Try: python scripts/evaluate.py --agent random --games 'toy/*'")
        return
    if a.seconds:
        df = df[df.seconds == a.seconds]
    if a.agent:
        df = df[df.agent.str.contains(a.agent)]
    if a.last:
        df = df.sort_values("run").tail(a.last).sort_values("mean", ascending=False)
    pd.set_option("display.width", 200, "display.max_columns", 50, "display.precision", 3)
    print(df.to_string(index=False))
    if a.plot:
        import matplotlib.pyplot as plt
        games = [c for c in df.columns if "/" in c]
        ax = df.set_index("run")[games].T.plot.bar(figsize=(12, 5))
        ax.set_ylabel("normalized score"); ax.set_ylim(0, 1); plt.tight_layout()
        out = ROOT / "experiments" / "leaderboard.png"
        plt.savefig(out, dpi=120); print(f"saved {out}")


if __name__ == "__main__":
    main()
