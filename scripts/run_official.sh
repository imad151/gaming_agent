#!/usr/bin/env bash
# Thin wrapper over scripts/play.py (inside WSL/Linux).
#   bash scripts/run_official.sh agents/random_agent.py off_line 1
#   bash scripts/run_official.sh agents/random_agent.py official          # 4 practice games, 10 min
#   bash scripts/run_official.sh agents/random_agent.py everything 2      # + our third-party games
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${GGA_VENV:-$HOME/venvs/gga}"
AGENT="$1"; GAMES="${2:-official}"; MINUTES="${3:-}"
shift $(( $# < 3 ? $# : 3 ))
[ "$GAMES" = all ] && GAMES=official
cd "$ROOT"
exec "$VENV/bin/python" scripts/play.py --agent "$AGENT" --games "$GAMES" ${MINUTES:+--minutes "$MINUTES"} "$@"
