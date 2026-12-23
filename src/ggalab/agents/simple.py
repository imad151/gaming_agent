"""Reference agents: lower bounds and sanity checks."""
from __future__ import annotations

from ggalab.agents.base import Agent
from ggalab.core import Action


class NoopAgent(Agent):
    """Does nothing. Scores 0 by definition of the normalisation."""
    name = "noop"

    def act(self, obs):
        return Action("wait")


class RandomAgent(Agent):
    """Uniformly random actions."""
    name = "random"

    def act(self, obs):
        return self.action_space.sample(self.rng)


class OracleAgent(Agent):
    """Cheats by reading the toy game's state through its scripted policy. Only for toy games;
    used to check that 'optimal' is reachable and that the pipeline is correct."""
    name = "oracle"

    def bind(self, game):
        self.game = game

    def act(self, obs):
        a = self.game.oracle_action() if getattr(self, "game", None) else None
        return a or Action("wait")
