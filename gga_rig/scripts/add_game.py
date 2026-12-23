"""Add a game of our own / a third-party game from a zip file or a folder.

  python scripts/add_game.py path/to/game.zip --id my_platformer --title "My Platformer" \
      --description "Reach the flag at the right of each level. Score is levels completed." \
      --controls "Arrow keys to move, Space to jump." --reference 10

Detects the kind: a folder with index.html is a browser game (HTML5, Unity WebGL, Godot Web);
otherwise the main executable (.exe / .x86_64 / ELF / .sh) makes it native. Check and edit the
result in third_party/games.json (viewport, args, score source, reference/floor).
"""
import argparse
import json
from pathlib import Path

from ggalab.thirdparty.registry import REGISTRY, add_game


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", help="zip file or folder")
    ap.add_argument("--id", required=True, help="lowercase id, e.g. my_platformer")
    ap.add_argument("--title", default="")
    ap.add_argument("--genre", default="ThirdParty")
    ap.add_argument("--description", default="", help="goal + what the score means (the agent reads it)")
    ap.add_argument("--controls", default="", help="keys / mouse, how to start and restart")
    ap.add_argument("--kind", choices=["browser", "native"], help="override detection")
    ap.add_argument("--entry", help="browser: HTML entry relative to the game folder")
    ap.add_argument("--exec-linux", help="native: Linux executable relative to the game folder")
    ap.add_argument("--exec-windows", help="native: Windows executable relative to the game folder")
    ap.add_argument("--args", nargs="*", default=[], help="native: extra arguments")
    ap.add_argument("--viewport", default="1280x720")
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--score-js", help="browser: JS expression for the score (default globalThis.__ggaScore)")
    ap.add_argument("--score-regex", help="native: regex on stdout, group 1 = score (default GGA_SCORE=<n>)")
    ap.add_argument("--score-file", help="native: file the game writes its score to")
    ap.add_argument("--no-score", action="store_true")
    ap.add_argument("--reference", type=float, help="value that normalizes to 1.0 (e.g. a human's score)")
    ap.add_argument("--floor", type=float, help="value that normalizes to 0.0 (default 0)")
    ap.add_argument("--minimize", action="store_true", help="lower is better (e.g. lap time)")
    ap.add_argument("--license", default="")
    ap.add_argument("--source-url", default="")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args()

    fields = {"genre": a.genre, "viewport": [int(v) for v in a.viewport.lower().split("x")],
              "minutes": a.minutes, "args": a.args, "license": a.license, "source_url": a.source_url}
    if a.kind:
        fields["kind"] = a.kind
    if a.entry:
        fields["entry"] = a.entry
    ex = {k: v for k, v in (("linux", a.exec_linux), ("windows", a.exec_windows)) if v}
    if ex:
        fields["exec"] = ex
    if a.no_score:
        fields["score"] = {"source": "none"}
    elif a.score_js:
        fields["score"] = {"source": "js", "expr": a.score_js}
    elif a.score_regex:
        fields["score"] = {"source": "stdout", "regex": a.score_regex}
    elif a.score_file:
        fields["score"] = {"source": "file", "path": a.score_file}
    if a.reference is not None:
        fields["scoring"] = {"metric": "score", "direction": "minimize" if a.minimize else "maximize",
                             "reference": a.reference, **({"floor": a.floor} if a.floor is not None else {})}

    g, found = add_game(Path(a.src), a.id, a.title, a.description, a.controls, a.overwrite, **fields)
    print(f"added {g.id} ({g.kind}, engine {found['engine']}) -> {g.folder}")
    print(json.dumps(json.loads(REGISTRY.read_text())["games"][g.id], indent=2))
    for w in found["warnings"]:
        print("WARNING:", w)
    if not g.description or not g.controls:
        print("NOTE: add --description and --controls (the agent's only hints, like the hidden games' briefs)")
    if not g.scoring:
        print("NOTE: no --reference: only raw scores will be reported for this game")


if __name__ == "__main__":
    main()
