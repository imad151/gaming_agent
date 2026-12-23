# Project notes for Claude

- Kaggle "Generalist Gaming Agent" workspace. README.md has the task, environments and workflow.
- The official contract is `agent.py` → `class Agent: step(obs, tools) -> Action` (`gga.protocol`).
  The authoritative docs are `data/raw/competition/submission/agent.py` and `gga/protocol.py`. Read them before changing agent code.
- Two environments:
  - WSL `~/venvs/gga` (Python 3.13, the same as Kaggle) runs games: `python scripts/play.py --agent <agent.py> --games <ids|official|thirdparty|everything> [--minutes N]` from `/mnt/c/Users/lappy/Desktop/gaming_agent_kaggle`, or `scripts/official.ps1` from Windows. `GGA_HEADLESS=1` is used because there's no sudo for Xvfb here.
  - Windows `.venv` (Python 3.10) runs the toy simulator and analysis.
- Our package is `ggalab`. Never name anything `gga`: that is the official harness package.
- Local scores for the practice games come from our readers (`src/ggalab/local_readers.py`), which the harness copy loads automatically. cavebots is unscored.
- Kaggle CLI: `~/.local/bin/kaggle.exe` (2.x, uv tool on Python 3.12). The token is in `~/.kaggle/access_token`. The venv's kaggle 1.7 cannot read that token.
- Local machine: RTX 4060 laptop, used for development only.
- Running games: `scripts/play.py` handles both official and third-party games. Browser games run in a run-local harness copy (`ggalab/thirdparty/harness.py`, `build/harness/`) that leaves `data/raw` unchanged. Native games run in `ggalab/native` (X11 via Xvfb or `$DISPLAY`/WSLg; the Windows driver is experimental). The third-party registry is `third_party/games.json`; see `third_party/README.md`.
- The repo will be shared with a collaborator who has 2x RTX 5090: don't design around this laptop's limits.
- Run `.venv\Scripts\python -m pytest -q` after changing ggalab core, envs or eval.
- `gga_rig/` is the standalone training/test rig (own README, `docs/STRATEGY.md`, agent package `apex`). It is copied to another PC, so nothing in it may import from outside, and competition data or tokens must never be put in it. Its `src/ggalab` is an adapted copy. Tests: `bash gga_rig/scripts/wsl_dev.sh python -m pytest -q tests/test_apex.py` in WSL; everything: `gga_rig/smoke_test.sh`.
