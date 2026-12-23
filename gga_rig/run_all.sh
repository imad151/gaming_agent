#!/usr/bin/env bash
# Everything, from an empty WSL2 Ubuntu to trained models and a Kaggle notebook. See docs/RUN.md.
#   bash run_all.sh                 the real thing (days); run it inside tmux
#   QUICK=1 bash run_all.sh         every stage in miniature with a 0.8B model: does the whole chain work?
#   bash run_all.sh --list          stages and what is done
#   ONLY="hud reflex" bash run_all.sh      just these stages (again, even if done)
#   SKIP="tune iterate" bash run_all.sh    leave some out
# Stop with Ctrl+C and start again at any time: finished stages are skipped, benchmarks continue where they stopped.
set -uo pipefail
cd "$(dirname "$0")"
QUICK="${QUICK:-0}"; MODE=full; [ "$QUICK" = 1 ] && MODE=quick
B="build/run_all/$MODE"; W="bash scripts/wsl_dev.sh"; PORT="${PORT:-8001}"; URL="http://127.0.0.2:$PORT"      # why .2: see scripts/serve_vllm.sh
export PORT
STAGES="setup vllm smoke models baseline perception_data perception hud reflex nets_ab tune_data tune tuned_ab iterate iterate_ab submission"
CRITICAL=" setup vllm smoke models baseline "
SERVER=""

pick() { if [ "$QUICK" = 1 ]; then echo "$2"; else echo "$1"; fi; }          # full value, quick value
MINUTES="${MINUTES:-$(pick 5 0.3)}"               # game time of one benchmark episode
REPEATS="${REPEATS:-$(pick 3 1)}"
MAX_GAMES="${MAX_GAMES:-$(pick 13 2)}"            # dev games per benchmark (there are 13)
TRAIN_GAMES="${TRAIN_GAMES:-$(pick 20 2)}"        # training games recorded by "iterate"
PERCEPTION_FRAMES="${PERCEPTION_FRAMES:-$(pick 100000 400)}"
HUD_STEPS="${HUD_STEPS:-20000}"
REFLEX_STEPS="${REFLEX_STEPS:-6e8}"
VLM_EPISODES="${VLM_EPISODES:-$(pick 3000 6)}"
SFT_STEPS="${SFT_STEPS:-$(pick 2000 2)}"

say() { printf '\n\033[1m=== %s\033[0m\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
stop_server() { if [ -n "$SERVER" ]; then kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=""; fi; }
trap stop_server EXIT
trap 'exit 130' INT TERM

if [ "${1:-}" = "--list" ]; then
  for s in $STAGES; do [ -f "$B/$s.done" ] && echo "done     $s  ($(cat "$B/$s.done"))" || echo "to do    $s"; done; exit 0
fi
[ $# -eq 0 ] || die "unknown argument $1 (see the top of this file)"
for s in ${ONLY:-} ${SKIP:-}; do case " $STAGES " in *" $s "*) ;; *) die "no stage called '$s'. Stages: $STAGES";; esac; done
mkdir -p "$B/logs" "$B/cfg"

# ------------------------------------------------------------------ what this machine has
command -v nvidia-smi >/dev/null || die "no NVIDIA GPU visible. Install the NVIDIA driver on WINDOWS (not inside WSL), then: wsl --shutdown"
VRAM="$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | sort -n | head -1)"
NGPU="$(nvidia-smi --query-gpu=index --format=csv,noheader | wc -l)"
RAM="$(awk '/MemTotal/ {print int($2/1048576)}' /proc/meminfo)"; SWAP="$(awk '/SwapTotal/ {print int($2/1048576)}' /proc/meminfo)"
DISK="$(df -Pk . | awk 'NR==2 {print int($4/1048576)}')"
TUNE_OK=1; SERVE_ARGS=(); TUNED_ARGS=()
if [ "$QUICK" = 1 ]; then
  SERVE="Qwen/Qwen3.5-0.8B"; BASE_MODEL="$SERVE"; SFT_ARGS=(--side 256 --rank 8 --accum 2 --kinds actor); BASE_CFG=configs/hf_small.json; NPROC=1
  SERVE_ARGS=(--max-model-len 8192 --gpu-memory-utilization 0.6 --enforce-eager); TUNED_ARGS=("${SERVE_ARGS[@]}")
else
  BASE_MODEL="Qwen/Qwen3.8-27B"; SFT_ARGS=(--qlora); BASE_CFG=configs/vlm_27b.json; NPROC="$NGPU"
  if [ "$NGPU" -ge 2 ] && [ "$VRAM" -ge 30000 ]; then SERVE=27b-2x5090; TUNED_ARGS=(--tensor-parallel-size 2 --quantization fp8)
  elif [ "$VRAM" -ge 80000 ]; then SERVE=27b-pro6000; TUNED_ARGS=(--quantization fp8)
  elif [ "$VRAM" -ge 30000 ]; then SERVE=27b-1x5090; TUNE_OK=0
  else die "the 27B model needs a card with 32 GB (found ${VRAM} MB). QUICK=1 works with 8 GB."; fi
fi
say "$MODE run: $NGPU GPU(s) with ${VRAM} MB, ${RAM} GB memory + ${SWAP} GB swap, ${DISK} GB free disk, model $SERVE"
case "$PWD" in /mnt/*) echo "warning: this folder is on the Windows disk, which is much slower. Better: cp -r \"$PWD\" ~/gga_rig";; esac
if [ "$QUICK" != 1 ]; then
  [ "$DISK" -ge 250 ] || echo "warning: models, data and merged weights need about 250 GB"
  [ "$TUNE_OK" = 0 ] || [ $((RAM + SWAP)) -ge 64 ] || echo "warning: merging the fine-tuned 27B needs about 64 GB of memory + swap: raise both in %UserProfile%\\.wslconfig (docs/RUN.md)"
  [ "$TUNE_OK" = 1 ] || echo "note: one 32 GB card can't serve the merged fine-tuned model; tune, tuned_ab and iterate are left out"
  [ -n "${TMUX:-}" ] || echo "note: not inside tmux; closing this window ends the run"
fi

# ------------------------------------------------------------------ helpers
start_server() {  # log name, preset or model folder, extra flags
  local log="$B/logs/server_$1.log"; shift
  stop_server
  ! curl -s -m 5 "$URL/v1/models" >/dev/null || { echo "port $PORT is already in use: stop that server or set PORT"; return 1; }
  echo "starting the model server ($1); log: $log"
  bash scripts/serve_vllm.sh "$@" >"$log" 2>&1 &
  SERVER=$!
  for _ in $(seq 720); do
    curl -sf -m 5 "$URL/v1/models" >/dev/null && { echo "server ready"; return 0; }
    kill -0 "$SERVER" 2>/dev/null || { SERVER=""; tail -15 "$log"; echo "the model server stopped, see $log"; return 1; }
    sleep 5
  done
  echo "the server was not ready after an hour, see $log"; return 1
}
arm() { $W python scripts/pipeline.py arm "$1" "$B/cfg/$2.json" "llm_url=$URL" "${@:3}"; }
bench() {  # name, then bench.py arguments. Episodes without a score are reported there and are no reason to stop
  local n="$MODE-$1"; shift
  $W python scripts/bench.py --minutes "$MINUTES" --repeats "$REPEATS" --name "$n" "$@"
  $W python - "experiments/bench/$n" <<'P'
import json, sys
from pathlib import Path
rows = [json.loads(l) for l in (Path(sys.argv[1]) / "rows.jsonl").read_text().splitlines()]
ok = sum(r["status"] == "ok" and r["score"] is not None for r in rows)
print(f"{ok} of {len(rows)} episodes have a score")
sys.exit(ok < len(rows) / 2)
P
}
fresh() { echo "data/$1/$MODE-$(date +%m%d-%H%M%S)"; }       # the generators refuse a folder that holds older data
need() { [ -e "$1" ] || { echo "$1 is missing: run the stage '$2' first"; return 1; }; }
sft() {  # output, data folders...
  local out="$1"; shift
  $W torchrun --standalone --nproc_per_node "$NPROC" train/sft_vlm.py --model "$BASE_MODEL" "${SFT_ARGS[@]}" --steps "$SFT_STEPS" \
    --data "$@" --val "$(cat "$B/vlm_dev.path")" --out "$out" &&
  $W python train/sft_vlm.py --merge "$out" --model "$BASE_MODEL" --out "${out}_merged"
}
M="models/$MODE"; mkdir -p "$M"

# ------------------------------------------------------------------ stages
do_setup() {
  local miss=()
  command -v curl >/dev/null || miss+=(curl)
  [ -n "${DISPLAY:-}" ] || command -v Xvfb >/dev/null || miss+=(xvfb)
  [ ${#miss[@]} = 0 ] || { echo "installing ${miss[*]} (asks for your Linux password)"; sudo apt-get update && sudo apt-get install -y "${miss[@]}" || return 1; }
  bash setup.sh || return 1
  local v="${GGA_VENV:-$HOME/venvs/gga}" bin
  bin="$(find "${GGA_COMP_DIR:-data/raw/competition}/kit/browsers" -type f \( -name chrome-headless-shell -o -name headless_shell -o -name chrome \) | head -1)"
  if [ -n "$bin" ] && ldd "$bin" | grep -q "not found"; then
    echo "installing Chromium's system libraries (asks for your Linux password)"
    sudo "$v/bin/python" -m playwright install-deps chromium || return 1
  fi
}
do_vllm() { bash setup.sh --vllm; }
do_smoke() {
  local jobs=3; [ "$RAM" -ge 16 ] || jobs=2
  JOBS="${JOBS:-$jobs}" ONLY="$(pick "" "unit procarcade official native")" RUN="$MODE-$(date +%m%d-%H%M%S)" bash smoke_test.sh
}
do_models() {
  local repos=("$BASE_MODEL")
  case "$SERVE" in 27b-2x5090|27b-pro6000) repos+=(Qwen/Qwen3.8-27B-FP8);; 27b-1x5090) repos=(Inferact/Qwen3.8-27B-NVFP4);; esac
  local r; for r in "${repos[@]}"; do echo "$r"; $W hf download "$r" >/dev/null || return 1; done
}
do_baseline() {
  arm "$BASE_CFG" base && arm "$BASE_CFG" actor_only skills=false coder_samples=0 portfolio=false &&
    arm "$BASE_CFG" no_skills skills=false && arm "$BASE_CFG" no_code coder_samples=0 || return 1
  start_server base "$SERVE" "${SERVE_ARGS[@]}" || return 1
  bench main --max-games "$MAX_GAMES" --arms base="$B/cfg/base.json" $(pick "actor_only=$B/cfg/actor_only.json no_skills=$B/cfg/no_skills.json" "") no_code="$B/cfg/no_code.json"
}
do_perception_data() {
  local t d; t="$(fresh perception)"; d="${t}_dev"
  $W python train/gen_perception_data.py --frames "$PERCEPTION_FRAMES" --seeds 0-400 --envs "$(pick 32 4)" --pages "$(pick 8 2)" --steps "$(pick 150 40)" --out "$t" &&
  $W python train/gen_perception_data.py --frames "$(pick 10000 200)" --seeds 0-40 --split dev --envs "$(pick 16 4)" --pages "$(pick 4 2)" --steps "$(pick 150 40)" --out "$d" || return 1
  echo "$t" >"$B/perc_train.path"; echo "$d" >"$B/perc_dev.path"
}
do_perception() {
  need "$B/perc_dev.path" perception_data || return 1
  $W python train/train_perception.py $(pick "" --smoke) --data "$(cat "$B/perc_train.path")" --val "$(cat "$B/perc_dev.path")" --out "$M/perception.pt"
}
do_hud() { $W python train/train_hud.py $(pick "--steps $HUD_STEPS" --smoke) --out "$M/hud.pt"; }
do_reflex() {
  $W python train/train_reflex_ppo.py $(pick "--steps $REFLEX_STEPS" --smoke) --out "$M/reflex.pt" || return 1
  [ "$QUICK" = 1 ] || $W python train/train_reflex_ppo.py --eval "$M/reflex.pt" --mpc
}
do_nets_ab() {
  local n arms=()
  for n in perception hud reflex; do
    [ -f "$M/$n.pt" ] || { echo "no $M/$n.pt: arm $n is left out"; continue; }
    arm "$B/cfg/base.json" "$n" "${n}_net=$M/$n.pt" && arms+=("$n=$B/cfg/$n.json")
  done
  [ ${#arms[@]} -gt 0 ] || { echo "no trained network found"; return 1; }
  start_server base "$SERVE" "${SERVE_ARGS[@]}" || return 1
  # "main" already holds the baseline's episodes, so only the new arms are played; all of them are judged together
  for n in actor_only no_skills no_code; do
    compgen -G "experiments/bench/$MODE-main/${n}__*" >/dev/null && arms+=("$n=$B/cfg/$n.json")
  done
  bench main --max-games "$MAX_GAMES" --arms base="$B/cfg/base.json" "${arms[@]}" || return 1
  $W python scripts/pipeline.py best "experiments/bench/$MODE-main" configs/submission.json "$B/cfg/submission.json"
}
do_tune_data() {
  local t d; t="$(fresh vlm)"; d="${t}_dev"
  $W python train/make_vlm_data.py --episodes "$VLM_EPISODES" --steps "$(pick 100 30)" --out "$t" &&
  $W python train/make_vlm_data.py --episodes "$(pick 100 6)" --steps "$(pick 100 30)" --seeds 0-100 --split dev --out "$d" || return 1
  echo "$t" >"$B/vlm_train.path"; echo "$d" >"$B/vlm_dev.path"
}
do_tune() { need "$B/vlm_dev.path" tune_data && sft "$M/coach" "$(cat "$B/vlm_train.path")"; }
tuned_bench() {  # arm name, merged model
  need "$2/config.json" tune && arm "$B/cfg/base.json" "$1" || return 1
  start_server "$1" "$2" "${TUNED_ARGS[@]}" || return 1
  bench main --max-games "$MAX_GAMES" --arms base="$B/cfg/base.json" "$1=$B/cfg/$1.json" --only "$1"
}
do_tuned_ab() { tuned_bench tuned "$M/coach_merged"; }
do_iterate() {
  need "$M/coach_merged/config.json" tune || return 1
  start_server tuned "$M/coach_merged" "${TUNED_ARGS[@]}" || return 1
  bench record --split train --max-games "$TRAIN_GAMES" --arms a="$B/cfg/base.json" --record || return 1
  stop_server
  $W python train/collect_traces.py "experiments/bench/$MODE-record" --out "data/traces/$MODE" || return 1
  local extra=("data/traces/$MODE"); [ -s "data/traces/$MODE/samples.jsonl" ] || { echo "no episode beat its game's average clearly: nothing new to learn from"; extra=(); [ "$QUICK" = 1 ] || return 0; }
  sft "$M/coach2" "$(cat "$B/vlm_train.path")" "${extra[@]}"
}
do_iterate_ab() { [ -e "$M/coach2_merged/config.json" ] || { echo "no second model was trained: nothing to compare"; return 0; }; tuned_bench tuned2 "$M/coach2_merged"; }
do_submission() {
  [ -n "${KAGGLE_USER:-}" ] || { echo "set KAGGLE_USER=<your kaggle user name> to build the notebook"; return 1; }
  export PATH="$HOME/.local/bin:$PATH"
  command -v kaggle >/dev/null || uv tool install -q --python 3.12 "kaggle>=2" || return 1
  [ -f third_party/public_nb/gga-agent-0-429.ipynb ] || kaggle kernels pull ozertuu/gga-agent-0-429 -p third_party/public_nb -m || return 1
  local c=configs/submission.json; [ "$QUICK" = 1 ] || [ ! -f "$B/cfg/submission.json" ] || c="$B/cfg/submission.json"
  $W python submission/build_submission.py --user "$KAGGLE_USER" --config "$c" || return 1
  echo "Built with $c. NOT uploaded. After reading the competition rules: kaggle kernels push -p submission/out, then Submit on the website."
}

# ------------------------------------------------------------------ run
failed=""
for s in $STAGES; do
  case " ${SKIP:-} " in *" $s "*) continue;; esac
  if [ -n "${ONLY:-}" ]; then case " $ONLY " in *" $s "*) ;; *) continue;; esac
  elif [ -f "$B/$s.done" ]; then echo "already done: $s"; continue; fi
  if [ "$TUNE_OK" = 0 ]; then case "$s" in tune_data|tune|tuned_ab|iterate|iterate_ab) continue;; esac; fi
  say "$s  ($(date '+%a %H:%M'))"; t=$SECONDS
  "do_$s" > >(tee -a "$B/logs/$s.log") 2>&1; rc=$?
  stop_server
  if [ $rc = 0 ]; then echo "$(date '+%F %H:%M'), $(((SECONDS - t) / 60)) min" >"$B/$s.done"; echo "ok: $s ($((SECONDS - t)) s)"
  else
    echo "FAILED: $s (log: $B/logs/$s.log)"; failed="$failed $s"
    case "$CRITICAL" in *" $s "*) die "nothing after '$s' can work without it. Fix it and run the same command again.";; esac
  fi
done
say "summary"
for s in $STAGES; do [ -f "$B/$s.done" ] && echo "done     $s  ($(cat "$B/$s.done"))" || echo "to do    $s"; done
[ -f "experiments/bench/$MODE-main/rows.jsonl" ] && echo "scores: grep 'vs base' $B/logs/*.log"
[ -z "$failed" ] || { echo "failed this time:$failed (run the same command again to retry)"; exit 1; }
