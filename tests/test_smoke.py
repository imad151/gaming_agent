"""Fast checks that games, agents and the harness fit together."""
import numpy as np
import pytest

from ggalab import envs
from ggalab.agents import make_agent
from ggalab.core import Action, ActionSpace, normalize_score
from ggalab.eval.runner import EvalConfig, evaluate


@pytest.mark.parametrize("name", sorted(envs.TOY_GAMES))
def test_game_contract(name):
    g = envs.make(name)
    f = g.reset(0)
    assert f.dtype == np.uint8 and f.shape == (g.height, g.width, 3)
    space = ActionSpace()
    rng = np.random.default_rng(0)
    for _ in range(200):
        f = g.tick(space[space.sample(rng)])
    assert f.shape == (g.height, g.width, 3)
    assert isinstance(g.raw_score, float)


@pytest.mark.parametrize("name", sorted(envs.TOY_GAMES))
def test_oracle_beats_noop(name):
    space = ActionSpace()
    scores = {}
    for spec in ("noop", "oracle"):
        g = envs.make(name); g.reset(1)
        agent = make_agent(spec); agent.setup(space)
        if hasattr(agent, "bind"):
            agent.bind(g)
        for _ in range(30 * g.fps):
            a = agent.act(None)
            g.tick(a if isinstance(a, Action) else space[a])
        scores[spec] = g.raw_score
    assert scores["oracle"] > scores["noop"]


def test_normalize():
    assert normalize_score(5, 0, 10) == 0.5
    assert normalize_score(-3, 0, 10) == 0.0
    assert normalize_score(30, 0, 10) == 1.0


def test_evaluate_writes_summary(tmp_path):
    cfg = EvalConfig(games=["toy/*"], seconds=3, seeds=[0])
    run = evaluate(make_agent("random"), "random", cfg, out_root=tmp_path, verbose=False)
    assert (run / "summary.json").exists() and (run / "games.jsonl").exists()
