#!/usr/bin/env bash
# Builds the Linux environment that mirrors Kaggle's: Python 3.13, the competition kit's
# pinned wheels (playwright 1.60) and Chromium, torch CUDA, and this project (editable).
# Run inside WSL Ubuntu 24.04:  bash scripts/setup_wsl.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMP="$ROOT/data/raw/competition"
VENV="${GGA_VENV:-$HOME/venvs/gga}"

if ! command -v uv >/dev/null; then
  if [ ! -x "$HOME/.uvboot/bin/uv" ]; then
    python3 -m venv "$HOME/.uvboot" && "$HOME/.uvboot/bin/pip" install -q uv
  fi
  UV="$HOME/.uvboot/bin/uv"
else
  UV="$(command -v uv)"
fi

[ -x "$VENV/bin/python" ] || "$UV" venv --python 3.13 "$VENV"
export VIRTUAL_ENV="$VENV"
"$UV" pip install --python "$VENV/bin/python" "$COMP"/kit/wheels/*.whl
"$UV" pip install --python "$VENV/bin/python" fastapi uvicorn pillow numpy pandas polars pyarrow \
    pydantic grpcio grpcio-tools protobuf opentelemetry-api opentelemetry-sdk \
    opencv-python-headless python-xlib mss matplotlib pyyaml tensorboard pytest tqdm ipykernel
"$UV" pip install --python "$VENV/bin/python" torch torchvision --index-url https://download.pytorch.org/whl/cu128
"$UV" pip install --python "$VENV/bin/python" -e "$ROOT"
"$VENV/bin/python" "$ROOT/scripts/install_readers.py" "$COMP"
chmod +x "$COMP"/kit/browsers/*/*/chrome* "$COMP"/kit/browsers/*/*/headless_shell 2>/dev/null || true

"$VENV/bin/python" - <<'PY'
import sys, torch, playwright
print("python", sys.version.split()[0], "| torch", torch.__version__, "cuda", torch.cuda.is_available())
PY
echo "WSL env ready: source $VENV/bin/activate"
