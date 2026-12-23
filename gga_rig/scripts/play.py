"""Play an official-contract agent (agent.py) on any games: the competition practice games and
our third-party games, browser or native. Run inside WSL/Linux (~/venvs/gga).

  python scripts/play.py --agent agents/random_agent.py --games off_line --minutes 1
  python scripts/play.py --agent agents/random_agent.py --games official          # the 4 practice games
  python scripts/play.py --agent agents/random_agent.py --games thirdparty        # all our games
  python scripts/play.py --agent agents/random_agent.py --games everything
  python scripts/play.py --agent agents/random_agent.py --games off_line,my_game

Browser games (official + ours) run in ONE official-runner session (one Agent across games, as
on Kaggle); native games then run in the native runner. Results: experiments/official/<run>/.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from ggalab.envs import ROOT
from ggalab.thirdparty import harness
from ggalab.thirdparty.registry import load_registry


def official_ids() -> list[str]:
    data = json.loads((harness.COMP_DIR / "games.json").read_text())
    return sorted(g for g, row in data["games"].items() if row.get("split") != "unassigned")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent", required=True)
    ap.add_argument("--games", default="official",
                    help="official | thirdparty | everything | comma-separated ids")
    ap.add_argument("--minutes", type=float, help="default: each game's own (10)")
    ap.add_argument("--frames", action="store_true", help="save what the agent saw (browser games)")
    ap.add_argument("--record", action="store_true", help="save video.mp4 (native games; browser games always record)")
    ap.add_argument("--published", action="store_true",
                    help="give the agent our games' id/title/genre (default: hidden, like the 28 secret games)")
    ap.add_argument("--out", help="run directory (default experiments/official/<stamp>_<agent>_<games>)")
    a = ap.parse_args()

    tp = load_registry()
    off = official_ids()
    if a.games == "official":
        ids = off
    elif a.games == "thirdparty":
        ids = sorted(tp)
    elif a.games == "everything":
        ids = off + sorted(tp)
    else:
        ids = [g.strip() for g in a.games.split(",") if g.strip()]
    unknown = [g for g in ids if g not in tp and g not in off]
    if unknown:
        sys.exit(f"unknown games {unknown}; official: {off}; third-party: {sorted(tp)}")
    browser = [g for g in ids if g in off or tp[g].kind == "browser"]
    native = [g for g in ids if g in tp and tp[g].kind == "native"]

    agent = Path(a.agent).resolve()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    label = a.games if len(a.games) <= 30 else f"{len(ids)}games"
    out = Path(a.out).resolve() if a.out else ROOT / "experiments" / "official" / \
        f"{stamp}_{agent.stem}_{label.replace(',', '+')}{f'_{a.minutes:g}m' if a.minutes else ''}"
    out.mkdir(parents=True, exist_ok=True)
    rc = 0

    if browser:
        hdir = harness.build(f"{stamp}-{os.getpid()}", select=browser, published=a.published)
        env = {**os.environ, "GGA_HEADLESS": os.environ.get("GGA_HEADLESS", "1"),
               "PLAYWRIGHT_BROWSERS_PATH": str(harness.COMP_DIR / "kit" / "browsers")}
        cmd = [sys.executable, "-m", "gga.runner", "--games", "selected", "--agent", str(agent), "--out", str(out)]
        cmd += ["--minutes", str(a.minutes)] if a.minutes else []
        cmd += ["--frames"] if a.frames else []
        print(f"browser games ({len(browser)}): {', '.join(browser)}", flush=True)
        rc = subprocess.run(cmd, cwd=hdir, env=env).returncode
        import shutil
        shutil.rmtree(hdir, ignore_errors=True)

    if native:
        from ggalab.native.runner import load_agent, play
        print(f"native games ({len(native)}): {', '.join(native)}", flush=True)
        ag = load_agent(agent)                      # one Agent for all native games
        for gid in native:
            ep = play(tp[gid], agent, out, minutes=a.minutes, agent=ag, record=a.record, published=a.published)
            sc = f"{ep['score']:.3f}" if ep["score"] is not None else "-"
            print(f"  {gid:<28} {ep['status']:<8} steps={ep['steps']:<5} score={sc}  raw={ep['raw_best']}", flush=True)
            rc = rc or (ep["status"] != "ok")
    print(f"results: {out}")
    sys.exit(rc)


if __name__ == "__main__":
    main()
