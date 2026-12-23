"""Builds the Kaggle submission notebook from this rig.

  kaggle kernels pull ozertuu/gga-agent-0-429 -p third_party/public_nb -m      (once; the model launch cell)
  python submission/build_submission.py --user <kaggle user> --config configs/submission.json
  kaggle kernels push -p submission/out                                       (then "Submit" on the website)

Cells: our setup, ONE third-party cell (starts Qwen3.8-Flash-Next on SGLang; Apache-2.0 by dfranzen and others,
copied unchanged except for the listed sizes), our agent package, our supervisor and server cell. The
third-party cell is read from your own pulled copy; it is not shipped with the rig.
"""
import argparse
import ast
import base64
import io
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCH_MARK = "# 2. Launch Qwen3.8-Flash-Next on SGLang"
NEEDS = ("def launch_flash", "def _flash_healthy", "def _prepare_flashnext", "FLASH_PROC")

SETUP = '''# Common setup: paths, competition kit, Chromium, virtual display.
import os, sys, time
NOTEBOOK_START_TIME = time.time()
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
import subprocess
from pathlib import Path

RERUN = os.getenv("KAGGLE_IS_COMPETITION_RERUN", "").strip().lower() in {"1", "true"}
FULL_COMMIT = True                    # start the model in the commit run too: a full test before submitting
WORKING_DIR = Path("/kaggle/working")
SERVE_AT_S = 13.5 * 60                # the server must answer within 15 minutes of the start, model or not
INPUT = Path("/kaggle/input")


def find_dir(preferred, pattern):
    if Path(preferred).is_dir():
        return Path(preferred)
    hits = sorted({p.parent for p in INPUT.rglob(pattern)})
    return hits[0] if hits else None


WHEELHOUSE_DIR = find_dir("/kaggle/input/datasets/dfranzen/pennyroyal-v253", "requirements.lock")
FLASH_MODEL_DIR = find_dir("/kaggle/input/models/dfranzen/intel-qwen3.8-flash-next-w4a16-autoround/transformers/default/1",
                           "*flash-next-w4a16*/**/model.safetensors.index.json")
FLASH_DRAFT_DIR = find_dir("/kaggle/input/models/dfranzen/albucino-qwen3-8-flash-next-drafter/transformers/default/1",
                           "*flash-next-drafter*/**/model.safetensors.index.json")
SERVED_MODEL_NAME, SERVED_MODEL_PORT = "flashnext", 8001
FLASH_URL = f"http://127.0.0.1:{SERVED_MODEL_PORT}"
print(f"rerun={RERUN} wheels={WHEELHOUSE_DIR} model={FLASH_MODEL_DIR} drafter={FLASH_DRAFT_DIR}")
assert WHEELHOUSE_DIR and FLASH_MODEL_DIR, "attach the model and wheel datasets (kernel-metadata.json lists them)"

harness = next(INPUT.rglob("gga/protocol.py")).parents[1]
kit = harness / "kit"
chromium = subprocess.Popen(f"cp -r {kit}/browsers /tmp && chmod -R +x /tmp/browsers && dpkg -i {kit}/debs/*.deb > /dev/null 2>&1", shell=True)
subprocess.run(f"pip install -q --no-index --find-links {kit}/wheels playwright", shell=True, check=True)
subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1920x1080x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
sys.path.insert(0, str(harness))
os.environ.update(GGA_ROOT=str(harness), DISPLAY=":99", PLAYWRIGHT_BROWSERS_PATH="/tmp/browsers")
print(f"setup done after {time.time() - NOTEBOOK_START_TIME:.0f}s")
'''

SERVE = '''# Watch the model server, wait for it as long as the start-up limit allows, then serve the agent.
import contextlib, json, os, signal, threading, time, urllib.request


def _one_token(url=FLASH_URL):
    body = {"model": SERVED_MODEL_NAME, "messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 4, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status == 200


def supervise():
    """Relaunch a server process that has exited, at most three times."""
    left = 3
    while left:
        time.sleep(5)
        if FLASH_PROC is not None and FLASH_PROC.poll() is not None:
            print(f"model server exited with {FLASH_PROC.returncode}; relaunching")
            show_log_tail()
            left -= 1
            time.sleep(5)
            launch_flash()


threading.Thread(target=supervise, daemon=True).start()
ready = False
while time.time() - NOTEBOOK_START_TIME < SERVE_AT_S and not ready:
    if _flash_healthy():
        with contextlib.suppress(Exception):
            ready = _one_token()
    time.sleep(2)
print(f"model ready: {ready} after {time.time() - NOTEBOOK_START_TIME:.0f}s")
if chromium.wait():
    print("warning: the Chromium install returned an error")
from kaggle_evaluation.gga.gga_inference_server import GGAInferenceServer
GGAInferenceServer().run()
'''


def payload(config: dict, weights: list[Path]) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((ROOT / "src" / "apex").rglob("*.py")):
            z.write(p, "apex/" + p.relative_to(ROOT / "src" / "apex").as_posix())
        z.writestr("agent.py", (ROOT / "agents" / "apex_agent.py").read_text(encoding="utf-8"))
        z.writestr("apex_config.json", json.dumps(config, indent=1))
        for w in weights:
            z.write(w, f"models/{w.name}")
    b64 = base64.b64encode(buf.getvalue()).decode()
    lines = "\n".join(b64[i:i + 4000] for i in range(0, len(b64), 4000))
    return ('# The APEX agent (source: src/apex of the rig, packed). MIT.\n'
            'import base64, io, os, zipfile\nOUT = os.environ.get("APEX_OUT", "/kaggle/working")\n'
            f'PACK = """{lines}"""\n'
            'zipfile.ZipFile(io.BytesIO(base64.b64decode(PACK))).extractall(OUT)\n'
            'os.environ["APEX_CONFIG"] = os.path.join(OUT, "apex_config.json")\n'
            'print(sorted(os.listdir(OUT)))\n')


def launch_cell(nb: Path, sizes: dict) -> str:
    cells = ["".join(c["source"]) for c in json.loads(nb.read_text(encoding="utf-8"))["cells"] if c["cell_type"] == "code"]
    hits = [c for c in cells if LAUNCH_MARK in c[:600]]
    if len(hits) != 1 or any(n not in hits[0] for n in NEEDS):
        raise SystemExit(f"{nb}: the model launch cell was not found; the public notebook has changed")
    src = hits[0]
    for k, v in sizes.items():
        src, n = re.subn(rf"(?m)^(    {k}=)[^,\n]+(,.*)$", rf"\g<1>{v}\g<2>", src)
        if n != 1:
            raise SystemExit(f"size {k} not found in the launch cell")
    head = ("# THIRD-PARTY CELL, Apache License 2.0 (http://www.apache.org/licenses/LICENSE-2.0), not covered by our MIT licence.\n"
            "# Source: https://www.kaggle.com/code/ozertuu/gga-agent-0-429 ; original authors named below (dfranzen, Tufa Labs' Duck\n"
            f"# harness, nihilisticneuralnet). Changed by us: only these sizes: {sizes}.\n")
    return head + src


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", required=True, help="your Kaggle user name")
    ap.add_argument("--slug", default="gga-apex")
    ap.add_argument("--config", default="configs/submission.json")
    ap.add_argument("--launch-nb", default="third_party/public_nb/gga-agent-0-429.ipynb")
    ap.add_argument("--max-requests", type=int, default=6, help="parallel requests; lower it if the server runs out of memory")
    ap.add_argument("--context", type=int, default=32768)
    ap.add_argument("--out", default="submission/out")
    a = ap.parse_args()
    cfg = json.loads((ROOT / a.config).read_text(encoding="utf-8"))
    weights = []
    for f in ("reflex_net", "perception_net", "hud_net"):
        if cfg.get(f):
            p = ROOT / cfg[f]
            if not p.is_file():
                raise SystemExit(f"{f}: {p} is missing; train it or clear the setting in {a.config}")
            weights.append(p)
            cfg[f] = f"models/{p.name}"
    launch = launch_cell(ROOT / a.launch_nb, {"MAXREQ": a.max_requests, "CUDAGRAPH_MAXBS": a.max_requests, "CTX": a.context,
                                              "MAMBA_CACHE": 8 * a.max_requests})
    md = ("# APEX: a never-blocking actor, a thinking coach and measured controllers\n\nOwn code: MIT. The cell marked THIRD-PARTY "
          "starts the model server; it is Apache-2.0 work of others and is kept separate. Model and wheels: `dfranzen`.")
    pack = payload(cfg, weights)
    cells = [("markdown", md), ("code", SETUP), ("code", launch), ("code", pack), ("code", SERVE)]
    for kind, src in cells:
        if kind == "code":
            ast.parse(src)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    nb = {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
          "cells": [{"cell_type": k, "id": f"c{i}", "metadata": {}, "source": s.splitlines(True),
                     **({"outputs": [], "execution_count": None} if k == "code" else {})} for i, (k, s) in enumerate(cells)]}
    (out / f"{a.slug}.ipynb").write_text(json.dumps(nb), encoding="utf-8")
    meta = {"id": f"{a.user}/{a.slug}", "title": a.slug, "code_file": f"{a.slug}.ipynb", "language": "python", "kernel_type": "notebook",
            "is_private": True, "enable_gpu": True, "enable_internet": False, "machine_shape": "NvidiaRtxPro6000",
            "dataset_sources": ["dfranzen/pennyroyal-v253"], "kernel_sources": ["ozertuu/gga-0-397-sglang-cache-builder"],
            "competition_sources": ["generalist-gaming-agent"],
            "model_sources": ["dfranzen/albucino-qwen3-8-flash-next-drafter/Transformers/default/1",
                              "dfranzen/intel-qwen3.8-flash-next-w4a16-autoround/Transformers/default/1"]}
    (out / "kernel-metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{out / (a.slug + '.ipynb')}: {(out / (a.slug + '.ipynb')).stat().st_size / 1e6:.1f} MB, weights {[w.name for w in weights]}")


if __name__ == "__main__":
    main()
