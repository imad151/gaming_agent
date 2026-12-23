"""Turn ProcArcade variants into registry games: third_party/games/pa_<family>_<seed>/ plus
third_party/registry.d/procarcade.json (rewritten; other registry files are not touched).

  python scripts/make_procgames.py                                  # 3 seeds of all 14 families
  python scripts/make_procgames.py --seeds 1-20,1001-1005           # more
  python scripts/make_procgames.py --families snake,racer --seeds 7 --keep   # add to what is there

The brief comes from the variant itself. scoring.reference is the best run of the scripted player in
one 10-minute episode at one decision per 200 ms (exact state, so it can be above a good human);
scoring.floor is what idling after the start input earns, when that is more than 0.
"""
import argparse
import json
import math
import shutil

from ggalab.thirdparty.registry import GAMES_DIR, TP_DIR
from procarcade import FAMILIES, GAME_DIR, VecProcArcade, split_of

REG = TP_DIR / "registry.d" / "procarcade.json"
TAGS = {"dodge": "realtime keyboard", "platformer": "realtime keyboard scrolling levels", "shooter": "realtime keyboard mouse aim",
        "racer": "realtime keyboard scrolling", "breakout": "realtime physics", "snake": "realtime grid keyboard",
        "flappy": "realtime timing one-button", "towerdef": "strategy mouse shop", "sokoban": "turn-based grid puzzle levels keyboard",
        "rogue": "turn-based grid resource keyboard", "match": "board puzzle", "clicker": "management mouse shop",
        "rhythm": "realtime timing keyboard", "stealth": "realtime grid planning keyboard levels"}
PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>html,body{{margin:0;background:#000;overflow:hidden}}</style></head>
<body>
<script src="engine.js"></script>
<script src="family.js"></script>
<script>PA.boot({config});</script>
</body></html>
"""


def parse_seeds(text: str) -> list[int]:
    out = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


def nice(x: float) -> float:
    """Three significant digits, rounded down but never to 0."""
    if x <= 0:
        return 0
    q = 10 ** max(0, math.floor(math.log10(x)) - 2)
    return max(1, int(x // q * q))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--families", default=",".join(FAMILIES))
    ap.add_argument("--seeds", default="1,2,1001", help="list and ranges; 1000 and above are always holdout")
    ap.add_argument("--keep", action="store_true", help="keep the variants already in the registry file")
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--pages", type=int, default=2)
    a = ap.parse_args()
    variants = [(f, s) for f in a.families.split(",") for s in parse_seeds(a.seeds)]
    if bad := {f for f, _ in variants} - set(FAMILIES):
        ap.error(f"unknown families {sorted(bad)}; known: {', '.join(FAMILIES)}")

    old = json.loads(REG.read_text(encoding="utf-8"))["games"] if REG.exists() else {}
    with VecProcArcade(1, a.pages, size=(64, 40), pixels=False) as vec:
        jobs = [(f, s, p) for f, s in variants for p in ("oracle", "idle", "random")]
        scores = {j: r["best"] for j, r in zip(jobs, vec.rollouts(jobs, a.minutes * 60))}
        briefs = {}
        for f, s in variants:
            briefs[f, s] = vec.evaluate("([f, s]) => { const g = new PA.Game(f, s); return {...g.brief(), viewport: g.viewport}; }", [f, s])

    rows = dict(old) if a.keep else {}
    if not a.keep:
        for gid in old:                                  # only folders this script made
            if gid.startswith("pa_"):
                shutil.rmtree(GAMES_DIR / gid, ignore_errors=True)
    for f, s in variants:
        gid, b = f"pa_{f}_{s}", briefs[f, s]
        ref, idle, rnd = nice(scores[f, s, "oracle"]), scores[f, s, "idle"], scores[f, s, "random"]
        floor = math.ceil(idle)
        if ref <= floor:
            print(f"!! {gid}: scripted player {ref} does not beat idling {floor}; skipped")
            continue
        folder = GAMES_DIR / gid
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(GAME_DIR / "engine.js", folder / "engine.js")
        shutil.copy2(GAME_DIR / "families" / f"{f}.js", folder / "family.js")
        config = json.dumps({"family": f, "seed": s, "reference": ref})
        (folder / "index.html").write_text(PAGE.format(title=b["title"], config=config), encoding="utf-8", newline="\n")
        scoring = {"metric": "score", "direction": "maximize", "reference": ref,
                   "reference_basis": f"best run of the scripted player in one {a.minutes:g}-minute episode, 200 ms per decision"}
        if floor > 0:
            scoring["floor"] = floor
        rows[gid] = {
            "title": b["title"], "kind": "browser", "genre": b["genre"], "description": b["description"],
            "controls": b["controls"], "entry": "index.html", "viewport": b["viewport"], "minutes": 10, "scoring": scoring,
            "score": {"source": "js", "expr": "globalThis.__ggaScore", "state_expr": "globalThis.__ggaState"},
            "split": split_of(f, s), "tags": ["procarcade", f, *TAGS[f].split()], "license": "MIT (our own code)",
            "notes": f"ProcArcade {f} seed {s}, made by scripts/make_procgames.py; a random player reaches {round(rnd)}"}
        print(f"{gid:<22} {rows[gid]['split']:<8} reference {ref:<8} floor {max(0, floor):<6} random {round(rnd):<7} {b['title']}")
    REG.parent.mkdir(parents=True, exist_ok=True)
    REG.write_text(json.dumps({"comment": "Generated by scripts/make_procgames.py: do not edit.", "games": rows}, indent=1) + "\n",
                   encoding="utf-8", newline="\n")
    print(f"{len(rows)} games in {REG}")


if __name__ == "__main__":
    main()
