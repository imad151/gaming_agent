"""Paired A/B benchmark: every arm plays the same games, interleaved, several repeats; reports paired
differences with a bootstrap confidence interval over games. Never compare single runs.

  python scripts/bench.py --arms base=configs/local_vlm.json new=configs/exp.json --split dev --repeats 3 --minutes 10
  python scripts/bench.py --arms a=configs/no_llm.json r=agents/random_agent.py --games coin_dash --minutes 0.2 --repeats 1
  python scripts/bench.py --report experiments/bench/<name>

An arm is name=<config.json> (APEX agent with that config) or name=<agent.py>[+config.json].
--jobs > 1 is fine for CPU-only arms; with a model server keep it at 1 (parallel games share the GPU and
add latency the real run does not have) unless you only look at relative numbers.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from ggalab.envs import ROOT
from ggalab.thirdparty.registry import load_registry


RECORD = False
ONLY: set[str] = set()


def pick_games(a) -> list[str]:
    reg = load_registry()
    if a.games:
        ids = [g.strip() for g in a.games.split(",") if g.strip()]
    else:
        ids = sorted(g for g, r in reg.items() if r.split == a.split and r.kind == "browser")
    if a.tag:
        ids = [g for g in ids if g in reg and a.tag in reg[g].tags]
    if a.max_games and len(ids) > a.max_games:
        ids = sorted(random.Random(a.seed).sample(ids, a.max_games))
    if not ids:
        sys.exit("no games selected")
    return ids


def play(job):
    name, spec, game, rep, minutes, out = job
    done = list(out.glob("*/episode.json"))
    if not done and not (ONLY and name not in ONLY):
        agent, _, cfg = spec.partition("+") if not spec.endswith(".json") or "+" in spec else ("agents/apex_agent.py", "", spec)
        env = {**os.environ, "APEX_LOG_PATH": str(out / "trace.jsonl")}
        if RECORD:
            env["APEX_RECORD_DIR"] = str(out / "calls")
        if cfg:
            env["APEX_CONFIG"] = str((ROOT / cfg).resolve())
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "play.log", "w") as log:
            try:
                subprocess.run([sys.executable, str(ROOT / "scripts/play.py"), "--agent", agent, "--games", game, "--minutes",
                                str(minutes), "--out", str(out)], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                               stdout=log, stderr=subprocess.STDOUT, timeout=minutes * 60 * 3 + 300)
            except subprocess.TimeoutExpired:
                log.write("\nTIMEOUT\n")
        done = list(out.glob("*/episode.json"))
    row = {"arm": name, "game": game, "rep": rep, "score": None, "raw": None, "status": "no episode"}
    if done:
        d = json.loads(done[0].read_text())
        row.update(score=d.get("score"), raw=d.get("raw_best"), status=d.get("status"), speed=(d.get("render_stats") or {}).get("speed"))
    print(f"  {name:<10} {game:<28} #{rep} {row['status']:<8} score={row['score']} raw={row['raw']}", flush=True)
    return row


def report(rows, base=None):
    cells = defaultdict(list)
    failed = [r for r in rows if r["status"] != "ok" or r["score"] is None]
    for r in rows:
        if r not in failed:
            cells[r["arm"], r["game"]].append(r["score"])
    arms, games = list(dict.fromkeys(r["arm"] for r in rows)), sorted({r["game"] for r in rows})
    base = base or arms[0]
    print("\n" + f"{'game':<30}" + "".join(f"{a[:14]:>18}" for a in arms))
    for g in games:
        print(f"{g:<30}" + "".join(f"{np.mean(c):>10.3f} ±{np.std(c):.3f} " if (c := cells[a, g]) else f"{'-':>18}" for a in arms))
    rng = np.random.default_rng(0)
    out = {}
    for a in arms:
        common = [g for g in games if cells[a, g] and cells[base, g]]
        mean = float(np.mean([np.mean(cells[a, g]) for g in common])) if common else float("nan")
        line = f"{a:<14} mean {mean:.4f} over {len(common)} games"
        out[a] = {"mean": mean, "games": len(common)}
        if a != base and common:
            boots = []
            for _ in range(4000):                            # resample games, then repeats within each game
                gs = rng.choice(len(common), len(common))
                boots.append(np.mean([rng.choice(cells[a, common[i]], len(cells[a, common[i]])).mean()
                                      - rng.choice(cells[base, common[i]], len(cells[base, common[i]])).mean() for i in gs]))
            d = mean - float(np.mean([np.mean(cells[base, g]) for g in common]))
            lo, hi = np.percentile(boots, [5, 95])
            verdict = "too few games for a verdict (need 8)" if len(common) < 8 else "better" if lo > 0 else "worse" if hi < 0 else "no measurable difference"
            line += f" | vs {base}: {d:+.4f}, 90% CI [{lo:+.4f}, {hi:+.4f}] -> {verdict}"
            out[a].update(diff=d, lo=float(lo), hi=float(hi), verdict=verdict)
        print(line)
    if failed:
        print(f"{len(failed)} episode(s) without a score were left out: " + ", ".join(f"{r['arm']}/{r['game']}#{r['rep']} ({r['status']})" for r in failed[:8]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arms", nargs="+", help="name=config.json | name=agent.py[+config.json]; the first is the baseline")
    ap.add_argument("--games", help="comma-separated ids (default: all browser games of --split)")
    ap.add_argument("--split", default="dev", choices=["train", "dev", "holdout"])
    ap.add_argument("--tag")
    ap.add_argument("--max-games", type=int, default=0)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--name", help="reuse a name to resume: finished episodes are kept")
    ap.add_argument("--report")
    ap.add_argument("--record", action="store_true", help="keep every model call (train/collect_traces.py)")
    ap.add_argument("--only", nargs="+", default=[], help="play only these arms; the others count with what they finished earlier "
                    "under this --name (for arms that need another model server)")
    a = ap.parse_args()
    global RECORD, ONLY
    RECORD, ONLY = a.record, set(a.only)
    if a.report:
        report([json.loads(l) for l in (Path(a.report) / "rows.jsonl").read_text().splitlines()])
        return
    if not a.arms:
        ap.error("--arms is required")
    arms = dict(x.split("=", 1) for x in a.arms)
    for s in arms.values():
        for part in s.split("+"):
            if not (ROOT / part).exists():
                sys.exit(f"not found: {part}")
    games = pick_games(a)
    out = ROOT / "experiments" / "bench" / (a.name or time.strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for rep in range(a.repeats):
        for i, g in enumerate(games):
            order = list(arms.items())
            order = order[(rep + i) % len(order):] + order[:(rep + i) % len(order)]        # no arm always goes first
            jobs += [(n, s, g, rep, a.minutes, out / f"{n}__{g}__{rep}") for n, s in order]
    print(f"{len(jobs)} episodes of {a.minutes:g} min, about {len(jobs) * (a.minutes + 0.4) / a.jobs / 60:.1f} h -> {out}", flush=True)
    (out / "setup.json").write_text(json.dumps({"arms": arms, "games": games, "minutes": a.minutes, "repeats": a.repeats}, indent=2))
    with ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(play, jobs))
    (out / "rows.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (out / "summary.json").write_text(json.dumps(report(rows), indent=2))
    sys.exit(any(r["status"] != "ok" or r["score"] is None for r in rows))


if __name__ == "__main__":
    main()
