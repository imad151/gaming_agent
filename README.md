# Generalist Gaming Agent (Kaggle) workspace

Competition: https://www.kaggle.com/competitions/generalist-gaming-agent · Benchmark: https://generalistgaming.org

## The task (confirmed from the competition data, 2026-12-20)
- One agent plays **32 real-time browser games** in sequence (4 public practice games, 28 hidden),
  **10 minutes each**. Final score = mean over games of a per-game score normalized to [0, 1]
  against a reference (and an idle-agent floor). Human ≈ 0.70, best LLM on the benchmark ≈ 0.33.
- Submission: `agent.py` with `class Agent: step(obs, tools) -> Action` (see `agents/template_agent.py`).
  One `Agent()` plays every game. Notebook, internet off, single GPU.
- **Timing:** 20 fps, a decision point every 4 frames (200 ms). A reply lands at the next grid
  point only if it arrives within about 130 ms, so slow models lose turns. At most 90 s per decision.
- **Observation:** JPEG of the viewport (e.g. 1600x1000), the last 4 frames, frames since the
  previous look, held keys/buttons, the running program, the result of the last action, and
  `info` (description, controls, remaining time).
- **Actions:** `click, move, drag, scroll, press_key, hold_keys, key_down, key_up, wait, sequence, skip`
  (`sequence` = a timed input program of up to 200 steps, which runs while you think).
- Practice games: `asteroid_capitalist` (Action), `blarglike` (Adventure, turn-based roguelike),
  `cavebots` (Strategy, RTS), `off_line` (Racing). Details are in `data/raw/competition/games.json`.
- Deadlines: entry/merger 2027-02-22, final submission 2027-03-01.

## Environments
| | Where | Python | Used for |
|---|---|---|---|
| WSL | `~/venvs/gga` in Ubuntu-24.04 | 3.13 (same as Kaggle) | **official harness on the real games**, training |
| Windows | `.venv` | 3.10 | toy games, analysis, quick tests |

Setup from scratch:
```powershell
~/.local/bin/kaggle.exe competitions download -c generalist-gaming-agent -p data/raw   # token in ~/.kaggle/access_token
# unzip into data/raw/competition, then in WSL:
wsl -d Ubuntu-24.04 -- bash -lc "cd /mnt/c/Users/lappy/Desktop/gaming_agent_kaggle && bash scripts/setup_wsl.sh"
```
`setup_wsl.sh` installs the kit's pinned wheels (playwright 1.60) and Chromium, torch with CUDA,
this package, and **our local score readers** (`scripts/install_readers.py`).

## Real games: run and compare
`scripts/play.py` (inside WSL/Linux) plays an `agent.py` on the practice games and on **our own
third-party games** (see `third_party/README.md`):
```bash
python scripts/play.py --agent agents/random_agent.py --games off_line --minutes 1
python scripts/play.py --agent agents/random_agent.py --games official        # the 4 practice games
python scripts/play.py --agent agents/random_agent.py --games thirdparty      # all our games
python scripts/play.py --agent agents/random_agent.py --games everything
python scripts/add_game.py path/to/game.zip --id my_game --description "..." --controls "..." --reference 50
```
From Windows: `.\scripts\official.ps1 agents/random_agent.py off_line 1`. Then compare:
`.venv\Scripts\python scripts\compare_official.py --episodes`, which reports the mean, the mean over official games and the mean over third-party games.
Each run writes `experiments/official/<stamp>_<agent>_<game>/`: episode.json (score), steps.jsonl
(every decision), video/*.webm, final.jpg and agent.log. Add `--frames` to save what the agent saw.

Browser games (official ones and ours) run in a run-local copy of the official harness
(`build/harness/`), so they're played exactly as on Kaggle. Native executables run in
`ggalab.native` (same contract, wall-clock timing).

**Scoring caveat:** the dataset ships no score readers, so local scores come from our reconstructions
in `src/ggalab/local_readers.py` (each checked against the on-screen score). `cavebots` (Go/WASM) is
**unscored locally**. Kaggle uses fixed seeds and game fixes, so treat local numbers as relative.

## Toy games (fast, no browser)
A simulator with 4 abstract tile games for quick RL and pipeline tests. Its interface is
simplified (discrete action grid) and is *not* the submission contract.
```powershell
.venv\Scripts\python scripts\evaluate.py --agent noop random oracle --games "toy/*" --seeds 0 1 2
.venv\Scripts\python scripts\train.py --games "toy/*" --steps 300000 --name a2c_v1
.venv\Scripts\python scripts\compare.py --plot
```

## Layout
```
agents/                 submission-style agents (official contract): template, idle, random
third_party/            our own / third-party games: registry + game folders (see its README)
examples/third_party/   example games: coin_dash_html (browser), tk_catch (native)
data/raw/competition/   official harness (gga/, kaggle_evaluation/), games, kit (gitignored)
src/ggalab/             our library: local_readers, thirdparty/ (registry, harness overlay, readers),
                        native/ (native-game runner), eval/official (leaderboard), toy sim, CNN policy
scripts/                play.py, add_game.py, setup_wsl.sh, run_official.sh / official.ps1, compare_official.py,
                        install_readers.py, toy-sim scripts (evaluate, train, compare, calibrate)
submission/             notebook template and submission guide
experiments/            official/ and runs/ results (gitignored)
```

## Things that matter for this competition
- **Latency is score.** Aim for under about 130 ms per decision, or use `sequence` to queue inputs while a slow model thinks.
- **Generalization:** 28 of the 32 games are unseen. The brief (`obs.info` description and controls) is the main per-game signal.
- **Start screens:** many games need Play/Space/Enter to start and restart after death. Handling this robustly is free score.
- This laptop renders some games slower than real time (blarglike at 0.67x, software WebGL). Check `speed` in the leaderboard.
- The scoring ceiling is a **human baseline** (score = 1 at human level), not the optimum. The public LB averages 16 of the 32 games and the private LB the other 16.
- **Sharing:** `data/raw/` (competition data) must not be passed to anyone who hasn't accepted the rules. Collaborators download it themselves.
