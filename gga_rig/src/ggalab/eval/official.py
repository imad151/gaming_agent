"""Aggregates official-harness runs (experiments/official/<run>/<game>/episode.json)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ggalab.envs import ROOT

OFFICIAL_DIR = ROOT / "experiments" / "official"


def load_episodes(root: Path = OFFICIAL_DIR) -> pd.DataFrame:
    from ggalab.thirdparty.registry import load_registry
    tp = load_registry()
    rows = []
    for ep in sorted(root.glob("*/*/episode.json")):
        try:
            d = json.loads(ep.read_text())
        except ValueError:
            continue
        rs = d.get("render_stats") or {}
        game = d.get("game", ep.parent.name)
        unreferenced = game in tp and "reference" not in (tp[game].scoring or {})
        rows.append({
            "run": ep.parent.parent.name, "game": game,
            "agent": Path(str(d.get("agent", "?"))).stem, "minutes": d.get("minutes"),
            "status": d.get("status"), "steps": d.get("steps"),
            "score": None if unreferenced else d.get("score"),
            "kind": "native" if d.get("backend") == "native" else "browser",
            "raw": d.get("raw_best"), "speed": rs.get("speed"),
        })
    return pd.DataFrame(rows)


def leaderboard(df: pd.DataFrame) -> pd.DataFrame:
    """One row per run: mean normalized score over scored games + per-game scores."""
    if df.empty:
        return df
    from ggalab.thirdparty.registry import load_registry
    tp = set(load_registry())
    wide = df.pivot_table(index=["run", "agent", "minutes"], columns="game", values="score", aggfunc="first")
    games = list(wide.columns)
    off = [g for g in games if g not in tp]
    ours = [g for g in games if g in tp]
    wide.insert(0, "mean", wide[games].mean(axis=1, skipna=True))
    wide.insert(1, "mean_official", wide[off].mean(axis=1, skipna=True) if off else float("nan"))
    wide.insert(2, "mean_thirdparty", wide[ours].mean(axis=1, skipna=True) if ours else float("nan"))
    wide.insert(3, "n_scored", wide[games].notna().sum(axis=1))
    return wide.reset_index().sort_values("mean", ascending=False)
