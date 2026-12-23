# ProcArcade: procedural browser games with exact ground truth

14 game families, each an unlimited number of variants (one per seed), for measuring generalization,
making labelled data and RL. The same JavaScript runs in two ways:

| Path | Clock | Use |
|---|---|---|
| registry games `pa_<family>_<seed>` through `scripts/play.py` | the official harness | evaluation, exactly like a competition game |
| `src/procarcade` (`ProcArcadeEnv`, `VecProcArcade`) | stepped by hand, no real time | data and RL, many games at once |

```
third_party/games/procarcade/engine.js        menus, HUD, look, input, ground truth, page and stepped drivers
third_party/games/procarcade/families/*.js    one file per family: config, brief, init, update, draw, objects, oracle
third_party/games/procarcade/index.html       ?family=snake&seed=7 plays one in a browser; no query lists them
scripts/make_procgames.py                     writes registry games + third_party/registry.d/procarcade.json
tests/test_procarcade.py                      pytest, about a minute, 2 pages
agents/probes/procarcade_probe.py             checks the harness link (start screen, input, score); not a player
```
`third_party/games/` is in .gitignore, **including this source**: copy the folder along, or force-add
`third_party/games/procarcade/`. The `pa_*` folders can always be made again from it.

## Families

| Family | Split | Input | Varies per seed (besides the common knobs) | Score |
|---|---|---|---|---|
| dodge | train | keys | bouncing, hunting or crossing enemies; arena larger than the screen; lives; time limit | value per pickup |
| platformer | train | keys | jump key, gravity, speed, spikes, stompable enemies, platforms, level timer | coins + levels |
| shooter | train | keys + mouse aim | auto or single fire, enemies that shoot, health drops | value per kill |
| racer | train | keys | vertical or horizontal, 3-5 lanes, lane steps or free steering, fuel, coins, lives | distance + coins |
| snake | train | keys | wrap-around, rocks, growth, number of items, tick 0.2-0.3 s | value per item |
| sokoban | train | keys, turn-based | room, walls, 1-3 crates, step budget, undo and reset keys | levels solved |
| clicker | train | mouse | layout, 3-5 upgrades and their costs, bonus item, 90-180 s | total earned |
| rhythm | train | keys | 3-4 lanes, key set, direction (down, up, left), tempo, combo multiplier | accuracy points |
| stealth | train | keys | maze, 1-3 guards, view range, darkness, floor timer | items + floors |
| breakout | dev | keys or mouse | wall pattern, two-hit bricks, wider-paddle drops, launch input | value per brick |
| match | dev | mouse or keys | three rule sets: swap (match-3), pop (groups), merge (2048-like); moves or time limit | clears or merges |
| rogue | holdout | keys, turn-based | scrolling map, resource name and size, monsters, additive or floor x items score | loot and depth |
| towerdef | holdout | mouse (+ hotkeys) | path, 2-3 towers, shop place, upgrades, manual or automatic waves | kills |
| flappy | holdout | one key or click | flap, hold-to-thrust or gravity flip; moving gaps, stars | gaps passed |

Splits: whole families are held out, and **any seed >= 1000 is holdout** in every family
(`procarcade.split_of`). The two match modes that a seed does not pick are not separate families.

Common knobs: palette (dark or light, half of them with the usual red = danger colours), sprite style (flat,
outline, pixel art, text glyphs), shapes, font, backdrop, moving background decoration, particles, score
popups, HUD place, label and number format, arrows / WASD / both, viewport (1600x1000 most often, down to
640x640), full or boxed playfield at a random place, start input (Space, Enter, any key, click, a button at
a random place), a second screen in 40% (instructions, or a colour choice), restart input (R, Space, Enter,
click, button), restart to play or to the menu, same or new layout each run.

## Ground truth (in the page; nothing of it is drawn)

- `__ggaScore`: score of the current run. `__ggaState`: `menu`, `playing` or `terminal`.
- `__ggaObjects()`: `[{cls, name?, text?, x, y, w, h, vx, vy}]`, x and y the top-left corner, page pixels and
  pixels per second, clipped to the visible playfield. `cls`: player, enemy, hazard, pickup, goal, projectile,
  platform, ui_button, hud (score and status text with its string).
- `__ggaBrief`: `{title, genre, description, controls, reference}`.
- `__ggaOracle()`: `{keys, pointer, buttons}` to hold until the next call; all 14 families, menus and restarts
  included. It reads exact state (guard routes, falling notes), so treat it as a teacher, not a fair player.

A reader or agent must not use these in evaluation: only the score reader does.

## Python

```python
from procarcade import ProcArcadeEnv, VecProcArcade
env = ProcArcadeEnv(size=(640, 400))
obs = env.reset("snake", 7)                               # env.info: brief, cfg (the knobs), objects, oracle...
obs, info = env.step(keys=["ArrowUp"], frames=4)          # 4 frames of 20 fps = one harness decision

vec = VecProcArcade(56, pages=4, size=(320, 200), objects=False, oracle=False)
obs, infos = vec.reset([(f, s) for f in ("dodge", "racer") for s in range(28)])
obs, infos = vec.step([{"keys": ["a"]}] * 56)             # or vec.step("oracle")
vec.reset([("snake", 99)], which=[5])                     # restart one slot
vec.rollouts([("racer", 3, "oracle")], seconds=600)       # whole episodes without pictures
```
An action is the full held state: what it leaves out is released. "One step per press" games need the key
left out for a step before it counts again (the oracle does that). Coordinates are in `info["viewport"]`
pixels, not picture pixels. Asking for another aspect ratio lays the game out again in that shape.

## Registry games

`python scripts/make_procgames.py --seeds 1-50 --families snake,racer --keep`. The default is seeds 1, 2 and
1001 of every family (42 games). `reference` is the oracle's best run in a 10-minute episode at 200 ms per
decision, rounded down to three digits; `floor` is the idle score when above 0. **The reference is not a human
score**: in open-ended families (platformer, racer, merge, dodge) it is far above what a person reaches, so
compare agents with each other rather than reading 0.1 as poor.
After changing the engine or a family, run the script again: each game folder holds a copy.

## Measured speed

56 games (all families, oracle playing), RTX 4060 laptop, WSL2 with 20 threads, **while other jobs kept the
machine busy** (load 5-10), so treat these as lower bounds. A step is 4 frames (200 ms of game time).

| Pictures | Pages | Extras | Steps/s | Frames/s |
|---|---|---|---|---|
| 320x200 | 1 | - | 142 | 566 |
| 320x200 | 2 | - | 314 | 1258 |
| 320x200 | 4 | - | 402 | 1609 |
| 320x200 | 8 | - | 372 | 1488 |
| 320x200 | 4 | objects + oracle | 212 | 850 |
| 160x100 | 4 | - | 496 | 1985 |
| 640x400 | 4 | - | 159 | 635 |
| none | 4 | objects + oracle | 919 | 3676 |

One game in one page makes only 25-55 steps/s: the round trip dominates, so batch. Drawing plus reading
the canvas back takes about 1.5-2.5 ms per picture, game logic about 0.3 ms. `rollouts` needs no round trips
or pictures: 126 ten-minute episodes (42 variants x oracle, idle, random) took 28 s on 2 pages.

## Limits

- Everything is one canvas: no DOM buttons, no WebGL, no sound, no loading screens, no images from files.
- Art is simple. It does not stand in for the textures and clutter of real jam games.
- The oracle in `match` (swap) and `sokoban` is greedy or a plain search; `stealth` can wait for ever when guards
  close a corridor. A few `breakout` and `snake` seeds end early even for the oracle.
- Small pictures (320x200) make HUD text unreadable: use 640x400 or more when the score must be read.
- Fonts come from the system, so text differs slightly between machines; logic does not.
