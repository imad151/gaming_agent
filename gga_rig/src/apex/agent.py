"""The agent: never blocks the game. Every grid point it looks, books finished model replies, and
lets the current policy act; models run in background threads.

  eyes -> life cycle (start / restart) -> portfolio arm: reflex (MPC or net) | code | actor
                 ^ coach: notes + role spec   ^ coder: K controllers in parallel   ^ measured score
"""
from __future__ import annotations

import atexit
import json
import sys
import time
import traceback
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor

import cv2
import numpy as np

from . import controllers, programs, prompts
from .config import Config
from .lifecycle import Lifecycle
from .llm import jpeg_url, make_backend
from .skills import SKILLS, Ctx
from .portfolio import Arm, Portfolio, ScoreTrack
from .spec import GameSpec, extract_json, label, parse_spec
from .vision import Eyes, decode

RESTART_CODES = ("reload", "relaunch")


def _action(tool: str, params: dict | None = None, meta: dict | None = None):
    from gga.protocol import Action
    return Action(tool, params or {}, meta or {})


def overlay(img: np.ndarray, marks) -> np.ndarray:
    """Coordinate ticks and motion arrows (0.3 s ahead) on a copy of the frame."""
    img = np.ascontiguousarray(img).copy()
    h, w = img.shape[:2]
    pink, th = (255, 0, 255), max(1, round(max(h, w) / 900))
    for i in range(100, 1000, 100):
        x, y = i * w // 1000, i * h // 1000
        cv2.line(img, (x, 0), (x, h // 60), pink, th)
        cv2.line(img, (0, y), (w // 90, y), pink, th)
        cv2.putText(img, str(i), (x + 2, h // 60 + 10), cv2.FONT_HERSHEY_PLAIN, max(0.8, w / 1400), pink, th)
        cv2.putText(img, str(i), (2, y - 2), cv2.FONT_HERSHEY_PLAIN, max(0.8, w / 1400), pink, th)
    for x, y, vx, vy, mine in marks:
        a = (int(x * w / 1000), int(y * h / 1000))
        b = (int((x + 0.3 * vx) * w / 1000), int((y + 0.3 * vy) * h / 1000))
        if mine:
            cv2.circle(img, a, max(8, w // 50), pink, th)
        cv2.arrowedLine(img, a, b, pink, th, tipLength=0.3)
    return img


class Game:
    """Everything that is forgotten when the next game starts."""

    def __init__(self, cfg: Config, info: dict):
        self.info = dict(info)
        self.total = float(info.get("remaining_s") or 600.0)
        self.eyes = Eyes()
        self.life = Lifecycle(info.get("controls") or "", cfg.frozen_eps, cfg.frozen_steps)
        self.score = ScoreTrack()
        self.port = Portfolio(cfg.explore_frac, cfg.slice_s, self.total)
        self.spec = GameSpec()
        self.net_state = None
        self.arm_state = None                          # the running skill's instance
        self.notes = ""
        self.journal: deque = deque(maxlen=12)         # (t, notes) of earlier coach replies
        self.log: deque = deque(maxlen=10)             # (t, who, command, change after it)
        self.frames: deque = deque(maxlen=60)          # (t, jpeg)
        self.death_frame = None
        self.actor_jobs: list[tuple[float, Future]] = []
        self.actor_seen_t = -1.0                       # newest frame an accepted actor reply was based on
        self.actor_next = 0.0
        self.actor_cmd: str | None = None
        self.coach_job: tuple[float, Future] | None = None
        self.coach_t = -1e9
        self.coach_n = 0
        self.coder_jobs: list[tuple[float, int, Future]] = []
        self.coder_t = -1e9
        self.coder_round = 0
        self.codes: dict[str, str] = {}                # name -> source, for the coder's history
        self.rejects: deque = deque(maxlen=3)
        self.turn_cmd = None
        self.turn_wait_until = 0.0
        self.last_cmd, self.last_cmd_t = "", -1e9
        self.commit_until = -1.0
        self.latency = {"actor": 0.6, "coach": 6.0}
        self.pointer = None
        self.mode_counts: dict[str, int] = {}


class Agent:
    def __init__(self, cfg: Config | None = None, backend=None):
        self.cfg = cfg or Config.load()
        self.llm = backend if backend is not None else make_backend(self.cfg)
        self.pool = ThreadPoolExecutor(max_workers=6 + self.cfg.coder_samples, thread_name_prefix="apex")
        self.nets = self._load_nets()
        self.g: Game | None = None
        self.last_elapsed = float("inf")
        self.desc = None
        self.trace = open(self.cfg.log_path, "a", encoding="utf-8") if self.cfg.log_path else None
        self.errors = 0
        atexit.register(self._finish_game)
        if self.llm is not None and self.cfg.llm_wait_s:
            ok = self.llm.wait(self.cfg.llm_wait_s)
            print(f"[apex] model server ready: {ok}", flush=True)

    def _load_nets(self) -> dict:
        nets = {}
        for key, field, cls in (("reflex", "reflex_net", "ReflexRunner"), ("eyes", "perception_net", "PerceptionRunner"),
                                ("hud", "hud_net", "HudRunner")):
            path = getattr(self.cfg, field)
            if not path:
                continue
            try:
                from . import nets as N
                nets[key] = getattr(N, cls)(path)
            except Exception as e:                      # a missing weight file must not lose the whole run
                print(f"[apex] {field} not loaded: {e!r}", file=sys.stderr, flush=True)
        return nets

    # ------------------------------------------------------------------------------------ contract
    def step(self, obs, tools=None):
        t0 = time.perf_counter()
        try:
            cmd, who = self._decide(obs)
            act = self._send(cmd, who, obs)
        except Exception:
            self.errors += 1
            if self.errors <= 20:
                print(traceback.format_exc(), file=sys.stderr, flush=True)
            act, who, cmd = _action("skip"), "error", None
        ms = (time.perf_counter() - t0) * 1000
        act.meta.update(who=who, ms=round(ms, 1))
        if self.g is not None:
            self.g.mode_counts[who] = self.g.mode_counts.get(who, 0) + 1
            if self.trace:
                self.trace.write(json.dumps({"t": round(obs.elapsed_s, 2), "who": who, "cmd": cmd, "ms": round(ms, 1),
                                             "life": self.g.life.state, "arm": self.g.port.current,
                                             "score": self.g.score.last, "objs": len(self.g.eyes.objects),
                                             "me": bool(self.g.eyes.tracker.me()), "change": round(self.g.eyes.change, 5)}) + "\n")
                self.trace.flush()
        return act

    # ------------------------------------------------------------------------------------ one decision
    def _decide(self, obs):
        cfg, info, t = self.cfg, obs.info, float(obs.elapsed_s)
        dropped = (obs.last_action or {}).get("dropped") or []
        if (self.g is None or t < self.last_elapsed or info.get("description") != self.desc
                or (t == self.last_elapsed and not obs.last_action)):
            self._finish_game()
            self.g = Game(cfg, info)
            self.desc = info.get("description")
        self.last_elapsed = t
        g = self.g
        if cfg.record_dir and self.llm is not None:
            self.llm.game, self.llm.clock = (self.desc or "")[:60], t
        if any(d.get("code") in RESTART_CODES for d in dropped):       # the page was loaded again
            g.port.close_trial(t, g.score, True)
            g.score.new_run()
            g.life._enter("start", t)
            g.life.opening = None

        W, H = int(info.get("width", 1280)), int(info.get("height", 720))
        img = decode(obs.image, 2 if max(W, H) > 700 else 1)
        held = (obs.held or {}).get("keys") or []
        ptr = (obs.held or {}).get("pointer")
        comp = programs.Compiler(W, H, g.eyes.page_box(W, H))
        g.eyes.look(img, t, held, comp.grid(*ptr) if ptr else None)
        g.frames.append((t, obs.image))
        if g.log and g.log[-1][3] is None:
            g.log[-1] = (*g.log[-1][:3], g.eyes.change)

        self._harvest(t)
        turns = g.spec.mode == "turns"
        state_p = None
        if "eyes" in self.nets:
            state_p = self.nets["eyes"].look(g.eyes)
        if "hud" in self.nets and g.spec.score_box and int(t * 5) % 3 == 0:
            g.score.add(t, self.nets["hud"].read(self._cut(img, g.spec.score_box)))
        event = g.life.observe(g.eyes.view, g.eyes.change, t, turns)
        if event == "" and state_p is not None and state_p > 0.97 and g.life.mark_over(t):
            event = "ended"
        if event == "ended":
            g.death_frame = g.frames[max(0, len(g.frames) - cfg.frozen_steps - 6)] if len(g.frames) > 4 else None
            g.port.close_trial(t, g.score, True)
        elif event == "began":
            g.score.new_run()
            self._new_trial(t)
        self._launch_models(t, obs)

        if g.life.state != "play":
            return g.life.command(), "life"
        if turns and self.llm is not None:
            return self._turn(t)
        if cfg.portfolio and g.port.slice_over(t):
            g.port.close_trial(t, g.score, False)
            self._new_trial(t)
        arm = g.port.arms.get(g.port.current or "")
        if arm is None or arm.dead:
            self._new_trial(t)
            arm = g.port.arms.get(g.port.current or "")
        cmd, who = (None, "none") if arm is None else self._play(arm, t)
        if cmd is None:                                     # the arm has nothing: whatever else can act
            cmd, who = self._fallback(t)
        return cmd, who

    def _new_trial(self, t):
        g = self.g
        arm = g.port.choose(t)
        g.net_state = None
        g.arm_state = None
        if arm is not None and arm.kind == "code":
            arm.payload.reset()

    def _play(self, arm: Arm, t: float):
        g = self.g
        if arm.kind == "actor":
            return self._actor_command(t), "actor"
        if arm.kind == "code":
            out = arm.payload.call(g.eyes, g.spec, t, g.score.last)
            if out is None:
                if arm.payload.errors >= 3:
                    g.rejects.append(f"{arm.name} crashed in play: {arm.payload.err}")
                    g.port.withdraw(arm.name, arm.payload.err)
                return None, "code-error"
            if out.upper() == "DONE":
                return self._actor_command(t), "actor"
            return (out or g.last_cmd), arm.name
        roles = label(g.spec, g.eyes)
        if "eyes" in self.nets:
            roles = self.nets["eyes"].merge(roles, g.spec)
        if arm.kind == "net" and roles["me"]:
            out, g.net_state = self.nets["reflex"].act(g.spec, roles, g.eyes.tracker.speed, g.net_state)
            return out, "net"
        if g.arm_state is None:
            g.arm_state = SKILLS[arm.name]()
        return g.arm_state.act(Ctx(g.spec, roles, g.eyes.tracker.speed, t, arm.payload or {})), arm.name

    def _fallback(self, t: float):
        """No model reply yet: explore the inputs the brief names, so the player gets identified."""
        g = self.g
        cmd = self._actor_command(t)
        if cmd:
            return cmd, "actor"
        text = (g.info.get("controls") or "").lower()
        if "wasd" in text and "arrow" not in text:
            keys = ["d", "a", "w", "s"]
        else:
            keys = ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown"]
        k = keys[int(t / 0.6) % 4]
        if any(w in text for w in ("shoot", "fire", "space")) and int(t * 5) % 5 == 0:
            k += "+Space"
        return f"hold {k}", "probe"

    # ------------------------------------------------------------------------------------ models
    def _launch_models(self, t: float, obs):
        g, cfg = self.g, self.cfg
        if self.llm is None or not self.llm.ready():
            return
        turns = g.spec.mode == "turns"
        stuck = g.life.state != "play" and t - g.life.since > 3.0
        if cfg.coach and g.coach_job is None:
            due = t - g.coach_t >= (cfg.coach_period_s if g.coach_n > 1 else 0.0)
            urgent = t - g.coach_t >= cfg.coach_min_gap_s and (stuck or g.death_frame is not None)
            settled = turns and g.turn_cmd is None and t >= g.turn_wait_until and g.eyes.change < 0.002
            if due or urgent or settled:
                self._ask_coach(t, turns)
        arm = g.port.arms.get(g.port.current or "")
        wants = arm is None or arm.kind == "actor" or g.life.state != "play" or arm.dead
        if (cfg.actor and wants and not turns and t >= g.actor_next and len(g.actor_jobs) < cfg.actor_inflight
                and t + g.latency["actor"] >= g.commit_until - 0.05):
            g.actor_next = t + cfg.actor_gap_s
            g.actor_jobs.append((t, self.pool.submit(self._run_actor, obs.image, g.eyes.box, self._actor_text(t),
                                                       self._marks() if cfg.overlays else None)))
        if (cfg.coder_samples > 0 and not turns and not g.coder_jobs and g.coach_n >= 1 and g.life.state == "play"
                and t - g.coder_t >= cfg.coder_period_s and t < 0.8 * g.total
                and g.spec.mode in ("skill", "code") and len(g.eyes.history) >= 10):
            self._ask_coder(t)

    def _img(self, jpeg: bytes, box, side: int, marks=None) -> dict:
        img = decode(jpeg, 1)
        h, w = img.shape[:2]
        x0, y0, x1, y1 = box
        img = img[int(y0 * h):int(np.ceil(y1 * h)), int(x0 * w):int(np.ceil(x1 * w))]
        if marks is not None:
            img = overlay(img, marks)
        return {"type": "image_url", "image_url": {"url": jpeg_url(img, side)}}

    def _marks(self):
        """Motion to draw on the current frame: (x, y, vx, vy, is_player) of moving objects."""
        e = self.g.eyes
        me = e.tracker.me()
        return [(o.x, o.y, o.vx, o.vy, me is not None and o.id == me.id) for o in e.objects
                if o.age >= 3 and (abs(o.vx) + abs(o.vy) > 60 or (me is not None and o.id == me.id))][:16]

    def _run_actor(self, jpeg, box, text, marks):
        t0 = time.time()
        msg = [{"role": "user", "content": [self._img(jpeg, box, self.cfg.actor_side, marks), {"type": "text", "text": text}]}]
        out, _ = self.llm.chat(prompts.ACTOR, msg, self.cfg.actor_max_tokens, stop=["\n"], timeout=12, kind="actor")
        return out, time.time() - t0

    def _log_text(self, n: int) -> str:
        rows = [f"  {t:.1f}s [{who}] {cmd}" + ("" if ch is None else f" -> {100 * ch:.1f}% of the screen changed")
                for t, who, cmd, ch in list(self.g.log)[-n:]]
        return "\n".join(rows) or "  none yet"

    def _actor_text(self, t: float) -> str:
        g = self.g
        parts = [prompts.brief(g.info), f"TIME: {t:.0f}s played, {max(0, g.total - t):.0f}s left"]
        if g.notes:
            parts.append("NOTES: " + g.notes)
        parts.append("Recent inputs:\n" + self._log_text(4))
        parts.append("The screenshot is NOW. Your commands:")
        return "\n".join(parts)

    def _ask_coach(self, t: float, turns: bool):
        g, cfg = self.g, self.cfg
        frames = list(g.frames)
        picks = []
        if g.death_frame is not None:
            picks.append(("just before the last run ended", g.death_frame[1]))
        if not turns:
            for age in (6.0, 1.0):
                old = [f for f in frames if f[0] <= t - age]
                if old and g.coach_n:
                    picks.append((f"{t - old[-1][0]:.0f} s ago", old[-1][1]))
        elif len(frames) > 8:
            picks.append(("before your last move", frames[max(0, len(frames) - 12)][1]))
        picks.append(("NOW", frames[-1][1]))
        text = [prompts.brief(g.info), f"TIME: {t:.0f}s played, {max(0, g.total - t):.0f}s left",
                "SCREENSHOTS: " + ", ".join(p[0] for p in picks), "OBJECTS on the NOW screenshot (0-999 grid):\n" + g.eyes.summary(),
                "Recent inputs:\n" + self._log_text(8)]
        if g.journal:
            text.append("Your earlier notes (oldest first):\n" + "\n".join(f"  {a:.0f}s: {n}" for a, n in g.journal))
        if g.port.arms:
            text.append(f"MEASURED so far (reward = {'peak score of a run' if g.port.runs_end else 'score per minute'}):\n" + g.port.report())
        text.append(f"Runs ended so far: {g.life.runs_ended}. Score readings: "
                    + (", ".join(f"{a:.0f}s:{v:g}" for a, v in list(g.score.points)[-6:]) or "none")
                    + (f"; best {g.score.best:g}" if g.score.best is not None else ""))
        g.death_frame = None
        think = 0 if g.coach_n == 0 else (min(700, cfg.coach_think_tokens) if turns else cfg.coach_think_tokens)
        marks = self._marks() if cfg.overlays else None
        box, side, body, first = g.eyes.box, cfg.coach_side, "\n".join(text), g.coach_n == 0

        def job():
            t0 = time.time()
            content = [self._img(j, box, side, marks if n == "NOW" else None) for n, j in picks] + [{"type": "text", "text": body}]
            out, _ = self.llm.chat(prompts.COACH, [{"role": "user", "content": content}], cfg.coach_max_tokens, think=think,
                                   temperature=0.0 if first else 0.5, timeout=80, kind="coach")
            return out, time.time() - t0
        g.coach_job = (t, self.pool.submit(job))
        g.coach_t = t
        g.coach_n += 1

    def _ask_coder(self, t: float):
        g, cfg = self.g, self.cfg
        g.coder_t = t
        g.coder_round += 1
        hist = []
        ranked = sorted((a for a in g.port.arms.values() if a.kind == "code"), key=lambda a: -a.mean)
        for a in ranked[:2]:
            res = f"mean reward {a.mean:.1f} in {len(a.trials)} trial(s)" if a.trials else "untested"
            hist.append(f"EARLIER CONTROLLER {a.name} ({res}{'; withdrawn: ' + a.dead if a.dead else ''}):\n```python\n{g.codes.get(a.name, '')}\n```")
        if g.rejects:
            hist.append("Rejected: " + "; ".join(g.rejects))
        spec = {"move": g.spec.move, "keys": g.spec.keys, "fire": g.spec.fire, "aim": g.spec.aim,
                "roles": [vars(r) for r in g.spec.roles]}
        text = "\n".join([prompts.brief(g.info), "COACH NOTES: " + g.notes, "SPEC: " + json.dumps(spec),
                          "OBJECTS now:\n" + g.eyes.summary(), "MEASURED:\n" + g.port.report(), *hist])
        jpeg, box = g.frames[-1][1], g.eyes.box

        def job(i):
            style = prompts.STYLES[(i + g.coder_round - 1) % len(prompts.STYLES)] if g.coder_round > 1 or i else prompts.STYLES[0]
            msg = [{"role": "user", "content": [self._img(jpeg, box, cfg.coach_side), {"type": "text", "text": text + "\n" + style}]}]
            out, _ = self.llm.chat(prompts.CODER, msg, 1400, think=cfg.coach_think_tokens, temperature=0.3 + 0.3 * i,
                                   timeout=85, kind="coder")
            return controllers.extract_code(out)
        g.coder_jobs = [(t, i, self.pool.submit(job, i)) for i in range(cfg.coder_samples)]

    def _harvest(self, t: float):
        g, cfg = self.g, self.cfg
        rest = []
        for t_req, fut in sorted(g.actor_jobs, key=lambda j: j[0]):
            if not fut.done():
                if t - t_req < 13:
                    rest.append((t_req, fut))
                continue
            try:
                out, _ = fut.result()
            except Exception as e:
                self._note_error("actor", e)
                continue
            g.latency["actor"] = 0.8 * g.latency["actor"] + 0.2 * (t - t_req)
            if t_req > g.actor_seen_t and t - t_req <= cfg.actor_stale_s and programs.parse(out):
                g.actor_seen_t, g.actor_cmd = t_req, out           # newest frame wins; older replies are dropped
        g.actor_jobs = rest
        if g.coach_job is not None and g.coach_job[1].done():
            t_req, fut = g.coach_job
            g.coach_job = None
            try:
                out, _ = fut.result()
                if t - t_req <= cfg.coach_stale_s:
                    self._read_coach(out, t, t_req)
            except Exception as e:
                self._note_error("coach", e)
        ready = next((j for j in g.coder_jobs if j[2].done()), None)     # one dry run per grid point
        if ready is None:
            return
        g.coder_jobs.remove(ready)
        name = f"code{g.coder_round}{'abcdefgh'[ready[1]]}"
        try:
            src = ready[2].result()
        except Exception as e:
            self._note_error("coder", e)
            return
        if src in g.codes.values():
            return
        fn, err = controllers.compile_controller(src)
        if fn is not None:
            ctl = controllers.Controller(fn, src, name)
            err = controllers.dry_run(ctl, g.eyes, g.spec)
            if not err:
                g.codes[name] = src
                g.port.add(Arm(name, "code", ctl, prior=0.8 if g.spec.mode == "code" else 0.45))
        if err:
            g.rejects.append(f"{name}: {err}")

    def _note_error(self, who, e):
        self.errors += 1
        if self.errors <= 20:
            print(f"[apex] {who} error: {e!r}"[:300], file=sys.stderr, flush=True)

    def _read_coach(self, out: str, t: float, t_req: float):
        g, cfg = self.g, self.cfg
        data = extract_json(out)
        spec = parse_spec(data)
        head = out.split("```")[0]
        notes = head.split("NOTES:", 1)[-1].split("\nACT:", 1)[0].strip()[:900]
        act = head.split("\nACT:", 1)[1].strip().splitlines()[0] if "\nACT:" in head else ""
        if notes:
            g.notes = notes
            g.journal.append((t_req, notes[:350]))
        running = spec is not None and data.get("ended") is False        # said outright, not by omission
        if spec is None:
            spec = g.spec
        else:
            if not spec.roles:
                spec.roles = g.spec.roles
            spec.score_box = spec.score_box or g.spec.score_box
            g.spec = spec
        g.score.add(t_req, spec.score)
        g.life.hint = (spec.start if g.life.state == "start" else spec.restart) or g.life.hint
        if running and t_req >= g.life.since and g.life.mark_playing(t):
            g.score.new_run()
            self._new_trial(t)
        if spec.ended and g.life.state == "play" and t_req > g.life.since + 2 and spec.mode != "turns":
            if g.life.mark_over(t):
                g.port.close_trial(t, g.score, True)
        if spec.mode == "turns":
            g.turn_cmd = act if programs.parse(act) else None
            g.turn_wait_until = t + (0.0 if g.turn_cmd else 1.0)
            return
        if cfg.skills and (spec.can_reflex or spec.skills):
            picks = spec.skills or [("avoid_collect", {})]
            for i, (name, params) in enumerate(picks[:3]):
                g.port.add(Arm(name, "skill", params, prior=(1.0 if spec.mode == "skill" else 0.45) - 0.05 * i))
            if "reflex" in self.nets and spec.move in ("lr", "ud", "dirs4", "dirs8"):
                g.port.add(Arm("net", "net", prior=0.92 if spec.mode == "skill" else 0.35))
        if cfg.actor:
            g.port.add(Arm("actor", "actor", prior=0.9 if spec.mode == "actor" else 0.5))
        want = {"skill": spec.skills[0][0] if spec.skills else "avoid_collect", "actor": "actor"}.get(spec.mode)
        cur = g.port.arms.get(g.port.current or "")
        if want in g.port.arms and (cur is None or not cfg.portfolio or (cur.kind == "actor" and not cur.trials and spec.mode == "skill" and g.coach_n <= 2)) and g.life.state == "play":
            g.port.current, g.port.t0 = want, t

    def _actor_command(self, t: float) -> str | None:
        g = self.g
        if g.actor_cmd is not None:
            cmd, g.actor_cmd = g.actor_cmd, None
            return cmd
        return "" if g.log and g.log[-1][1] == "actor" and t - g.last_cmd_t < 3.0 else None

    def _turn(self, t: float):
        g = self.g
        if g.turn_cmd is not None:
            cmd, g.turn_cmd = g.turn_cmd, None
            ms = programs.Compiler(1000, 1000).compile(programs.parse(cmd)).timed_ms
            g.turn_wait_until = t + 0.4 + ms / 1000.0 + 0.6
            return cmd, "turn"
        return "", "turn-wait"

    # ------------------------------------------------------------------------------------ output
    def _send(self, cmd: str | None, who: str, obs):
        g, t = self.g, float(obs.elapsed_s)
        ops = programs.parse(cmd or "")
        if not ops:
            return _action("skip")
        single_hold = len(ops) == 1 and ops[0].verb in ("hold", "move") and ops[0].ms is None
        if cmd == g.last_cmd and single_hold and t - g.last_cmd_t < 4.0:
            return _action("skip")                          # already held; the watchdog allows 10 s
        W, H = int(obs.info.get("width", 1280)), int(obs.info.get("height", 720))
        c = programs.Compiler(W, H, g.eyes.page_box(W, H)).compile(ops)
        if c.tool == "skip":
            return _action("skip")
        timed = 0.0 if single_hold else min(1.5, c.timed_ms / 1000.0)
        g.commit_until = t + 0.2 + timed
        if cmd != g.last_cmd or t - g.last_cmd_t > 1.0:
            g.log.append((t, who, programs.fmt(ops)[:110], None))
        g.last_cmd, g.last_cmd_t = cmd, t
        return _action(c.tool, c.params, {"cmd": programs.fmt(ops)[:200]})

    @staticmethod
    def _crop_box(img, box):
        h, w = img.shape[:2]
        return img[int(box[1] * h / 1000):int(np.ceil(box[3] * h / 1000)), int(box[0] * w / 1000):int(np.ceil(box[2] * w / 1000))]

    def _cut(self, img, box):
        return self._crop_box(self.g.eyes.crop(img), box)

    def _finish_game(self):
        g = self.g
        if g is None:
            return
        for _, f in g.actor_jobs:
            f.cancel()
        for _, _, f in g.coder_jobs:
            f.cancel()
        print(f"[apex] game done: runs ended {g.life.runs_ended}, best reading {g.score.best}, who {g.mode_counts}, "
              f"arms: {g.port.report()!r}, llm {getattr(self.llm, 'stats', None)}", flush=True)
        for line in g.port.log[-20:]:
            print("[apex]   ", line, flush=True)
