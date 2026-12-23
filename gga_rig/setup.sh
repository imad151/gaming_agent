#!/usr/bin/env bash
# One-time setup on a fresh WSL2 Ubuntu 24.04 (or any Linux with an NVIDIA driver). No sudo needed, except
# for Chromium's system libraries when they are missing (the script tells you the command).
#   bash setup.sh            games, agent, training            (venv ~/venvs/gga, Python 3.13 like Kaggle)
#   bash setup.sh --vllm     the model server as well          (venv ~/venvs/vllm, Python 3.12)
# Keep this folder on the Linux disk (~/gga_rig), not under /mnt/c: file access there is many times slower.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$PWD"; V="${GGA_VENV:-$HOME/venvs/gga}"; VL="${VLLM_VENV:-$HOME/venvs/vllm}"
COMP="${GGA_COMP_DIR:-$ROOT/data/raw/competition}"
say() { printf '\n=== %s\n' "$*"; }
case "$ROOT" in /mnt/*) echo "note: $ROOT is on the Windows disk; copy the folder to ~ for speed";; esac

say "uv"
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv || echo "WARNING: no NVIDIA GPU visible (install the driver on WINDOWS, not in WSL)"

if [ "${1:-}" = "--vllm" ]; then
  say "vLLM in $VL"
  [ -x "$VL/bin/python" ] || uv venv --python 3.12 "$VL"
  uv pip install --python "$VL/bin/python" -U "vllm>=0.26" "transformers>=5.8.0" --torch-backend auto
  "$VL/bin/vllm" --version
  exit 0
fi

say "competition files in $COMP"
if [ ! -f "$COMP/gga/protocol.py" ]; then
  # Not bundled: they may only go to people who accepted the rules. Accept them on the website first.
  [ -f "$HOME/.kaggle/access_token" ] || [ -f "$HOME/.kaggle/kaggle.json" ] || [ -n "${KAGGLE_API_TOKEN:-}" ] || {
    echo "Create a token at https://www.kaggle.com/settings and save it as ~/.kaggle/access_token (chmod 600), then run this again."; exit 1; }
  uv tool install -q --python 3.12 "kaggle>=2" || true
  mkdir -p "$COMP"
  (cd "$COMP" && kaggle competitions download -c generalist-gaming-agent -p . && python3 -m zipfile -e generalist-gaming-agent.zip . && rm generalist-gaming-agent.zip)
fi
[ -f "$COMP/gga/protocol.py" ] || { echo "no gga/protocol.py in $COMP: look at how the archive unpacked"; exit 1; }
chmod -R u+x "$COMP"/kit/browsers 2>/dev/null || true

say "Python 3.13 environment in $V"
[ -x "$V/bin/python" ] || uv venv --python 3.13 "$V"
P="$V/bin/python"
uv pip install --python "$P" "$COMP"/kit/wheels/*.whl
uv pip install --python "$P" fastapi uvicorn pillow numpy pandas pyarrow pydantic grpcio grpcio-tools protobuf \
  opentelemetry-api opentelemetry-sdk opencv-python-headless python-xlib mss matplotlib pyyaml pytest tqdm huggingface_hub
uv pip install --python "$P" torch torchvision --index-url https://download.pytorch.org/whl/cu128
uv pip install --python "$P" "transformers>=5.8.0" "peft>=0.19" accelerate bitsandbytes
uv pip install --python "$P" -e "$ROOT"
export GGA_COMP_DIR="$COMP"
bash scripts/wsl_dev.sh python scripts/install_readers.py "$COMP"

say "Chromium"
BIN="$(find "$COMP/kit/browsers" -type f \( -name 'chrome-headless-shell' -o -name headless_shell -o -name chrome \) | head -1)"
if [ -n "$BIN" ] && ldd "$BIN" | grep -q "not found"; then
  echo "Chromium misses these system libraries:"; ldd "$BIN" | grep "not found"
  echo "Run:  sudo $P -m playwright install-deps chromium"
fi
say "Check"
"$P" -c "import torch, playwright; print('torch', torch.__version__, 'GPUs', torch.cuda.device_count(), [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])"
echo "Next: bash smoke_test.sh"
