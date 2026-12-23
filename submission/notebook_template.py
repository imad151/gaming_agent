# %% [markdown]
# Generalist Gaming Agent submission (paste these cells into a Kaggle notebook).
# Attach: the competition dataset, plus a Kaggle Dataset with our agent code and weights.
# Settings: internet OFF, GPU on.

# %% Put agent.py (and any helper modules / weights it imports) into /kaggle/working
import glob, shutil, sys
from pathlib import Path

AGENT_SRC = Path("/kaggle/input/our-agent")          # <- the Kaggle Dataset holding agents/ + weights
WORK = Path("/kaggle/working")
for f in AGENT_SRC.glob("*.py"):
    shutil.copy(f, WORK / f.name)
shutil.copy(AGENT_SRC / "my_agent.py", WORK / "agent.py")   # <- the agent to submit

# %% Start the inference server (the gateway in another container calls Agent.step)
comp = next(Path(p).parent.parent for p in glob.glob("/kaggle/input/**/kaggle_evaluation/gga_gateway.py", recursive=True))
sys.path.insert(0, str(comp))
from kaggle_evaluation.gga.gga_inference_server import GGAInferenceServer

server = GGAInferenceServer()     # loads Agent() now, before any game clock starts
server.run()                      # on "Save & Run All" this only writes a placeholder submission.parquet
