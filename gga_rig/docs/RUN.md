# Running everything

`run_all.sh` creates the environments, installs the requirements, downloads the competition files and models, tests,
benchmarks, trains every part and builds the Kaggle notebook. It never uploads or submits anything.

## 1. On Windows (once)

1. Install the current NVIDIA driver on Windows. Do not install a driver inside WSL.
2. Put this in `C:\Users\<you>\.wslconfig` (memory: about 75% of the PC's; memory + swap at least 64 GB for the 27B merge):
   ```ini
   [wsl2]
   memory=48GB
   swap=32GB
   ```
3. Close your WSL work, run `wsl --shutdown` in PowerShell, open Ubuntu again and check that `nvidia-smi` lists your cards.

You need about 250 GB of free disk for the full run.

## 2. On Kaggle (once)

1. Open the competition page, **read the rules** and accept them.
2. Create an API token at https://www.kaggle.com/settings and store it in Ubuntu:
   ```bash
   mkdir -p ~/.kaggle && nano ~/.kaggle/access_token && chmod 600 ~/.kaggle/access_token
   ```

## 3. Run

```bash
cp -r /mnt/c/<where you put it>/gga_rig ~/gga_rig     # the Linux disk; /mnt/c is much slower
cd ~/gga_rig
tmux new -s gga                                       # keeps running when the window closes
QUICK=1 bash run_all.sh                               # 1. the whole chain in miniature (works with an 8 GB card)
KAGGLE_USER=<your kaggle name> bash run_all.sh        # 2. the real thing
```
Leave tmux with `Ctrl+B` then `D`; return with `tmux attach -t gga`. The first run may ask for your Linux password, to
install Chromium's libraries. That happens near the start.

Stop with `Ctrl+C` whenever you like. The same command continues: finished stages are skipped and a benchmark resumes
with the episodes it still needs. A training stage that was cut off starts again from its beginning.

```bash
bash run_all.sh --list                    # what is done
ONLY="hud nets_ab" bash run_all.sh        # only these stages, again
SKIP="tune_data tune tuned_ab iterate iterate_ab" bash run_all.sh    # without fine-tuning the 27B
```

## 4. Stages

| Stage | What it does |
|---|---|
| `setup` | Python 3.13 environment `~/venvs/gga`, requirements, competition files, Chromium's libraries |
| `vllm` | model server environment `~/venvs/vllm` |
| `smoke` | runs every part once |
| `models` | downloads Qwen3.8-27B in the form that fits your cards |
| `baseline` | agent with the 27B on the dev games, and without skills, without code, model only |
| `perception_data`, `perception` | labelled frames, then the network that recognises player, enemies, pickups |
| `hud` | score reader |
| `reflex` | reflex policy: imitation, then PPO; compared with the planner at the end |
| `nets_ab` | each network against the baseline; writes the winners to `build/run_all/full/cfg/submission.json` |
| `tune_data`, `tune` | training samples, LoRA on the 27B, merge |
| `tuned_ab` | fine-tuned against original 27B |
| `iterate`, `iterate_ab` | records training games, learns from the best episodes, compares again |
| `submission` | builds the notebook in `submission/out` (needs `KAGGLE_USER`) |

If setup, server, smoke, models or baseline fails, the run stops. Any other failure is reported at the end and the rest goes on.
With one 32 GB card the fine-tuning stages are left out, because the merged model does not fit for serving.

## 5. Settings

Put them in front of the command, for example `MINUTES=2 REPEATS=3 bash run_all.sh`.

| Setting | Default | |
|---|---|---|
| `MINUTES`, `REPEATS`, `MAX_GAMES` | 5, 3, 13 | benchmark size. Playing alone takes about 3.5 h per arm, and there are up to 9 arms |
| `TRAIN_GAMES` | 20 | training games recorded by `iterate` |
| `PERCEPTION_FRAMES`, `HUD_STEPS`, `REFLEX_STEPS` | 100000, 20000, 6e8 | training size |
| `VLM_EPISODES`, `SFT_STEPS` | 3000, 2000 | fine-tuning size |
| `PORT` | 8001 | model server |

Keep `MINUTES`, `REPEATS` and `MAX_GAMES` the same for a whole run, otherwise arms with different episodes are compared.

## 6. Results

- Scores: `grep "vs base" build/run_all/full/logs/*.log`, everything in `experiments/bench/full-main/`. Only trust "better" or
  "worse"; "no measurable difference" means just that.
- Weights: `models/full/`. Logs: `build/run_all/full/logs/`, one per stage and per server.
- The winners were each tested alone. Before submitting, benchmark them together:
  start `scripts/serve_vllm.sh`, then `scripts/bench.py` with a config that has all of them.
- The notebook uses Qwen3.8-Flash-Next, not the 27B, so a fine-tuned 27B is **not** in it. Check in the rules and forum
  whether Flash-Next's licence is allowed.
- Submit: `kaggle kernels push -p submission/out`, wait for the run to finish, then "Submit" on the website.

## 7. Problems

| Message | Do this |
|---|---|
| no NVIDIA GPU visible | driver on Windows, then `wsl --shutdown` |
| 403 while downloading competition files | accept the rules on the website; check the token |
| the model server stopped | read `logs/server_*.log`. Out of memory: close other GPU programs |
| port 8001 is already in use | stop the other server, or `PORT=8010 bash run_all.sh` |
| your own client gets "connection refused" | the server is at `http://127.0.0.2:8001`, not `127.0.0.1` (reason in `scripts/serve_vllm.sh`) |
| `Killed` during `tune` | too little memory for the merge: raise `memory` and `swap` in `.wslconfig` |
| "Catastrophic failure" from WSL | usually out of memory; wait two minutes, then run the same command again |
