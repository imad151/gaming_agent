"""The agent without browser or model: scripts/wsl_dev.sh python -m pytest -q tests/test_apex.py  (seconds)."""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from apex import controllers, programs
from apex.agent import Agent
from apex.config import Config
from apex.lifecycle import _AGAIN, _START, Lifecycle, commands_for
from apex.llm import make_backend
from apex.mpc import DIRS, lead_point, plan_move
from apex.portfolio import Arm, Portfolio, ScoreTrack
from apex.skills import SKILLS, Ctx
from apex.spec import GameSpec, Role, extract_json, label, parse_spec
from apex.vision import Eyes, Obj, content_box

RED, GREEN, WHITE = (230, 40, 40), (40, 220, 60), (240, 240, 240)


def obj(x, y, vx=0.0, vy=0.0, w=30.0, h=30.0):
    return Obj(x, y, w, h, 50, RED, vx, vy)


def scene(things, size=(640, 360), bg=(20, 20, 30)):
    a = np.full((size[1], size[0], 3), bg, np.uint8)
    for x, y, w, h, rgb in things:
        cv2.rectangle(a, (int((x - w / 2) * size[0] / 1000), int((y - h / 2) * size[1] / 1000)),
                      (int((x + w / 2) * size[0] / 1000), int((y + h / 2) * size[1] / 1000)), rgb, -1)
    return a


# ------------------------------------------------------------------------------------------- commands
@pytest.mark.parametrize("line", ["tap Space 3", "hold a+w 400", "hold d+Mouse 500 300", "click 10 990", "rclick 5 5", "clicks 500 500 8",
                                  "move 100 100; tap e", "drag 100 100 900 900", "scroll 500 500 -300", "type Hello you", "wait 300; tap Enter"])
def test_every_command_is_legal_for_the_harness(line):
    ops = programs.parse(line)
    assert ops, line
    c = programs.Compiler(1280, 720).compile(ops)
    if c.tool == "scroll":
        return
    assert c.tool == "sequence" and 1 <= len(c.params["steps"]) <= 200
    for s in c.params["steps"]:
        assert isinstance(s["duration_frames"], int) and s["duration_frames"] >= 0 and len(s["keys"]) <= 8
        assert 0 <= s.get("x", 0) < 1280 and 0 <= s.get("y", 0) < 720
    assert programs.parse(programs.fmt(ops)), "fmt gives a readable line"


@pytest.mark.parametrize("line,want", [("Hold ArrowRight 500ms", "hold ArrowRight 500"), ("- click(500, 300)", "click 500 300"), ("click 500, 300", "click 500 300"),
                                       ("wait 1.5s", "wait 1500"), ("hold s 300", "hold s 300"), ("tap s", "tap s"), ("tap 5", "tap 5"), ("hold d+Mouse 500, 300", "hold d+Mouse 500 300"),
                                       ("type a, b (c)", "type a, b (c)"), ("tap ,", "tap ,")])
def test_loose_writing_is_understood(line, want):
    assert programs.fmt(programs.parse(line)) == want


def test_garbage_is_not_a_command():
    for t in ("", "I think we should jump", "hold", "click 10", "tap Hyper", None):
        assert not programs.parse(t or "")


def test_long_programs_are_cut_to_the_limit():
    c = programs.Compiler(1280, 720).compile(programs.parse("; ".join(["tap a 20"] * 20)))
    assert len(c.params["steps"]) <= 200 and c.params["steps"][-1]["keys"] == []


def test_box_maps_the_grid_into_the_game_area():
    c = programs.Compiler(1000, 800, (200, 100, 800, 700))
    x, y = c.px(500, 500)
    assert abs(x - 500) <= 1 and abs(y - 400) <= 1
    assert abs(c.grid(x, y)[0] - 500) < 2


# ------------------------------------------------------------------------------------------- seeing
def test_player_is_found_by_its_reaction_to_the_keys():
    eyes, x = Eyes(), 500.0
    rng = np.random.default_rng(0)
    for i in range(40):
        k = ["ArrowLeft", "ArrowRight"][(i // 5) % 2]
        ex = 500 + 300 * np.sin(i * 0.13)
        eyes.look(scene([(x, 800, 40, 60, GREEN), (ex, 200, 40, 60, RED), (rng.integers(100, 900), 500, 20, 30, WHITE)]), i * 0.2, [k])
        x += (-60 if k == "ArrowLeft" else 60)
    me = eyes.tracker.me()
    assert me is not None and abs(me.y - 800) < 40 and max(abs(a - b) for a, b in zip(me.rgb, GREEN)) < 40


def test_crop_finds_the_canvas():
    page = np.full((720, 1280, 3), 255, np.uint8)
    page[100:620, 320:960] = np.random.default_rng(0).integers(0, 255, (520, 640, 3))
    x0, y0, x1, y1 = content_box(page)
    assert abs(x0 - 0.25) < 0.05 and abs(x1 - 0.75) < 0.05 and abs(y0 - 0.14) < 0.05 and abs(y1 - 0.86) < 0.05


def test_spec_is_read_tolerantly():
    s = parse_spec(extract_json('text {"a":1} ```json\n{"mode":"skill","skills":["arena",{"name":"nope"}],"move":"dirs8","keys":{"up":"W","x":null},'
                                '"roles":[{"role":"bad","rgb":[255,0,0]},{"role":"evil","rgb":[1,2,3]},{"role":"me"}],"score":"1,250 pts","score_box":[10,10,200,60]}\n```'))
    assert s.mode == "skill" and [n for n, _ in s.skills] == ["arena"] and s.keys == {"up": "w"} and len(s.roles) == 1
    assert s.score == 1250 and s.score_box == (10, 10, 200, 60)
    for junk in ("", "no json", "{broken", '{"roles": 5, "keys": [], "skills": "x"}'):
        parse_spec(extract_json(junk))


# ------------------------------------------------------------------------------------------- planning
def test_planner_dodges_and_collects():
    me, sp = obj(500, 500), (300.0, 300.0)
    d, _ = plan_move(me, [], [obj(500, 250, 0, 500)], [], DIRS["dirs8"], sp)
    assert d[0] != 0, "leaves the path of a falling object"
    d, _ = plan_move(me, [obj(700, 500)], [], [], DIRS["dirs8"], sp)
    assert d[0] == 1
    assert abs(lead_point((0, 0), obj(300, 0, 0, 300), 600)[1]) > 50, "aims ahead of a moving target"


def play(skill, spec, world, steps, speed=350.0):
    """Runs a skill against a small world: world(cmd or None, i) -> roles."""
    sk, roles = SKILLS[skill](), world(None, 0)
    for i in range(1, steps):
        cmd = sk.act(Ctx(spec, roles, (speed, speed), i * 0.2, {}))
        assert cmd == "" or programs.parse(cmd), (skill, cmd)
        roles = world(cmd, i)


@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_every_skill_always_gives_a_command(skill):
    rng = np.random.default_rng(1)
    for move in ("none", "lr", "ud", "dirs4", "dirs8", "pointer", "pointer_x"):
        for fire in ("none", "hold_mouse", "tap_key", "click"):
            sk = SKILLS[skill]()
            for i in range(25):
                roles = {r: [obj(*rng.uniform(0, 999, 2), *rng.uniform(-300, 300, 2)) for _ in range(rng.integers(0, 4))]
                         for r in ("me", "good", "bad", "solid", "shoot", "goal")}
                roles["me"] = roles["me"][:1]
                out = sk.act(Ctx(GameSpec(move=move, fire=fire), roles, (300.0, 300.0), i * 0.2, {}))
                assert out == "" or programs.parse(out), (skill, move, fire, out)


def test_flappy_survives_gravity_and_pipes():
    s = {"y": 500.0, "v": 0.0, "px": 700.0, "gap": 400.0, "passed": 0, "pending": None}

    def world(cmd, i):
        for k in range(20):                                       # 200 ms; the command lands 150 ms late
            if k == 15 and cmd:
                s["v"] = -480.0
            s["v"] += 1500 * 0.01
            s["y"] += s["v"] * 0.01
            s["px"] -= 200 * 0.01
            if abs(s["px"] - 250) < 40:
                assert abs(s["y"] - s["gap"]) < 190, "hit a pipe"
            if s["px"] < 100:
                s.update(px=900.0, gap=float([350, 600, 450][s["passed"] % 3]), passed=s["passed"] + 1)
            assert 0 < s["y"] < 1000, "left the screen"
        return {"me": [obj(250, s["y"], 0, s["v"])], "good": [], "bad": [], "shoot": [], "goal": [],
                "solid": [obj(s["px"], (s["gap"] - 200) / 2, -200, 0, 60, s["gap"] - 200),
                          obj(s["px"], (s["gap"] + 200 + 999) / 2, -200, 0, 60, 799 - s["gap"])]}
    play("flappy", GameSpec(fire="tap_key"), world, 150)
    assert s["passed"] >= 5


def test_paddle_meets_the_ball():
    s = {"x": 500.0, "bx": 200.0, "by": 100.0, "vx": 330.0, "vy": 380.0, "hits": 0, "miss": 0}

    def world(cmd, i):
        for k in range(20):
            if k == 15 and cmd:
                last = cmd.split()[-1]
                s["d"] = 1 if "ArrowRight" in cmd else -1 if "ArrowLeft" in cmd else 0
                s["left"] = int(last) // 10 if last.isdigit() else 10 ** 6
            if s.get("left", 0) > 0:
                s["x"] += s["d"] * 600 * 0.01
                s["left"] -= 1
            s["x"] = min(930, max(70, s["x"]))
            s["bx"] += s["vx"] * 0.01
            s["by"] += s["vy"] * 0.01
            if not 10 < s["bx"] < 990:
                s["vx"] *= -1
            if s["by"] < 20:
                s["vy"] = abs(s["vy"])
            if s["by"] > 900 and s["vy"] > 0:
                ok = abs(s["bx"] - s["x"]) < 90
                s["hits"], s["miss"], s["vy"] = s["hits"] + ok, s["miss"] + (not ok), -abs(s["vy"])
        return {"me": [obj(s["x"], 920, w=140)], "good": [obj(s["bx"], s["by"], s["vx"], s["vy"], 20, 20)], "bad": [], "solid": [], "shoot": [], "goal": []}
    play("paddle", GameSpec(move="lr"), world, 300, 600.0)
    assert s["hits"] >= 4 * max(1, s["miss"]), s


# ------------------------------------------------------------------------------------------- code
@pytest.mark.parametrize("src", ["import os\ndef control(s): return ''", "def control(s): return s.__class__", "def control(s): return open('x')",
                                 "def control(s): return ().__class__.__bases__", "def control(s): return '{0.__class__}'.format(s)", "x = 1",
                                 "def control(s):\n  return 9**9**9", "def control(s): return eval('1')", "class A: pass\ndef control(s): return ''"])
def test_sandbox_refuses(src):
    fn, err = controllers.compile_controller(src)
    if fn is not None:
        ctl = controllers.Controller(fn, src)
        assert ctl.call(eyes_with_scene(), GameSpec(), 0.0) is None, src
    else:
        assert err


def eyes_with_scene(n=12):
    e = Eyes()
    for i in range(n):
        e.look(scene([(300 + 10 * i, 500, 40, 60, GREEN), (700, 500, 40, 60, RED)]), i * 0.2, ["ArrowRight"])
    return e


@pytest.mark.parametrize("body", ["while True: pass", "for i in range(10**9): pass", "x = [0]\n  for v in x: x.append(v)"])
def test_endless_loops_are_stopped(body):
    src = f"def control(s):\n  {body}\n  return 'tap a'"
    fn, err = controllers.compile_controller(src)
    if fn is None:
        return
    t0 = time.time()
    ctl = controllers.Controller(fn, src)
    assert ctl.call(eyes_with_scene(), GameSpec(), 0.0) is None and ctl.err
    assert time.time() - t0 < 2.0


def test_good_controller_passes_the_dry_run():
    src = "def control(s):\n  foes = s.find((230,40,40))\n  me = s.find((40,220,60))\n  if not me: return ''\n  return 'hold ArrowRight' if foes and foes[0].x > me[0].x else 'hold ArrowLeft'"
    fn, err = controllers.compile_controller(src)
    assert fn, err
    ctl, eyes = controllers.Controller(fn, src), eyes_with_scene()
    assert controllers.dry_run(ctl, eyes, GameSpec()) == ""
    assert ctl.call(eyes, GameSpec(), 3.0) == "hold ArrowRight"
    fn, _ = controllers.compile_controller("def control(s):\n  return s.nothing_like_this")
    assert controllers.dry_run(controllers.Controller(fn, ""), eyes, GameSpec())


# ------------------------------------------------------------------------------------------- choosing
def test_portfolio_ends_up_on_the_best_arm():
    p, rng, t = Portfolio(total_s=600), np.random.default_rng(0), 0.0
    for n in ("a", "b", "c"):
        p.add(Arm(n, "skill"))
    used = []
    while t < 600:
        arm = p.choose(t)
        used.append((t, arm.name))
        t += 20
        s = ScoreTrack()
        for k in range(5):
            s.add(t - 20 + 4 * k, {"a": 10, "b": 60, "c": 25}[arm.name] * k / 4 + rng.normal(0, 1))
        p.close_trial(t, s, True)
    assert {n for _, n in used[:3]} == {"a", "b", "c"}
    assert all(n == "b" for tt, n in used if tt > 0.6 * 600)


def test_adding_an_arm_again_keeps_its_history():
    p = Portfolio()
    p.add(Arm("a", "skill"))
    p.add(Arm("b", "skill"))
    seen = []
    for i in range(4):
        p.add(Arm("a", "skill", {"margin": i}))              # the coach repeats its spec all the time
        seen.append(p.choose(i * 10.0).name)
    assert set(seen) == {"a", "b"} and seen.count("a") == 2


def test_score_track_ignores_one_misread():
    s = ScoreTrack()
    for t, v in enumerate((10, 12, 99999, 15, None, 18)):
        s.add(t, v)
    assert s.best == 18 and s.last == 18


def test_lifecycle_reads_the_controls_text():
    assert commands_for("Press Space to start. Arrow keys to move.", _START)[0] == "tap Space"
    assert "tap r" in commands_for("Arrow keys move; press R to restart after dying.", _AGAIN)
    life = Lifecycle("Press Enter to start.", 2e-4, 6)
    menu, field = scene([(500, 500, 300, 100, WHITE)]), scene([(200, 200, 300, 300, RED), (700, 600, 200, 300, GREEN)])
    life.observe(menu, 0.0, 0.0, False)
    assert life.command() == "tap Enter"
    for i in range(1, 8):
        ev = life.observe(field, 0.01, i * 0.2, False)
        life.command() if life.state != "play" else None
        if ev:
            break
    assert ev == "began"
    for i in range(20):
        ev = life.observe(field, 0.01 if i < 8 else 0.0, 2 + i * 0.2, False)
        if ev:
            break
    assert ev == "ended" and life.command() is not None


def test_a_game_without_start_screen_is_played_at_once():
    life = Lifecycle("Arrow keys slide the tiles.", 2e-4, 12)
    a, b = scene([(200, 400, 200, 200, WHITE)]), scene([(800, 400, 200, 200, WHITE)])
    view, t = a, 0.0
    while life.state == "start" and t < 10:
        life.observe(view, 0.0, t, False)
        if life.state == "start" and "Arrow" in (life.command() or ""):
            view = b                                          # the tiles only react to an arrow key
        t += 0.2
    assert life.state == "play" and t < 3.0


# ------------------------------------------------------------------------------------------- whole agent
def observation(img, t, last=None, held=None, brief=("Catch coins.", "Arrow keys to move. Press Space to start.")):
    ok, b = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    return SimpleNamespace(image=b.tobytes(), elapsed_s=t, last_action=last, held=held or {"keys": [], "pointer": None},
                           info={"description": brief[0], "controls": brief[1], "width": 1280, "height": 720, "remaining_s": 600 - t})


class Slow:
    """A model whose every reply takes `s` seconds."""

    def __init__(self, s, fail=False):
        self.s, self.fail, self.inner = s, fail, make_backend(Config(llm="mock"))

    def ready(self):
        return True

    def wait(self, *_):
        return True

    def chat(self, *a, **k):
        time.sleep(self.s)
        if self.fail:
            raise RuntimeError("server gone")
        return self.inner.chat(*a, **k)


def run(agent, n=40, t0=0.0, brief=("Catch coins.", "Arrow keys to move. Press Space to start."), pace=0.02):
    took, tools, last = [], [], None
    for i in range(n):
        img = scene([(300 + 200 * np.sin(i / 4), 700, 40, 60, GREEN), (700, (i * 40) % 1000, 40, 60, RED)], (1280, 720))
        o = observation(img, t0 + i * 0.2, last, brief=brief)
        s = time.perf_counter()
        a = agent.step(o, None)
        took.append(time.perf_counter() - s)
        tools.append(a.tool)
        last = {"dropped": []}
        time.sleep(pace)
    return took, tools


@pytest.mark.parametrize("backend", ["none", "mock", "slow", "failing"])
def test_agent_never_waits_for_the_model(backend):
    cfg = Config(llm="none" if backend == "none" else "mock")
    be = {"slow": lambda: Slow(3.0), "failing": lambda: Slow(0.01, True)}.get(backend, lambda: None)()
    ag = Agent(cfg, be)
    took, tools = run(ag)
    assert np.median(took) < 0.06 and max(took[3:]) < 0.5, (np.median(took), max(took))
    assert "sequence" in tools
    ag._finish_game()


def test_next_game_starts_clean():
    ag = Agent(Config(llm="none"))
    run(ag, 15)
    first = ag.g
    run(ag, 5, brief=("Another game.", "Click to start."))
    assert ag.g is not first and ag.g.info["description"] == "Another game."
    second = ag.g
    run(ag, 5, brief=("Another game.", "Click to start."))
    assert ag.g is not second, "the clock went back: a new game even with the same brief"


def test_all_controller_candidates_are_used():
    ag = Agent(Config(llm="none"))
    run(ag, 15)
    from concurrent.futures import Future
    g = ag.g
    g.coder_round = 1
    for i in range(3):
        f = Future()
        f.set_result(f"def control(s):\n  return 'tap {'abc'[i]}'")
        g.coder_jobs.append((3.0, i, f))
    for _ in range(3):
        ag._harvest(3.2)
    assert not g.coder_jobs and set(g.codes) == {"code1a", "code1b", "code1c"}


def test_model_calls_can_be_recorded(tmp_path):
    ag = Agent(Config(llm="mock", record_dir=str(tmp_path)))
    run(ag, 40, pace=0.08)
    ag._finish_game()
    rows = [json.loads(l) for l in (tmp_path / "samples.jsonl").read_text().splitlines()]
    assert {"coach", "actor"} <= {r["kind"] for r in rows}
    assert all((tmp_path / i).exists() for r in rows for i in r["images"])


def test_relative_paths_work_from_any_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                               # the harness starts agents in its own folder
    monkeypatch.setenv("APEX_CONFIG", "configs/mock.json")
    assert Config.load().llm == "mock"


def test_labels_follow_the_spec():
    e = eyes_with_scene()
    r = label(GameSpec(roles=[Role("me", GREEN), Role("bad", RED)]), e)
    assert len(r["me"]) == 1 and len(r["bad"]) == 1 and abs(r["bad"][0].x - 700) < 15


def test_only_winning_settings_are_adopted(tmp_path):
    import importlib.util
    import json
    spec = importlib.util.spec_from_file_location("pipeline", Path(__file__).resolve().parents[1] / "scripts" / "pipeline.py")
    pipe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipe)
    cfgs = {"base": {"llm_url": "a", "coder_samples": 2}, "nocode": {"llm_url": "b", "coder_samples": 0}, "hud": {"llm_url": "a", "coder_samples": 2, "hud_net": "models/hud.pt"}}
    for n, c in cfgs.items():
        pipe.save(tmp_path / f"{n}.json", c)
    pipe.save(tmp_path / "setup.json", {"arms": {n: str(tmp_path / f"{n}.json") for n in cfgs}})
    pipe.save(tmp_path / "summary.json", {"base": {"mean": .1}, "nocode": {"diff": .1, "verdict": "better"}, "hud": {"diff": .01, "verdict": "no measurable difference"}})
    pipe.save(tmp_path / "sub.json", {"llm_url": "kaggle", "hud_net": ""})
    assert pipe.best(tmp_path, tmp_path / "sub.json", tmp_path / "out.json") == ["nocode"]
    got = json.loads((tmp_path / "out.json").read_text())
    assert got["coder_samples"] == 0 and got["hud_net"] == "" and got["llm_url"] == "kaggle"
