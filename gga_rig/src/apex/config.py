"""All knobs in one place. Override with a JSON file (APEX_CONFIG=path) or APEX_<FIELD>=value."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields


def resolve_path(p: str) -> str:
    """Relative paths are looked up next to the package's root (the rig, or the submission folder)."""
    if not p or os.path.isabs(p) or os.path.exists(p):
        return p
    here = os.path.dirname(os.path.abspath(__file__))
    for root in (os.path.dirname(here), os.path.dirname(os.path.dirname(here))):
        if os.path.exists(os.path.join(root, p)):
            return os.path.join(root, p)
    return p


@dataclass
class Config:
    # --- model server (OpenAI compatible: SGLang, vLLM, scripts/serve_hf.py) ---
    llm: str = "openai"                 # openai | mock | none
    llm_url: str = "http://127.0.0.1:8001"
    llm_model: str = "local"
    llm_wait_s: float = 0.0             # block this long in __init__ for the server to come up
    # --- actor: fast one-line commands ---
    actor: bool = True
    actor_inflight: int = 2             # pipelined requests: throughput without waiting for latency
    actor_gap_s: float = 0.2            # game time between two launches
    actor_stale_s: float = 1.6          # drop a reply whose frame is older than this
    actor_max_tokens: int = 56
    actor_side: int = 1024
    # --- coach: slow, thinking, parallel ---
    coach: bool = True
    coach_period_s: float = 15.0
    coach_min_gap_s: float = 5.0
    coach_think_tokens: int = 2000
    coach_max_tokens: int = 1400
    coach_stale_s: float = 45.0
    coach_side: int = 1024
    coder_samples: int = 3              # parallel controller candidates per coding round
    coder_period_s: float = 60.0
    overlays: bool = True               # coordinate ticks and motion arrows on model images
    # --- policies ---
    skills: bool = True                 # ready-made controllers driven by the coach's role spec
    reflex_net: str = ""                # weights of the PPO reflex network ("" = off)
    perception_net: str = ""            # weights of the ProcArcade perception network ("" = off)
    hud_net: str = ""                   # weights of the HUD digit reader ("" = coach readings only)
    portfolio: bool = True              # choose between policies by measured score
    explore_frac: float = 0.55          # share of the episode in which untested arms are tried
    slice_s: float = 25.0               # length of one trial in games that never end a run
    # --- life cycle ---
    frozen_eps: float = 2e-4            # share of changed pixels under which a screen is "still"
    frozen_steps: int = 12
    # --- misc ---
    seed: int = 0
    record_dir: str = ""                # save every model call (prompt, images, reply) here for training ("" = off)
    log_path: str = ""                  # jsonl trace of decisions ("" = off)

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        path = os.environ.get("APEX_CONFIG")
        if path:
            with open(resolve_path(path), encoding="utf-8") as f:     # the harness runs in another folder
                data = json.load(f)
            known = {f.name for f in fields(cls)}
            bad = [k for k in data if k not in known and not k.startswith("_")]
            if bad:
                raise ValueError(f"{path}: unknown settings {bad}")
            for k, v in data.items():
                if k in known:
                    setattr(cfg, k, v)
        for f in fields(cls):
            raw = os.environ.get("APEX_" + f.name.upper())
            if raw is None:
                continue
            t = type(getattr(cfg, f.name))
            setattr(cfg, f.name, raw.lower() in ("1", "true", "yes") if t is bool else t(raw))
        for name in ("reflex_net", "perception_net", "hud_net"):
            setattr(cfg, name, resolve_path(getattr(cfg, name)))
        root = os.environ.get("GGA_RIG_ROOT")
        for name in ("record_dir", "log_path"):
            v = getattr(cfg, name)
            if v and root and not os.path.isabs(v):
                setattr(cfg, name, os.path.join(root, v))
        if cfg.llm.startswith("spec:"):
            cfg.llm = "spec:" + resolve_path(cfg.llm[5:])
        return cfg
