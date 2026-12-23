"""Agent registry. Spec strings: 'random', 'noop', 'oracle', 'cnn:<checkpoint.pt>'.
Register new agents in AGENTS (or pass 'module.path:ClassName')."""
from __future__ import annotations

import importlib

from ggalab.agents.base import Agent
from ggalab.agents.simple import NoopAgent, OracleAgent, RandomAgent

AGENTS = {"noop": NoopAgent, "random": RandomAgent, "oracle": OracleAgent}


def make_agent(spec: str) -> Agent:
    if spec in AGENTS:
        return AGENTS[spec]()
    if spec == "cnn" or spec.startswith("cnn:"):
        from ggalab.agents.cnn import CNNAgent
        return CNNAgent(spec.split(":", 1)[1] if ":" in spec else None)
    if ":" in spec:  # module.path:ClassName
        mod, cls = spec.rsplit(":", 1)
        return getattr(importlib.import_module(mod), cls)()
    raise KeyError(f"Unknown agent {spec!r}. Known: {sorted(AGENTS)} or cnn:<ckpt> or module:Class")
