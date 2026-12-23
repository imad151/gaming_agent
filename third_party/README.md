# Third-party games

Our own and third-party games, which agents play through the **same `agent.py` contract** as the
competition (`Agent.step(obs, tools) -> Action`). Use them to train and test generalization
beyond the 4 practice games.

```
third_party/games.json        registry (tracked in git): the brief, kind, scoring of each game
third_party/games/<id>/       the game files (NOT in git: share builds separately or use Git LFS)
```

## Add a game
```bash
# inside WSL/Linux (~/venvs/gga), or Windows .venv
python scripts/add_game.py path/to/build.zip --id my_platformer --title "My Platformer" \
    --description "Reach the flag on the right of each level. Score is levels completed." \
    --controls "Arrow keys move, Space jumps. Press Enter on the title screen." \
    --reference 10            # the value that scores 1.0 (e.g. a good human's 10-minute score)
python scripts/play.py --agent agents/random_agent.py --games my_platformer --minutes 1
```
`add_game.py` accepts a zip file or a folder and detects:
- **browser**: an `index.html` (plain HTML5/JS, Unity WebGL, Godot Web, GameMaker HTML5, Ebitengine
  WASM...). It runs inside the **official harness**, with the same lockstep clock, actions,
  recording and score sampling as Kaggle. **Prefer this**: every competition game is a browser build.
- **native**: a main executable (`.x86_64`/ELF/`.sh` on Linux, `.exe` on Windows), run by
  `ggalab.native`. It uses the same Observation/Action contract with wall-clock timing: the game
  can't be paused, so it's close to Kaggle but not identical.

Then review the entry in `games.json`: viewport, `args`, score source, `reference`/`floor`.
Write the **description and controls the way the hidden games' briefs read**. They are the agent's
only hints, because third-party games are played *unpublished* by default (no id, title or genre
reach the agent), like the 28 hidden competition games. Pass `--published` to `play.py` to change that.

## Scores
A game's raw value is normalized like the competition:
`clamp((value - floor) / (reference - floor), 0, 1)`, or `reference / value` with `--minimize`.
Without a `reference` only the raw score is reported (`raw` column in `compare_official.py --episodes`).

| Source | Use for | Registry `score` |
|---|---|---|
| JS expression | browser games | `{"source": "js", "expr": "game.state.points", "state_expr": "..."}` |
| stdout regex | native games | `{"source": "stdout", "regex": "SCORE: (\\d+)"}` |
| file | native games | `{"source": "file", "path": "score.txt"}` |

**Conventions for games we write ourselves** (the defaults, so no registry edits are needed):
- Browser: set `window.__ggaScore = <number>` and optionally
  `window.__ggaState = 'menu' | 'playing' | 'terminal'`.
- Native: print `GGA_SCORE=<number>` lines to stdout (flush them).

The best value of the episode counts, as in the competition. For a third-party game whose code you
can't change, find the score variable in its JS (the way `src/ggalab/local_readers.py` does for the
practice games) and put the expression in `expr`.

## Engine notes
**Unity**
- WebGL (preferred): build with *Compression Format = Disabled*, or enable *Decompression
  Fallback*. Precompressed `.br`/`.gz` builds are served with `Content-Encoding` by our harness
  patch, but Disabled is the most robust. To report the score, use a `.jslib` plugin:
  `mergeInto(LibraryManager.library, { GgaScore: function (v) { window.__ggaScore = v; } });`
  and call it from C# (`[DllImport("__Internal")] static extern void GgaScore(float v);`).
- Desktop: add `"args": ["-screen-width", "1280", "-screen-height", "720", "-screen-fullscreen", "0"]`
  and print the score with `Debug.Log` or `Console.WriteLine("GGA_SCORE=" + score)`. Linux player
  logs go to stdout with `-logFile -`.

**Godot**
- Web (preferred): export with *Thread Support off* (Godot 4.3+). Threaded exports need
  cross-origin isolation, which our harness patch adds for third-party games. Report the score with
  `JavaScriptBridge.eval("window.__ggaScore = %d" % score)`.
- Desktop: `"args": ["--resolution", "1280x720"]`, and `print("GGA_SCORE=%d" % score)`.

**Plain HTML5 / JS**: see `examples/third_party/coin_dash_html/`.
**Python (pygame, tkinter, ...)**: a `run.sh` that launches it; see `examples/third_party/tk_catch/`.

Browser games run offline: the harness blocks the network (as on Kaggle), so bundle every asset.

## Native runner: displays
- **Linux with Xvfb** (`sudo apt install xvfb`): each game gets a private, headless virtual screen
  sized to its viewport. This is the recommended setup for the training machine, where many games
  can run in parallel.
- **Without Xvfb** it uses `$DISPLAY`: on Windows 11 that's WSLg, so the game window appears on the
  Windows desktop and input goes only to it. Set `GGA_NATIVE_DISPLAY=desktop` to force this.
- **Windows-native** (`.exe` from the Windows `.venv`): the real desktop is used, so the window is
  brought to the front and receives synthetic input. Don't use the PC meanwhile. This driver is
  experimental.

## Rules check (2026-12-20)
The rules allow External Data and pre-trained models that are **freely and publicly available**
(or meet the "reasonableness standard"), and they say nothing specific about games. So:
- Training or testing on public games (open source, free-to-play) is fine.
- Games we make ourselves are fine to test on. If they shape a final model, publish them (or the
  data generated from them) so the "publicly available" condition holds, and keep them reproducible
  for the winners' obligations (MIT license plus full code).
- Keep each game's `license` and `source_url` in the registry.
- **Competition data** (`data/raw/`) must not be shared with anyone who hasn't accepted the rules.
  A collaborator should join the competition (and the team) and download it themselves.

## Fresh clone
`third_party/games/` isn't committed, so on a new machine re-add the example games (or copy the
shared game folders into `third_party/games/<id>/`; the registry entries are already in git):
```bash
python scripts/add_game.py examples/third_party/coin_dash_html --id coin_dash --overwrite --title "Coin Dash" --genre Arcade --viewport 800x600 --reference 40 --description "Collect yellow coins while dodging red squares that bounce around. Score is coins collected in the current run." --controls "Press Space (or click) to start and to restart after dying. Arrow keys or WASD move."
python scripts/add_game.py examples/third_party/tk_catch --id tk_catch --overwrite --title "Tk Catch" --genre Arcade --viewport 640x480 --reference 60 --description "Catch falling green balls with the blue paddle. Score is balls caught." --controls "Press Space or click to start. Left/Right arrow keys move the paddle."
```
