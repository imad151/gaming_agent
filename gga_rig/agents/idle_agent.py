"""Does nothing (always `skip`). The organisers raise each game's normalisation floor to the
idle agent's score, so this should score ~0: a sanity check for the scoring pipeline."""
from gga.protocol import Action


class Agent:
    def step(self, obs, tools):
        return Action("skip", {})
