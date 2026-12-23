"""ProcArcade: every family starts, scores, ends, restarts and reports consistent ground truth.
Run in WSL: scripts/wsl_dev.sh python -m pytest -q tests/test_procarcade.py   (about a minute, 2 pages)."""
import numpy as np
import pytest

pytest.importorskip("playwright")
from procarcade import FAMILIES, SPLITS, VecProcArcade, split_of  # noqa: E402
from procarcade.env import browsers_path  # noqa: E402

if browsers_path() is None:
    pytest.skip("no Chromium (set PLAYWRIGHT_BROWSERS_PATH or GGA_COMP_DIR)", allow_module_level=True)

SEEDS = (1, 2, 1001)
VARIANTS = [(f, s) for f in FAMILIES for s in SEEDS]
CLASSES = {"player", "enemy", "hazard", "pickup", "goal", "projectile", "platform", "ui_button", "hud"}
SECONDS = {"match": 240, "breakout": 180}          # slower games need longer to tell players apart


@pytest.fixture(scope="module")
def vec():
    with VecProcArcade(len(VARIANTS), pages=2, size=(320, 200)) as v:
        yield v


@pytest.fixture(scope="module")
def played(vec):
    """60 s of scripted play of every variant: the infos of each decision, and some pictures."""
    obs, infos = vec.reset(VARIANTS)
    log, pics = [infos], [obs]
    for k in range(300):
        vec.flags["pixels"] = k % 60 == 59
        obs, infos = vec.step("oracle")
        log.append(infos)
        if vec.flags["pixels"]:
            pics.append(obs)
    vec.flags["pixels"] = True
    return log, pics


@pytest.fixture(scope="module")
def scores(vec):
    out = {}
    for secs in {SECONDS.get(f, 90) for f in FAMILIES}:
        jobs = [(f, s, p, r) for f, s in VARIANTS if SECONDS.get(f, 90) == secs
                for p, r in (("oracle", 0), ("idle", 0), ("random", 0), ("random", 1))]
        out.update(zip(jobs, vec.rollouts(jobs, secs)))
    return out


def test_splits():
    assert len(FAMILIES) == 14 and len(SPLITS["holdout"]) >= 3 and len(SPLITS["dev"]) == 2
    assert all(split_of(f, 1000) == "holdout" for f in FAMILIES)


@pytest.mark.parametrize("family", FAMILIES)
def test_starts_with_the_briefs_input(played, family):
    log, _ = played
    words = {"space": "press space", "enter": "press enter", "any": "press any key"}
    for i in (i for i, v in enumerate(VARIANTS) if v[0] == family):
        first = log[0][i]
        assert first["state"] == "menu" and first["score"] == 0
        ctl = first["brief"]["controls"].lower().split(".")[0]
        act = first["oracle"]
        if act["buttons"]:
            assert "click" in ctl
        else:
            assert any(w in ctl for w in words.values()) and act["keys"][0].lower() in ("space", "enter")
        assert any(step[i]["state"] == "playing" for step in log[:12]), first["brief"]["controls"]


@pytest.mark.parametrize("family", FAMILIES)
def test_menu_ignores_other_input(vec, family):
    vec.reset([(family, s) for s in SEEDS])
    for i, _ in enumerate(SEEDS):
        assert vec.evaluate("i => { const g = new PA.Game(...i); g.advance(600); return g.state; }", [family, SEEDS[i]]) == "menu"


@pytest.mark.parametrize("family", FAMILIES)
def test_oracle_beats_idle_and_random(scores, family):
    for s in SEEDS:
        best = scores[family, s, "oracle", 0]["best"]
        others = {p: scores[family, s, p, r]["best"] for p, r in (("idle", 0), ("random", 0), ("random", 1))}
        assert best > max(others.values()), (s, best, others)


@pytest.mark.parametrize("family", FAMILIES)
def test_ends_and_restarts(vec, family):
    """The run is ended, the brief's restart input is given, and a new run starts from 0."""
    js = """([f, s]) => { const g = new PA.Game(f, s), seen = [];
      const go = (n, want) => { for (let i = 0; i < n && g.state !== want; i++) { g.apply(g.oracle()); g.advance(12); } seen.push(g.state); };
      go(20, 'playing'); for (let i = 0; i < 50; i++) { g.apply(g.oracle()); g.advance(12); }
      g.end(); seen.push(g.state); g.apply({}); g.advance(300); seen.push(g.state);     // no input: stays over
      go(20, 'playing'); return { seen, score: g.score, runs: g.runs, t: g.t }; }"""
    for s in SEEDS:
        r = vec.evaluate(js, [family, s])
        assert r["seen"] == ["playing", "terminal", "terminal", "playing"], (s, r)
        assert r["runs"] == 2 and r["score"] < 10 and r["t"] < 0.3


def test_runs_end_without_help(scores):
    """Bad play ends runs by itself in most families (a puzzle or a manual-wave game may wait for ever)."""
    ended = {f for f in FAMILIES for s in SEEDS if any(scores[f, s, p, 0]["ends"] for p in ("idle", "random", "oracle"))}
    assert len(ended) >= 11, sorted(set(FAMILIES) - ended)


@pytest.mark.parametrize("family", FAMILIES)
def test_objects(played, family):
    log, _ = played
    for i in (i for i, v in enumerate(VARIANTS) if v[0] == family):
        seen = set()
        for step in log[::3]:
            info = step[i]
            w, h = info["viewport"]
            for o in info["objects"]:
                assert o["cls"] in CLASSES
                assert o["x"] >= 0 and o["y"] >= 0 and o["x"] + o["w"] <= w + 0.2 and o["y"] + o["h"] <= h + 0.2, (o, w, h)
                assert o["w"] > 0 and o["h"] > 0
                seen.add(o["cls"])
            assert info["state"] in ("menu", "playing", "terminal")
        assert len(seen) >= 2


@pytest.mark.parametrize("family", FAMILIES)
def test_pictures(played, family):
    _, pics = played
    for i in (i for i, v in enumerate(VARIANTS) if v[0] == family):
        frames = [p[i] for p in pics]
        assert all(f.shape == (200, 320, 3) and f.dtype == np.uint8 and f.std() > 3 for f in frames)
        assert any((frames[0] != f).mean() > 0.01 for f in frames[1:])


@pytest.mark.parametrize("family", FAMILIES)
def test_deterministic_and_frame_rate_free(vec, family):
    """The same inputs give the same game, whether time comes in 20 fps frames or 60 fps ones."""
    js = """([f, s]) => { const run = chunk => { const g = new PA.Game(f, s), out = [];
        for (let i = 0; i < 200; i++) { g.apply(g.oracle()); for (let k = 0; k < 12; k += chunk) g.advance(chunk); if (i % 20 === 0) out.push([g.score, g.state, JSON.stringify(g.objects())]); }
        return JSON.stringify(out); };
      return [run(12) === run(12), run(3) === run(1)]; }"""
    assert vec.evaluate(js, [family, 2]) == [True, True]
