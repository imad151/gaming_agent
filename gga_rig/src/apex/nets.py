"""Small networks used at play time (torch is imported only when a weight file is configured).

ReflexNet      set of role-labelled objects -> move; trained by PPO in train/semsim.py (no pixels, so
               it transfers to any game whose objects the coach can label)
PerceptionNet  two frames -> object heatmaps by role + "is a run in progress"; trained on ProcArcade
HudNet         crop of a number -> digits (CTC); trained on synthetic HUDs
"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .mpc import DEFAULT_KEYS

K = 24                                              # objects per scene
OBJ_ROLES = ("good", "bad", "shoot", "solid", "goal")
OBJ_F, SELF_F = 6 + len(OBJ_ROLES), 6 + 2 + 4 + 1 + 2 + 8
ACTIONS = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)]
MOVE_MODES = ("lr", "ud", "dirs4", "dirs8")
_ALLOWED = {"lr": [0, 1, 2], "ud": [0, 3, 4], "dirs4": [0, 1, 2, 3, 4], "dirs8": list(range(9))}


def mode_mask(device=None) -> torch.Tensor:
    m = torch.zeros(4, 9, dtype=torch.bool, device=device)
    for i, n in enumerate(MOVE_MODES):
        m[i, _ALLOWED[n]] = True
    return m


def featurize(me, obj, role, valid, speed, mode, fires, last_dir, hist):
    """me (B,6: x y vx vy w h), obj (B,K,6 same), role (B,K) index into OBJ_ROLES, valid (B,K) bool,
    speed (B,2), mode (B,) index, fires (B,), last_dir (B,2), hist (B,8: two past (cmd, displacement))."""
    rel = torch.cat([(obj[..., :2] - me[:, None, :2]) / 400.0, (obj[..., 2:4]) / 600.0, obj[..., 4:6] / 200.0], -1)
    of = torch.cat([rel, F.one_hot(role.long().clamp(0, 4), 5).to(rel.dtype)], -1) * valid[..., None]
    sf = torch.cat([me[:, :2] / 500.0 - 1.0, me[:, 2:4] / 600.0, me[:, 4:6] / 200.0, speed / 600.0,
                    F.one_hot(mode.long(), 4).to(rel.dtype), fires[:, None].to(rel.dtype), last_dir, hist], -1)
    return of, sf


class ReflexNet(nn.Module):
    def __init__(self, d=128):
        super().__init__()
        self.d = d
        self.obj = nn.Sequential(nn.Linear(OBJ_F + SELF_F, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU())
        self.att = nn.MultiheadAttention(d, 4, batch_first=True)
        self.norm = nn.LayerNorm(d)
        self.trunk = nn.Sequential(nn.Linear(2 * d + SELF_F, 2 * d), nn.SiLU(), nn.Linear(2 * d, 2 * d), nn.SiLU())
        self.pi, self.v = nn.Linear(2 * d, 9), nn.Linear(2 * d, 1)
        nn.init.orthogonal_(self.pi.weight, 0.01)
        self.register_buffer("mask", mode_mask(), persistent=False)

    def forward(self, of, sf, valid, mode):
        x = self.obj(torch.cat([of, sf[:, None].expand(-1, of.shape[1], -1)], -1))
        pad = ~valid
        pad = pad & ~pad.all(1, keepdim=True)              # attention needs one key even in an empty scene
        x = self.norm(x + self.att(x, x, x, key_padding_mask=pad, need_weights=False)[0]) * valid[..., None]
        pooled = torch.cat([x.masked_fill(~valid[..., None], -10.0).max(1).values, x.sum(1) / valid.sum(1, keepdim=True).clamp(min=1)], -1)
        h = self.trunk(torch.cat([pooled, sf], -1))
        return self.pi(h).masked_fill(~self.mask[mode.long()], -1e9), self.v(h)[:, 0]


class ReflexRunner:
    """Play-time wrapper with the same interface as a skill."""

    def __init__(self, path: str):
        ck = torch.load(path, map_location="cpu", weights_only=True)
        torch.set_num_threads(2)
        self.net = ReflexNet(ck.get("d", 128)).eval()
        self.net.load_state_dict(ck["model"])

    @torch.inference_mode()
    def act(self, spec, roles, speed, state):
        me = roles["me"][0]
        st = state or {"last": (0.0, 0.0), "pos": (me.x, me.y), "hist": [0.0] * 8, "tick": 0}
        disp = ((me.x - st["pos"][0]) / 100.0, (me.y - st["pos"][1]) / 100.0)
        hist = (st["hist"][4:] + [*st["last"], *disp])[-8:]
        rows = [(o, i) for i, r in enumerate(OBJ_ROLES) for o in roles[r]]
        rows.sort(key=lambda p: math.hypot(p[0].x - me.x, p[0].y - me.y))
        rows = rows[:K]
        obj, role, valid = torch.zeros(1, K, 6), torch.zeros(1, K, dtype=torch.long), torch.zeros(1, K, dtype=torch.bool)
        for j, (o, i) in enumerate(rows):
            obj[0, j] = torch.tensor([o.x, o.y, o.vx, o.vy, o.w, o.h])
            role[0, j], valid[0, j] = i, True
        sp = torch.tensor([[speed[0] or speed[1] or 350.0, speed[1] or speed[0] or 350.0]])
        mode = torch.tensor([MOVE_MODES.index(spec.move)])
        fires = torch.tensor([float(spec.fire != "none")])
        me_t = torch.tensor([[me.x, me.y, me.vx, me.vy, me.w, me.h]], dtype=torch.float32)
        of, sf = featurize(me_t, obj, role, valid, sp, mode, fires, torch.tensor([st["last"]], dtype=torch.float32),
                           torch.tensor([hist], dtype=torch.float32))
        logits, _ = self.net(of, sf, valid, mode)
        d = ACTIONS[int(logits.argmax())]
        k = {**DEFAULT_KEYS, **spec.keys}
        held = ([k["left"]] if d[0] < 0 else [k["right"]] if d[0] > 0 else []) + \
               ([k["up"]] if d[1] < 0 else [k["down"]] if d[1] > 0 else [])
        st = {"last": (float(d[0]), float(d[1])), "pos": (me.x, me.y), "hist": hist, "tick": st["tick"] + 1}
        if spec.fire == "hold_key" or (spec.fire == "tap_key" and st["tick"] % 2):
            held.append(k["fire"])
        aim = ""
        if spec.aim and roles["shoot"]:
            from .mpc import lead_point
            t = min(roles["shoot"], key=lambda o: math.hypot(o.x - me.x, o.y - me.y))
            aim = " %.0f %.0f" % lead_point((me.x, me.y), t, 900.0)
        if spec.fire == "hold_mouse":
            held.append("Mouse")
        return ("hold " + "+".join(held) + aim if held else "move" + aim if aim else "release"), st


# ------------------------------------------------------------------------------------- perception
P_CLASSES = ("player", "enemy", "hazard", "pickup", "goal", "projectile", "platform", "ui_button")
P_ROLE = {"player": "me", "enemy": "bad", "hazard": "bad", "pickup": "good", "goal": "goal", "projectile": "bad",
          "platform": "solid", "ui_button": ""}
P_H, P_W, STRIDE = 192, 320, 4


def _block(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.GroupNorm(8, o), nn.SiLU(),
                         nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.GroupNorm(8, o), nn.SiLU())


class PerceptionNet(nn.Module):
    """U-Net trunk at stride 4 on (now, previous) frames. Outputs class heatmaps, box size, and state logits."""

    def __init__(self, w=32):
        super().__init__()
        self.w = w
        self.s = nn.Sequential(_block(6, w, 2), _block(w, 2 * w, 2))
        self.d1, self.d2, self.d3 = _block(2 * w, 4 * w, 2), _block(4 * w, 8 * w, 2), _block(8 * w, 8 * w, 2)
        self.u3, self.u2, self.u1 = _block(16 * w, 4 * w), _block(8 * w, 2 * w), _block(4 * w, 2 * w)
        self.heat, self.size = nn.Conv2d(2 * w, len(P_CLASSES), 1), nn.Conv2d(2 * w, 2, 1)
        self.state = nn.Sequential(nn.Linear(8 * w, 64), nn.SiLU(), nn.Linear(64, 3))      # menu, playing, terminal
        nn.init.constant_(self.heat.bias, -4.0)

    def forward(self, x):
        a = self.s(x)
        b = self.d1(a)
        c = self.d2(b)
        d = self.d3(c)
        up = lambda t, like: F.interpolate(t, size=like.shape[-2:], mode="nearest")
        y = self.u3(torch.cat([up(d, c), c], 1))
        y = self.u2(torch.cat([up(y, b), b], 1))
        y = self.u1(torch.cat([up(y, a), a], 1))
        return self.heat(y), F.softplus(self.size(y)), self.state(d.mean((2, 3)))


def to_input(view: np.ndarray, prev: np.ndarray | None) -> np.ndarray:
    """(6, P_H, P_W) float array of two RGB views, squeezed to the network's size."""
    import cv2
    f = lambda v: cv2.resize(v, (P_W, P_H), interpolation=cv2.INTER_AREA)
    a = f(view)
    b = f(prev) if prev is not None and prev.shape == view.shape else a
    return np.concatenate([a, b], -1).transpose(2, 0, 1).astype(np.float32) / 255.0


def peaks(heat: torch.Tensor, size: torch.Tensor, thr=0.35, limit=40):
    """[(class index, score, x, y, w, h)] on the 0-999 grid, for one image."""
    p = heat.sigmoid()
    keep = (F.max_pool2d(p[None], 3, 1, 1)[0] == p) & (p > thr)
    c, y, x = keep.nonzero(as_tuple=True)
    s = p[c, y, x]
    o = s.argsort(descending=True)[:limit]
    hh, ww = p.shape[-2:]
    return [(int(c[i]), float(s[i]), (float(x[i]) + 0.5) * 1000 / ww, (float(y[i]) + 0.5) * 1000 / hh,
             float(size[0, y[i], x[i]]) * 100, float(size[1, y[i], x[i]]) * 100) for i in o]


class PerceptionRunner:
    def __init__(self, path: str):
        ck = torch.load(path, map_location="cpu", weights_only=True)
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.net = PerceptionNet(ck.get("w", 32)).eval().to(self.dev)
        self.net.load_state_dict(ck["model"])
        self.found = []

    @torch.inference_mode()
    def look(self, eyes) -> float | None:
        """Runs the net on the current view; returns P(terminal screen)."""
        if eyes.view is None:
            self.found = []
            return None
        x = torch.from_numpy(to_input(eyes.view, eyes.prev))[None].to(self.dev)
        h, s, st = self.net(x)
        self.found = peaks(h[0].float().cpu(), s[0].float().cpu())
        return float(st[0].softmax(-1)[2])

    def merge(self, roles, spec):
        """Fills roles the coach's colours did not find (it never overrides the coach)."""
        from .vision import Obj
        have = {r.role for r in spec.roles}
        for c, score, x, y, w, h in self.found:
            r = P_ROLE[P_CLASSES[c]]
            if not r or r in have or (r == "me" and roles["me"]):
                continue
            roles[r].append(Obj(x, y, w, h, 9, (0, 0, 0), role=r))
        return roles


# ------------------------------------------------------------------------------------- HUD numbers
HUD_CHARS = "0123456789.,:-/%$"                      # index 0 of the CTC output is the blank
HUD_H, HUD_W = 32, 192


class HudNet(nn.Module):
    def __init__(self, w=32):
        super().__init__()
        self.w = w
        self.c = nn.Sequential(_block(1, w), nn.MaxPool2d(2), _block(w, 2 * w), nn.MaxPool2d((2, 2)),
                               _block(2 * w, 4 * w), nn.MaxPool2d((2, 1)), _block(4 * w, 4 * w), nn.MaxPool2d((2, 1)))
        self.r = nn.GRU(4 * w * 2, 96, batch_first=True, bidirectional=True)
        self.o = nn.Linear(192, 1 + len(HUD_CHARS) + 1)     # last class: any other glyph (labels, icons)

    def forward(self, x):                                   # (B,1,32,192) -> (B,48,classes)
        y = self.c(x)
        y = y.flatten(1, 2).transpose(1, 2)
        return self.o(self.r(y)[0])


def hud_input(crop: np.ndarray) -> np.ndarray:
    import cv2
    g = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
    h, w = g.shape
    s = min(HUD_H / h, HUD_W / w)
    g = cv2.resize(g, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    pad = float(np.median(np.concatenate([g[0], g[-1]])))
    out = np.full((HUD_H, HUD_W), pad, np.float32)
    y = (HUD_H - g.shape[0]) // 2
    out[y:y + g.shape[0], :g.shape[1]] = g
    return (out[None] - out.mean()) / (out.std() + 8.0)


def ctc_text(logits: torch.Tensor) -> tuple[str, float]:
    p, i = logits.softmax(-1).max(-1)
    out, prev, conf = [], 0, 1.0
    for q, c in zip(p.tolist(), i.tolist()):
        if c != prev and c != 0:
            out.append(HUD_CHARS[c - 1] if c <= len(HUD_CHARS) else "~")
            conf = min(conf, q)
        prev = c
    return "".join(out), conf


class HudRunner:
    def __init__(self, path: str, min_conf=0.8):
        ck = torch.load(path, map_location="cpu", weights_only=True)
        self.net = HudNet(ck.get("w", 32)).eval()
        self.net.load_state_dict(ck["model"])
        self.min_conf = min_conf

    @torch.inference_mode()
    def read(self, crop) -> float | None:
        if crop is None or min(crop.shape[:2]) < 5:
            return None
        import re
        text, conf = ctc_text(self.net(torch.from_numpy(hud_input(crop))[None])[0])
        if conf < self.min_conf:
            return None
        nums = re.findall(r"-?\d[\d,]*(?:\.\d+)?", text)
        return float(nums[0].replace(",", "")) if nums else None
