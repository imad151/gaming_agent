"""Estimate (noop, optimal) raw-score bounds for the toy games and write configs/score_bounds.json.
Optimal is estimated with each game's scripted oracle (mean over seeds), so normalized scores
are comparable to the competition's 0..1 scale. Rerun after changing a toy game.

  python scripts/calibrate.py --seconds 60 600
"""
import argparse
import json

import numpy as np

from ggalab import envs
from ggalab.agents.simple import NoopAgent, OracleAgent
from ggalab.core import ActionSpace
from ggalab.envs.toy_games import TOY_GAMES
from ggalab.eval.runner import EvalConfig, play_game


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, nargs="+", default=[60, 600])
    ap.add_argument("--seeds", type=int, default=5)
    a = ap.parse_args()
    data = json.loads(envs.BOUNDS_FILE.read_text()) if envs.BOUNDS_FILE.exists() else {}
    space = ActionSpace()
    for sec in a.seconds:
        cfg = EvalConfig(games=[], seconds=sec, mode="sync")
        for name in TOY_GAMES:
            res = {}
            for label, agent in (("noop", NoopAgent()), ("optimal", OracleAgent())):
                scores = []
                for s in range(a.seeds):
                    agent.setup(space, s)
                    r = play_game(agent, name, 1000 + s, cfg, space, np.random.default_rng(s))
                    scores.append(r.raw_score)
                res[label] = float(np.mean(scores))
            data.setdefault(name, {})[str(int(sec))] = res
            print(f"{name:<14} {int(sec):>4}s  noop={res['noop']:.1f}  optimal={res['optimal']:.1f}")
    envs.BOUNDS_FILE.write_text(json.dumps(data, indent=2))
    print(f"wrote {envs.BOUNDS_FILE}")


if __name__ == "__main__":
    main()
