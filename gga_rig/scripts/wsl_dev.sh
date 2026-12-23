#!/usr/bin/env bash
# Dev helper: run any command in this rig from the current checkout without installing it.
#   scripts/wsl_dev.sh python scripts/play.py --agent agents/random_agent.py --games coin_dash --minutes 0.2
cd "$(dirname "$0")/.."
export GGA_RIG_ROOT="$PWD" PYTHONPATH="$PWD/src" GGA_HEADLESS=1
if [ -z "${GGA_COMP_DIR:-}" ]; then
  for c in "$PWD/data/raw/competition" "$PWD/../data/raw/competition"; do [ -d "$c/gga" ] && GGA_COMP_DIR="$c" && break; done
fi
export GGA_COMP_DIR
export PATH="${GGA_VENV:-$HOME/venvs/gga}/bin:$PATH"
exec "$@"
