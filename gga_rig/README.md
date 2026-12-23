# gga_rig: train and test agents for Kaggle's Generalist Gaming Agent

Self-contained. Copy this folder to the Linux disk of a WSL2 Ubuntu 24.04 machine with an NVIDIA card.
Start with [docs/STRATEGY.md](docs/STRATEGY.md).

## Everything with one command

```bash
QUICK=1 bash run_all.sh     # the whole chain in miniature, to check the machine
bash run_all.sh             # environments, models, benchmarks, all training, notebook (days)
```
Step-by-step instructions, settings and problems: [docs/RUN.md](docs/RUN.md). The sections below do the same by hand.

## Set up (once)

```bash
cp -r /mnt/<where you put it>/gga_rig ~/gga_rig && cd ~/gga_rig     # not under /mnt: much slower
mkdir -p ~/.kaggle && nano ~/.kaggle/access_token && chmod 600 ~/.kaggle/access_token   # your own token; accept the rules on the site first
bash setup.sh            # Python 3.13, competition files, torch, this package
bash setup.sh --vllm     # model server
bash smoke_test.sh       # runs every part once; JOBS=1 on less than 16 GB of memory
```
Give WSL enough memory: in `%UserProfile%\.wslconfig` on Windows set `[wsl2]`, `memory=48GB` (or about 75% of what the
PC has), then `wsl --shutdown`. The competition files and tokens are **not** in this folder: they may only go to people who
accepted the rules, and `setup.sh` downloads them with your token.

## Everyday commands

Prefix with `bash scripts/wsl_dev.sh`, or `source ~/venvs/gga/bin/activate` and use the same `python ...`.

| Goal | Command |
|---|---|
| Start the model | `scripts/serve_vllm.sh 27b-2x5090` (own terminal, port 8001) |
| Watch one game | `scripts/quick.sh coin_dash 1 configs/vlm_27b.json` |
| Play any games | `python scripts/play.py --agent agents/apex_agent.py --games off_line,og_2048 --minutes 10` (set `APEX_CONFIG`) |
| Is B better than A? | `python scripts/bench.py --arms a=configs/vlm_27b.json b=configs/ab_no_skills.json --split dev --repeats 3` |
| Unit tests | `python -m pytest -q tests` |

## Training

```bash
# perception: which object is the player, enemy, pickup...; menu / playing / game over
python train/gen_perception_data.py --frames 200000 --seeds 0-400 --envs 32 --pages 8 --out data/perception/train
python train/gen_perception_data.py --frames 10000 --seeds 0-40 --split dev --out data/perception/dev
python train/train_perception.py --data data/perception/train --val data/perception/dev --epochs 12
# score reader
python train/train_hud.py --steps 20000
# reflex policy: imitation of the planner, then PPO, in the simulator
python train/train_reflex_ppo.py --steps 2e9 --out models/reflex.pt
python train/train_reflex_ppo.py --eval models/reflex.pt --mpc
# coach / actor model
python train/make_vlm_data.py --episodes 3000 --out data/vlm/train
torchrun --nproc_per_node 2 train/sft_vlm.py --model Qwen/Qwen3.8-27B --qlora --data data/vlm/train --out models/coach_lora
python train/sft_vlm.py --merge models/coach_lora --model Qwen/Qwen3.8-27B --out models/coach_merged
scripts/serve_vllm.sh models/coach_merged --tensor-parallel-size 2 --quantization fp8
# learn from our own best episodes, then repeat
python scripts/bench.py --arms a=configs/vlm_27b.json --split train --repeats 6 --record --name iter1
python train/collect_traces.py experiments/bench/iter1 --out data/traces/iter1
```
Put trained weights into a config (`perception_net`, `hud_net`, `reflex_net`) and bench it against the same config without them.

## What is here

| Path | Contents |
|---|---|
| `src/apex/` | the agent |
| `src/procarcade/`, `third_party/games/procarcade/` | procedural games with exact labels ([docs/PROCARCADE.md](docs/PROCARCADE.md)) |
| `src/ggalab/` | runs our games in the official harness; score readers for the practice games |
| `third_party/` | 87 registered games: 43 open-source browser games (`og_*`), 42 procedural (`pa_*`), 2 of our own ([docs/GAMES_OPEN.md](docs/GAMES_OPEN.md)) |
| `train/`, `scripts/`, `configs/`, `tests/` | training, running, settings, tests |
| `run_all.sh` | every stage in order, resumable ([docs/RUN.md](docs/RUN.md)) |
| `submission/` | builds the Kaggle notebook |
| `papers/` | 45 PDFs (330 MB, safe to leave out), notes, index |
| `docs/` | strategy, competition intelligence |

Settings: every field of `src/apex/config.py`, in a JSON file (`APEX_CONFIG`) or as `APEX_<FIELD>`.
Splits: tune on `train` and `dev`; `holdout` only to check that a gain is real.

More public test sets worth adding on Kaggle: `alexchilton/gga-open-jam-games-test-set` (54 games, scores per game) and
`teddybrown414/gga-practice-pack` (leave out bounce_back, pulsegrid and a_dark_room, which score 0 for everyone). Some
games overlap with ours. Add single games with `scripts/add_game.py`.
