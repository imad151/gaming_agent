"""Leaderboard of runs on the real games (experiments/official). Scores come from our local
readers (ggalab.local_readers); cavebots is unscored locally. Compare runs with equal --minutes.

  python scripts/compare_official.py
  python scripts/compare_official.py --minutes 10 --episodes
"""
import argparse

import pandas as pd

from ggalab.eval.official import leaderboard, load_episodes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float)
    ap.add_argument("--agent")
    ap.add_argument("--episodes", action="store_true", help="also list every episode (raw score, speed)")
    a = ap.parse_args()
    df = load_episodes()
    if df.empty:
        print("No official runs yet: bash scripts/run_official.sh agents/random_agent.py all 1")
        return
    if a.minutes:
        df = df[df.minutes == a.minutes]
    if a.agent:
        df = df[df.agent.str.contains(a.agent)]
    pd.set_option("display.width", 200, "display.max_columns", 30, "display.precision", 3)
    print(leaderboard(df).to_string(index=False))
    if a.episodes:
        print()
        print(df.to_string(index=False))


if __name__ == "__main__":
    main()
