#!/usr/bin/env bash
# One short run of the APEX agent with a trace summary:  scripts/quick.sh <game> <minutes> [config]
set -u
cd "$(dirname "$0")/.."
G="$1"; M="${2:-0.5}"; C="${3:-configs/mock.json}"
T="$(mktemp /tmp/apex_XXXX.jsonl)"; OUT="$PWD/experiments/quick/$(date +%H%M%S)_$G"
APEX_CONFIG="$PWD/$C" APEX_LOG_PATH="$T" timeout 240 bash scripts/wsl_dev.sh python scripts/play.py --agent agents/apex_agent.py --games "$G" --minutes "$M" --out "$OUT" </dev/null >"$T.out" 2>&1
grep -E "selected ok|status|Error|error" "$T.out" | head -5; grep -E "^\s*$G " "$T.out"
tail -14 "$OUT/agent.log" | cut -c1-420
bash scripts/wsl_dev.sh python scripts/trace_summary.py "$T"
echo "run: $OUT"
