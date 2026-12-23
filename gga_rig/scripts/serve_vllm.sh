#!/usr/bin/env bash
# Starts the model server on http://127.0.0.2:8001 (foreground). Flags follow recipes.vllm.ai/Qwen/Qwen3.8-27B (read 2026-12-22).
#   scripts/serve_vllm.sh 27b-2x5090      FP8, tensor parallel over both cards (default)
#   scripts/serve_vllm.sh 27b-1x5090      NVFP4 on one card (GPU=0|1), leaves the other free for training
#   scripts/serve_vllm.sh 27b-pro6000     the Kaggle card
#   scripts/serve_vllm.sh /path/to/merged_model [extra vllm flags]
set -euo pipefail
PRESET="${1:-27b-2x5090}"; shift || true
V="${VLLM_VENV:-$HOME/venvs/vllm}"
[ -x "$V/bin/vllm" ] || { echo "vLLM is not installed: bash setup.sh --vllm"; exit 1; }
export VLLM_USE_RUST_FRONTEND=1
# 127.0.0.2 is this machine too. With networkingMode=mirrored, WSL sends 127.0.0.1 through Windows, and a port that vLLM
# reserves more than 60 s before it listens (loading a big model) then refuses every connection for good (measured).
COMMON=(--host "${VLLM_BIND:-127.0.0.2}" --port "${PORT:-8001}" --served-model-name local --reasoning-parser qwen3 --max-num-seqs 8
        --limit-mm-per-prompt '{"image":6}' --enable-prefix-caching)
MTP=(--speculative-config '{"method":"mtp","num_speculative_tokens":3}')
case "$PRESET" in
  27b-2x5090)  exec "$V/bin/vllm" serve Qwen/Qwen3.8-27B-FP8 --tensor-parallel-size 2 --max-model-len 65536 "${MTP[@]}" "${COMMON[@]}" "$@" ;;
  27b-1x5090)  export CUDA_VISIBLE_DEVICES="${GPU:-0}"
               exec "$V/bin/vllm" serve Inferact/Qwen3.8-27B-NVFP4 --max-model-len 32768 --kv-cache-dtype fp8 --enforce-eager "${MTP[@]}" "${COMMON[@]}" "$@" ;;
  27b-pro6000) exec "$V/bin/vllm" serve Qwen/Qwen3.8-27B-FP8 --max-model-len 65536 "${MTP[@]}" "${COMMON[@]}" "$@" ;;
  *)           exec "$V/bin/vllm" serve "$PRESET" --max-model-len 65536 "${COMMON[@]}" "$@" ;;
esac
