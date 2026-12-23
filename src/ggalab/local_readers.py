"""Our own score readers for the public practice games.

The participant dataset withholds the organisers' readers (gga/readers is empty), so local
runs of the official harness are unscored. These readers instrument each game's JavaScript
the same way the official ones do (gga.state.Reader/Hook: the file is pinned by sha256 and a
JS function `__ggaGroundTruthRead` is appended), so `episode.json` gets a raw score and
`python -m gga.scoring` can normalise it.

They are our best reconstruction from the game code and the games.json descriptions, NOT
the official readers: Kaggle's score can differ (the evaluation also uses fixed seeds and
game fixes). Use them to compare our agents with each other, not to predict the leaderboard.

Installed into the harness by scripts/install_readers.py (run by setup_wsl.sh).

Coverage:
  off_line             score       = floor(score / 10), the number shown on screen
  asteroid_capitalist  dollars     = x.score (bounty from kills); captured by a patched anchor
  blarglike            score       = global.gmlplayer_score (floor x nutrients, GameMaker global)
  cavebots             (none)      Go/WASM: state is not reachable from JS; unscored locally
"""
from __future__ import annotations


def build_readers() -> dict:
    from gga.state import Hook, Reader, reader_js

    off_line = Reader(
        game="off_line",
        hooks=(Hook(
            path="Racing/off-line/web_build/src/js/script.js",
            sha256="9a5bdb2ef5087c8f4d6561299d996147952642ac4634053018e41733282cce30",
            append=reader_js(
                "if (typeof g === 'undefined' || !g || !g.state) return {state:'loading', value:0};"
                "const s = g.state === play || g.state === reset ? 'playing'"
                "        : g.state === end ? 'terminal' : 'menu';"
                "return {state:s, value:Math.floor(score / 10)};"),
        ),),
        note="local reconstruction: floor(score/10) as displayed",
    )

    asteroid = Reader(
        game="asteroid_capitalist",
        hooks=(Hook(
            path="Action/asteroid-capitalist/web_build/dist/app.js",
            sha256="9e2953a511d63e12c5d0171b58750d8dce6f6f8660d184d558fbcfb80057fefb",
            replace=(("const A={__constructor:function(){x.score=0,",
                      "const A={__constructor:function(){x.score=0,globalThis.__ggaLocalAC=x,"),),
            append=reader_js(
                "const x = globalThis.__ggaLocalAC;"
                "if (!x) return {state:'menu', value:0};"
                "return {state:'playing', value:Number(x.score) || 0};"),
        ),),
        note="local reconstruction: x.score captured when the player ship is constructed",
    )

    blarglike = Reader(
        game="blarglike",
        hooks=(Hook(
            path="Adventure/blarglike/web_build/html5game/Blarglike.js",
            sha256="99b7a2a6ed3fca7d63fd2b5b0fc235f1ffc8fa9362e118f80bc230706bd15a17",
            append=reader_js(
                "const G = globalThis.global;"
                "if (!G || typeof G.gmlplayer_score !== 'number') return {state:'loading', value:0};"
                "return {state:'playing', value:G.gmlplayer_score};"),
        ),),
        note="local reconstruction: GameMaker global player_score (floor x nutrients)",
    )
    return {r.game: r for r in (off_line, asteroid, blarglike)}
