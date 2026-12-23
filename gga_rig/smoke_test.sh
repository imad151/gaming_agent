#!/usr/bin/env bash
# Runs every part of the rig once, briefly: does it RUN, not how good it is.
#   bash smoke_test.sh                     all stages; independent stages side by side
#   JOBS=1 bash smoke_test.sh              one at a time (under 16 GB of memory)
#   RUN=a ONLY="unit ppo" bash smoke_test.sh     some stages; the same RUN name adds to the same folder
# Every run gets its own folder, build/smoke/<run>/, with one log per stage. Nothing is deleted.
set -u
cd "$(dirname "$0")"
W="bash scripts/wsl_dev.sh"; JOBS="${JOBS:-3}"; T="${STAGE_TIMEOUT:-600}"
L="build/smoke/${RUN:-$(date +%m%d-%H%M%S)}"; OUT="$L/out"
mkdir -p "$OUT"
stage() {  # name, command
  [ -n "${ONLY:-}" ] && [[ " $ONLY " != *" $1 "* ]] && return
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
  ( s=$SECONDS; timeout "$T" bash -c "set -o pipefail; $2" >"$L/$1.log" 2>&1 </dev/null; rc=$?; echo $rc >"$L/$1.rc"
    [ $rc = 0 ] && echo "ok    $1 ($((SECONDS - s)) s)" || echo "FAIL  $1 (exit $rc, $((SECONDS - s)) s): $L/$1.log" ) &
}
N=$(date +%s)
game() {  # config, game, minutes, name
  echo "export APEX_CONFIG=$1; $W python scripts/play.py --agent agents/apex_agent.py --games $2 --minutes $3 --out $OUT/$4_$N && ! grep -sq Traceback $OUT/$4_$N/agent.log"
}
stage unit       "$W python -m pytest -q tests/test_apex.py"
stage procarcade "$W python -m pytest -q tests/test_procarcade.py tests/test_training_data.py"
stage play_html  "$(game configs/mock.json coin_dash 0.5 coin)"
stage play_pa    "$(game configs/mock.json pa_dodge_1 0.5 pa)"
stage official   "$(game configs/mock.json off_line 0.5 official)"
stage native     "$(game configs/mock.json tk_catch 0.4 native)"
stage bench      "$W python scripts/bench.py --arms a=configs/mock.json b=configs/no_llm.json --games pa_dodge_1 --repeats 2 --minutes 0.3 --jobs 1 --record --name smoke_$N && $W python train/collect_traces.py experiments/bench/smoke_$N --out $OUT/traces_$N"
stage ppo        "$W python train/train_reflex_ppo.py --smoke --out $OUT/reflex.pt"
stage perception "$W python train/gen_perception_data.py --frames 400 --envs 4 --pages 2 --steps 40 --seeds 0-20 --out $OUT/perc_$N && $W python train/train_perception.py --smoke --data $OUT/perc_$N --out $OUT/perception.pt"
stage hud        "$W python train/train_hud.py --smoke --out $OUT/hud.pt"
stage sft        "$W python train/make_vlm_data.py --episodes 8 --envs 4 --pages 2 --steps 30 --seeds 0-20 --out $OUT/vlm_$N && $W python train/sft_vlm.py --model Qwen/Qwen3.5-0.8B --data $OUT/vlm_$N --val $OUT/vlm_$N --kinds actor --steps 4 --accum 2 --side 256 --rank 8 --out $OUT/lora"
wait
stage nets       "export APEX_REFLEX_NET=$OUT/reflex.pt APEX_PERCEPTION_NET=$OUT/perception.pt APEX_HUD_NET=$OUT/hud.pt; $(game configs/spec_coin_dash.json coin_dash 0.5 nets) && ! grep -q 'not loaded' $OUT/nets_$N/agent.log"
stage llm        "$W python scripts/serve_hf.py --model Qwen/Qwen3.5-0.8B --port 8017 & S=\$!; trap 'pkill -P \$S; kill \$S' EXIT; for i in \$(seq 90); do curl -sf -m 5 127.0.0.1:8017/health && break; sleep 2; done; export APEX_LLM_URL=http://127.0.0.1:8017 APEX_LOG_PATH=$OUT/llm_$N.jsonl; $(game configs/hf_small.json coin_dash 0.8 llm) && grep -c '\"who\": \"actor\", \"cmd\": \"[^\"]' $OUT/llm_$N.jsonl"
wait
n=$(cat "$L"/*.rc | grep -vc '^0$')
echo; [ "$n" = 0 ] && echo "all stages ran ($L)" || echo "$n stage(s) failed ($L)"
exit "$n"
