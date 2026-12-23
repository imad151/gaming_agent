"""Collects every run's summary.json into one comparison table."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ggalab.eval.runner import RUNS_DIR


def load_runs(runs_dir: Path = RUNS_DIR) -> pd.DataFrame:
    rows = []
    for p in sorted(runs_dir.glob("*/summary.json")):
        s = json.loads(p.read_text())
        row = {"run": p.parent.name, "agent": s["agent"], "mean": s["mean_normalized"],
               "seconds": s["config"]["seconds"], "mode": s["config"]["mode"],
               "seeds": len(s["config"]["seeds"]), "lat_ms": round(s["latency_ms_mean"], 1),
               "tag": s["config"].get("tag", "")}
        for g, v in s["per_game"].items():
            row[g] = v["norm"] if v["norm"] is not None else float("nan")
        rows.append(row)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("mean", ascending=False, na_position="last")
