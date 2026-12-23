"""Supervised data for the coach and the actor from ProcArcade, where the truth is known.

Two kinds of sample, in exactly the agent's prompts (apex.prompts):
  coach  NOW frame + brief + object list -> notes + JSON spec with the true role of each colour
  actor  NOW frame + brief -> the scripted expert's command (action first, no rationale)

  python train/make_vlm_data.py --episodes 3000 --out data/vlm/train
  python train/make_vlm_data.py --episodes 100 --split dev --out data/vlm/dev
Output: images/*.jpg and samples.jsonl ({"kind", "family", "image", "system", "user", "assistant"}).
"""
import argparse
import json
import random
import time
from pathlib import Path

import cv2
import numpy as np

from apex import prompts
from apex.agent import overlay
from apex.nets import P_ROLE
from apex.vision import Eyes
from procarcade.env import HOLDOUT_SEED, SPLITS, VecProcArcade

SKILL_OF = {"dodge": ["avoid_collect"], "shooter": ["arena", "avoid_collect"], "racer": ["avoid_collect"], "breakout": ["paddle"],
            "flappy": ["flappy"], "platformer": ["platformer"], "rhythm": ["rhythm"], "clicker": ["clicker"]}
TURNS = {"sokoban", "rogue", "match"}
HINT = {"dodge": "Collect the pickups and stay clear of everything that moves toward me.",
        "platformer": "Run toward the goal, jump gaps and hazards.", "shooter": "Keep moving and shoot the nearest enemy with lead.",
        "racer": "Change lanes early to avoid traffic.", "breakout": "Keep the paddle under the ball.",
        "snake": "Steer to the food, never into a wall or my own body.", "flappy": "Press to climb so that I pass the centre of each gap.",
        "towerdef": "Build beside the path, spend all money, start waves early.", "sokoban": "Push each box onto a target; never push a box into a corner.",
        "rogue": "Collect what is close, take the exit before the energy runs out.", "match": "Make the move that clears the most tiles.",
        "clicker": "Click the main button fast and buy every affordable upgrade.", "rhythm": "Press a lane's key when its note reaches the line.",
        "stealth": "Wait for the guards to turn, then move to the goal."}


def object_color(view, cx, cy, ww, hh):
    """The colour common inside the box and rare around it (sprites can be hollow outlines). None when nothing stands out."""
    h, w = view.shape[:2]

    def crop(k):
        return view[max(0, int((cy - hh * k) * h)):int((cy + hh * k) * h) + 1, max(0, int((cx - ww * k) * w)):int((cx + ww * k) * w) + 1].reshape(-1, 3)

    a, b = crop(.5), crop(1.1)
    if not len(a):
        return None
    code = lambda p: (p.astype(np.int32) // 32) @ np.array([64, 8, 1])     # noqa: E731
    ca = code(a)
    inside, both = np.bincount(ca, minlength=512), np.bincount(code(b), minlength=512)
    ring = np.maximum(both - inside, 0)
    gain = inside / len(a) - ring / max(1, len(b) - len(a))
    k = int(gain.argmax())
    return tuple(int(v) for v in np.median(a[ca == k], axis=0)) if gain[k] > 0.04 else None


def role_colors(view, objs, vw, vh, box):
    """[(role, name, rgb, min, max)] from the pixels inside each true object, one per class and colour."""
    x0, y0, x1, y1 = (v * 1000 for v in box)
    out = {}
    for o in objs:
        role = P_ROLE.get(o["cls"], "")
        if not role:
            continue
        cx, cy = ((o["x"] + o["w"] / 2) * 1000 / vw - x0) / (x1 - x0), ((o["y"] + o["h"] / 2) * 1000 / vh - y0) / (y1 - y0)   # x, y: top-left
        ww, hh = o["w"] * 1000 / vw / (x1 - x0), o["h"] * 1000 / vh / (y1 - y0)
        if not (0 <= cx <= 1 and 0 <= cy <= 1) or (rgb := object_color(view, cx, cy, ww, hh)) is None:
            continue
        size = 1000 * max(ww, hh)
        key = next((k for k in out if k[0] == role and k[1] == o["cls"] and max(abs(p - q) for p, q in zip(k[2], rgb)) < 40), (role, o["cls"], rgb))
        lo, hi = out.get(key, (size, size))
        out[key] = (min(lo, size), max(hi, size))
    return [(r, n, c, lo, hi) for (r, n, c), (lo, hi) in out.items()]


def move_of(controls: str, family: str):
    low = controls.lower()
    keys = {"left": "a", "right": "d", "up": "w", "down": "s"} if "wasd" in low and "arrow" not in low else \
        {"left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown"}
    mouse = "mouse" in low or "pointer" in low
    if family in ("breakout",):
        return ("pointer_x" if mouse else "lr"), keys
    if family == "racer":
        return ("ud" if "up" in low and "left" not in low else "lr"), keys
    if family in ("flappy", "rhythm", "clicker", "towerdef", "match"):
        return "none", {}
    return ("dirs4" if family in ("snake", "sokoban", "rogue") else "lr" if family == "platformer" else "dirs8"), keys


def command(act, info, box) -> str:
    vw, vh = info["viewport"]
    keys = "+".join(act.get("keys") or [])
    p, b = act.get("pointer"), act.get("buttons")
    xy = ""
    if p:
        gx = min(999, max(0, (p[0] / vw - box[0]) / (box[2] - box[0]) * 1000))
        gy = min(999, max(0, (p[1] / vh - box[1]) / (box[3] - box[1]) * 1000))
        xy = f" {gx:.0f} {gy:.0f}"
    if b and not keys:
        return "click" + (xy or " 500 500")
    if keys or b:
        return "hold " + "+".join(x for x in (keys, "Mouse" if b else "") if x) + (xy if b else "")
    return "move" + xy if xy else "wait 200"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--episodes", type=int, default=3000)
    ap.add_argument("--split", default="train", choices=list(SPLITS))
    ap.add_argument("--seeds", default="0-900")
    ap.add_argument("--envs", type=int, default=6)
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--steps", type=int, default=100)
    ap.add_argument("--out", default="data/vlm/train")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    lo, hi = (int(v) for v in a.seeds.split("-"))
    if a.split != "holdout" and hi >= HOLDOUT_SEED:
        raise SystemExit(f"seeds from {HOLDOUT_SEED} on are holdout")
    rng = random.Random(a.seed)
    out = Path(a.out)
    if (out / "samples.jsonl").exists():
        raise SystemExit(f"{out} already holds samples, and new images would replace theirs: choose another --out")
    (out / "images").mkdir(parents=True, exist_ok=True)
    f = open(out / "samples.jsonl", "w", encoding="utf-8")
    n = {"coach": 0, "actor": 0}
    t0, ep = time.time(), 0
    with VecProcArcade(a.envs, pages=a.pages, size=(960, 600)) as vec:
        while ep < a.episodes:
            specs = [(rng.choice(SPLITS[a.split]), rng.randint(lo, hi)) for _ in range(a.envs)]
            obs, infos = vec.reset(specs)
            briefs = [i["brief"] for i in infos]
            eyes = [Eyes() for _ in specs]
            when = [set(rng.sample(range(6, a.steps), 5)) | {rng.randint(0, 2)} for _ in specs]
            acts = [None] * a.envs
            for step in range(a.steps):
                for i, (o, info) in enumerate(zip(obs, infos)):
                    act = info.get("oracle") or {"keys": [], "pointer": None, "buttons": []}
                    acts[i] = act
                    eyes[i].look(o, step * 0.2, act.get("keys") or [])
                    if step not in when[i]:
                        continue
                    fam, b = specs[i][0], briefs[i]
                    e, playing = eyes[i], info["state"] == "playing"
                    me = e.tracker.me()
                    marks = [(q.x, q.y, q.vx, q.vy, me is not None and q.id == me.id) for q in e.objects if q.age >= 3 and abs(q.vx) + abs(q.vy) > 60][:16]
                    img = overlay(e.crop(o), marks)
                    name = f"images/{a.split}_{a.seed}_{ep + i:06d}_{step:03d}.jpg"
                    cv2.imwrite(str(out / name), cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
                    brief = prompts.brief({"description": b["description"], "controls": b["controls"]})
                    base = {"family": fam, "image": name}
                    cmd = command(act, info, e.box)
                    f.write(json.dumps({**base, "kind": "actor", "system": prompts.ACTOR,
                                        "user": f"{brief}\nTIME: {step * 0.2:.0f}s played, {600 - step * 0.2:.0f}s left\nThe screenshot is NOW. Your commands:",
                                        "assistant": cmd}) + "\n")
                    n["actor"] += 1
                    vw, vh = info["viewport"]
                    roles = role_colors(e.view, info["objects"], vw, vh, e.box) if playing else []
                    move, keys = move_of(b["controls"], fam)
                    mode = "turns" if fam in TURNS else "skill" if fam in SKILL_OF and roles else "actor"
                    foe = "shoot" if fam == "shooter" else "bad"
                    spec = {"mode": mode, "skills": [{"name": s, "params": {}} for s in SKILL_OF.get(fam, [])] if mode == "skill" else [],
                            "move": move, "keys": keys, "fire": "hold_mouse" if fam == "shooter" else "none", "aim": fam == "shooter",
                            "roles": [{"role": foe if r == "bad" and nm == "enemy" else r, "name": nm, "rgb": list(c), "tol": 30, "min": int(l * 0.6),
                                       "max": int(u * 1.6) + 2, "moving": None} for r, nm, c, l, u in roles][:8],
                            "start": cmd if not playing else "", "restart": cmd if info["state"] == "terminal" else "",
                            "score": info["score"] if playing else None, "score_box": None, "ended": not playing}
                    note = HINT[fam] if playing else "A menu or game-over screen is showing: start the game."
                    f.write(json.dumps({**base, "kind": "coach", "system": prompts.COACH,
                                        "user": f"{brief}\nTIME: {step * 0.2:.0f}s played, {600 - step * 0.2:.0f}s left\nSCREENSHOTS: NOW\n"
                                                f"OBJECTS on the NOW screenshot (0-999 grid):\n{e.summary()}",
                                        "assistant": f"NOTES: {note}\nACT: {cmd}\n```json\n{json.dumps(spec)}\n```"}) + "\n")
                    n["coach"] += 1
                obs, infos = vec.step(acts)
            ep += a.envs
            if ep % (a.envs * 10) == 0:
                f.flush()
                print(f"{ep} episodes, {n}, {time.time() - t0:.0f}s", flush=True)
    f.close()
    print(f"done: {n} samples in {time.time() - t0:.0f}s -> {out}")


if __name__ == "__main__":
    main()
