# Submission

What Kaggle runs (from `data/raw/competition/kaggle_evaluation/gga/gga_inference_server.py`):
- Your notebook puts **`agent.py`** in `/kaggle/working` (helper modules next to it are importable),
  defining `class Agent` with `step(self, obs, tools) -> Action` (see `agents/template_agent.py`).
- The notebook runs `GGAInferenceServer().run()`. `Agent()` is constructed once, before game 1
  (load models in `__init__`; startup limit about 15 min), then plays all 32 games in sequence.
- Internet off. A local model server (e.g. vLLM on localhost) is allowed. One decision may take
  up to 90 s, but the game keeps running in real time: 5 decisions/s is the maximum useful rate.
- A normal "Save & Run All" only writes a placeholder `submission.parquet`; the real scoring happens
  when Kaggle reruns the notebook against the hidden games.

Steps:
1. Test the agent locally on the 4 practice games: `bash scripts/run_official.sh agents/my_agent.py all`.
2. Upload agent code and weights as a Kaggle Dataset
   (`kaggle datasets create -p <dir>`; Kaggle CLI on Windows: `~/.local/bin/kaggle.exe`).
3. Make a notebook from `notebook_template.py`, attach the competition data and your dataset, save, and submit.
