"""Trains the perception network (objects by role, menu / playing / game over) on ProcArcade shards.

  python train/train_perception.py --data data/perception/train --val data/perception/dev --epochs 12 --out models/perception.pt
  python train/train_perception.py --smoke --data data/perception/smoke
"""
import argparse
import math
import random
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from apex.nets import P_CLASSES, P_H, P_W, STRIDE, PerceptionNet, peaks, to_input
from apex.vision import content_box


class Shards(torch.utils.data.Dataset):
    def __init__(self, root, train: bool):
        self.files = [np.load(p, allow_pickle=True) for p in sorted(Path(root).glob("*.npz"))]
        if not self.files:
            raise SystemExit(f"no shards in {root}: run train/gen_perception_data.py")
        self.data = [{k: f[k] for k in f.files} for f in self.files]
        self.at = [np.concatenate([[0], np.cumsum(d["count"])]) for d in self.data]
        self.index = [(s, i) for s, d in enumerate(self.data) for i in range(len(d["count"]))]
        self.train = train

    def __len__(self):
        return len(self.index)

    def __getitem__(self, k):
        s, i = self.index[k]
        d = self.data[s]
        dec = lambda b: cv2.cvtColor(cv2.imdecode(np.frombuffer(b, np.uint8), 1), cv2.COLOR_BGR2RGB)
        now, prev = dec(d["now"][i]), dec(d["prev"][i])
        boxes = d["boxes"][self.at[s][i]:self.at[s][i + 1]].copy()
        x0, y0, x1, y1 = content_box(now)                          # the same crop as at play time
        h, w = now.shape[:2]
        if self.train:
            r = random.Random()
            j = lambda v, lo, hi: min(hi, max(lo, v + r.uniform(-0.03, 0.03)))
            x0, y0, x1, y1 = j(x0, 0, .4), j(y0, 0, .4), j(x1, .6, 1), j(y1, .6, 1)
        cut = lambda a: a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        now, prev = cut(now), cut(prev)
        boxes[:, 1], boxes[:, 3] = (boxes[:, 1] - 1000 * x0) / (x1 - x0), boxes[:, 3] / (x1 - x0)
        boxes[:, 2], boxes[:, 4] = (boxes[:, 2] - 1000 * y0) / (y1 - y0), boxes[:, 4] / (y1 - y0)
        x = to_input(now, prev)
        if self.train:
            if r.random() < 0.5:
                x = x[:, :, ::-1].copy()
                boxes[:, 1] = 1000 - boxes[:, 1]
            perm = np.random.permutation(3) if r.random() < 0.5 else np.arange(3)            # colours carry no fixed meaning
            x = x[np.concatenate([perm, perm + 3])]
            if r.random() < 0.3:
                x = 1.0 - x
            x = np.clip(x * r.uniform(0.7, 1.3) + r.uniform(-0.12, 0.12), 0, 1).astype(np.float32)
        gh, gw = P_H // STRIDE, P_W // STRIDE
        heat, size, mask = np.zeros((len(P_CLASSES), gh, gw), np.float32), np.zeros((2, gh, gw), np.float32), np.zeros((gh, gw), np.float32)
        yy, xx = np.mgrid[:gh, :gw]
        for c, bx, by, bw, bh in boxes:
            if not (0 <= bx < 1000 and 0 <= by < 1000):
                continue
            cx, cy = int(bx * gw / 1000), int(by * gh / 1000)
            sx, sy = max(0.7, bw * gw / 1000 / 6), max(0.7, bh * gh / 1000 / 6)
            g = np.exp(-((xx - cx) ** 2 / (2 * min(sx, 4) ** 2) + (yy - cy) ** 2 / (2 * min(sy, 4) ** 2)))
            heat[int(c)] = np.maximum(heat[int(c)], g)
            near = (abs(xx - cx) <= 1) & (abs(yy - cy) <= 1)
            size[0][near], size[1][near], mask[near] = bw / 100, bh / 100, 1
        return x, heat, size, mask, int(d["state"][i])


def loss_fn(out, heat, size, mask, state):
    h, s, st = out
    p = h.sigmoid().clamp(1e-4, 1 - 1e-4)
    pos = heat.gt(0.99).float()
    focal = -(pos * (1 - p) ** 2 * p.log() + (1 - pos) * (1 - heat) ** 4 * p ** 2 * (1 - p).log()).sum() / pos.sum().clamp(min=1)
    box = ((s - size).abs() * mask[:, None]).sum() / mask.sum().clamp(min=1)
    return focal + 0.3 * box + 0.5 * F.cross_entropy(st, state), focal


@torch.no_grad()
def validate(net, data, dev, n=600, tol=30):
    """Per class recall / precision (centre within `tol` of 1000 grid units, or inside half the box), state accuracy."""
    net.eval()
    tp, fn, fp, ok, tot = np.zeros(8), np.zeros(8), np.zeros(8), 0, 0
    for k in np.linspace(0, len(data) - 1, min(n, len(data))).astype(int):
        x, heat, size, _, st = data[k]
        h, s, sl = net(torch.from_numpy(x)[None].to(dev))
        ok, tot = ok + (int(sl.argmax()) == st), tot + 1
        found = peaks(h[0].float().cpu(), s[0].float().cpu())
        c, y, xx = np.nonzero(heat > 0.99)
        gt = [(ci, (xi + .5) * 1000 / heat.shape[2], (yi + .5) * 1000 / heat.shape[1], size[0, yi, xi] * 50, size[1, yi, xi] * 50) for ci, yi, xi in zip(c, y, xx)]
        used = set()
        for ci, gx, gy, hw, hh in gt:
            j = next((j for j, f in enumerate(found) if j not in used and f[0] == ci and abs(f[2] - gx) < max(tol, hw) and abs(f[3] - gy) < max(tol, hh)), None)
            if j is None:
                fn[ci] += 1
            else:
                used.add(j)
                tp[ci] += 1
        for j, f in enumerate(found):
            fp[f[0]] += j not in used
    net.train()
    rec, prec = tp / np.maximum(1, tp + fn), tp / np.maximum(1, tp + fp)
    f1 = 2 * tp.sum() / max(1, 2 * tp.sum() + fn.sum() + fp.sum())
    return {"f1": f1, "state_acc": ok / max(1, tot), "recall": {c: round(float(r), 2) for c, r, t in zip(P_CLASSES, rec, tp + fn) if t},
            "precision": {c: round(float(r), 2) for c, r, t in zip(P_CLASSES, prec, tp + fp) if t}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="data/perception/train")
    ap.add_argument("--val", help="shards of families never trained on (default: the training shards, smoke only)")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1.5e-3)
    ap.add_argument("--width", type=int, default=32)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="models/perception.pt")
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    train = Shards(a.data, True)
    val = Shards(a.val or a.data, False)
    if a.smoke:
        a.batch, a.workers, a.epochs = 16, 2, 2
    dl = torch.utils.data.DataLoader(train, a.batch, shuffle=True, num_workers=a.workers, drop_last=len(train) > a.batch, persistent_workers=a.workers > 0)
    net = PerceptionNet(a.width).to(dev)
    opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=0.02)
    total = a.epochs * len(dl)
    lr = lambda s: min(1, (s + 1) / max(1, min(500, total // 10))) * 0.5 * (1 + math.cos(math.pi * s / total))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr)
    best, t0, amp = -1.0, time.time(), torch.bfloat16
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    print(f"{len(train)} training frames, {len(val)} validation frames ({'held-out families' if a.val else 'SAME as training'})")
    for ep in range(a.epochs):
        agg = []
        for batch in dl:
            x, *t = (b.to(dev, non_blocking=True) for b in batch)
            with torch.autocast(dev, amp, enabled=dev == "cuda"):
                out = net(x)
            loss, focal = loss_fn([o.float() for o in out], *t)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            agg.append(focal.item())
        v = validate(net, val, dev, 60 if a.smoke else 600)
        print(f"epoch {ep + 1}/{a.epochs} focal {np.mean(agg):.3f} {time.time() - t0:.0f}s val {v}", flush=True)
        if v["f1"] >= best:
            best = v["f1"]
            torch.save({"model": net.state_dict(), "w": a.width, "f1": float(best)}, a.out)


if __name__ == "__main__":
    main()
