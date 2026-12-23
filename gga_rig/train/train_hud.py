"""Trains the HUD number reader on synthetic score displays (fonts on this machine + pixel fonts drawn by OpenCV).

  python train/train_hud.py --steps 20000 --out models/hud.pt
  python train/train_hud.py --smoke
"""
import argparse
import glob
import random
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from io import BytesIO
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from apex.nets import HUD_CHARS, HudNet, ctc_text, hud_input

LABELS = ["Score", "SCORE", "Points", "Pts", "Gold", "Coins", "Money", "Level", "LVL", "Best", "HI", "Time", "Kills", "Wave", "Floor", "x", "$", ""]
FONTS = sorted({p for d in ("/usr/share/fonts", "/usr/local/share/fonts", str(Path.home() / ".fonts"), "/mnt/c/Windows/Fonts", "assets/fonts")
                for p in glob.glob(f"{d}/**/*.[to]tf", recursive=True)
                if not any(s in p.lower() for s in ("symbol", "wingding", "webding", "emoji", "mdl2", "icons", "holomdl", "marlett", "math"))
                and Path(p).stat().st_size < 1_500_000})          # large ones are CJK fonts: slow, and 20 MB a copy


@lru_cache(None)
def font_bytes(path):
    return Path(path).read_bytes()


@lru_cache(64)                                                     # each entry holds its own copy of the font
def get_font(path, size):
    return ImageFont.truetype(BytesIO(font_bytes(path)), size)


def number(r: random.Random) -> str:
    v = r.randint(0, 10 ** r.choice([1, 2, 2, 3, 3, 4, 5, 6]))
    k = r.random()
    if k < 0.10:
        return f"{v:,}"
    if k < 0.18:
        return f"{v / 10:.1f}"
    if k < 0.24:
        return f"{v}/{v + r.randint(0, 50)}"
    if k < 0.29:
        return f"${v}"
    if k < 0.33:
        return f"{v % 100}%"
    if k < 0.37:
        return f"{v % 60}:{r.randint(0, 59):02d}"
    if k < 0.45:
        return str(v).zfill(r.randint(3, 7))
    return str(v)


def render(seed: int) -> tuple[np.ndarray, str]:
    """(RGB crop, target). Letters of the label become the single "other" glyph "~"."""
    r = random.Random(seed)
    num, label = number(r), r.choice(LABELS) if r.random() < 0.55 else ""
    sep = r.choice([": ", " ", ":", "  "]) if label else ""
    text = label + sep + num
    bg = tuple(r.randint(0, 255) for _ in range(3))
    fg = tuple(r.randint(0, 255) for _ in range(3))
    while abs(sum(fg) - sum(bg)) < 200:
        bg, fg = tuple(r.randint(0, 255) for _ in range(3)), tuple(r.randint(0, 255) for _ in range(3))
    if FONTS and r.random() < 0.8:
        size = r.randint(11, 48)
        try:
            font = get_font(r.choice(FONTS), size)
            x0, y0, x1, y1 = font.getbbox(text)
        except Exception:
            return render(seed + 10_000_019)
        w, h = x1 - x0 + r.randint(4, 30), y1 - y0 + r.randint(4, 20)
        img = Image.new("RGB", (max(12, w), max(10, h)), bg)
        d = ImageDraw.Draw(img)
        at = (r.randint(1, 8) - x0, (h - (y1 - y0)) // 2 - y0)
        if r.random() < 0.3:
            d.text((at[0] + 1, at[1] + 1), text, font=font, fill=tuple(c // 3 for c in fg))
        d.text(at, text, font=font, fill=fg)
        a = np.asarray(img).copy()
    else:
        f, sc = r.choice([0, 1, 2, 3, 4, 5]), r.uniform(0.5, 1.6)
        th = r.randint(1, 3)
        (w, h), b = cv2.getTextSize(text, f, sc, th)
        a = np.full((h + b + r.randint(4, 16), w + r.randint(6, 24), 3), bg, np.uint8)
        cv2.putText(a, text, (3, h + 3), f, sc, fg, th, cv2.LINE_AA if r.random() < 0.5 else cv2.LINE_8)
    if r.random() < 0.3:
        a = np.clip(a + np.random.default_rng(seed).normal(0, r.uniform(2, 14), a.shape), 0, 255).astype(np.uint8)
    if r.random() < 0.5:                                          # rescaled canvas
        s = r.uniform(0.45, 0.9)
        a = cv2.resize(a, (max(8, int(a.shape[1] * s)), max(8, int(a.shape[0] * s))), interpolation=cv2.INTER_AREA)
    a = cv2.imdecode(cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, r.randint(60, 95)])[1], 1)
    target = "".join(c if c in HUD_CHARS else "" if c == " " else "~" for c in text)
    return a, target


def batch(seeds):
    X, Y = [], []
    for s in seeds:
        a, t = render(s)
        X.append(hud_input(a))
        Y.append(t)
    return np.stack(X).astype(np.float32), Y


def encode(ts):
    ids = [[HUD_CHARS.index(c) + 1 if c in HUD_CHARS else len(HUD_CHARS) + 1 for c in t] for t in ts]
    return torch.tensor([i for t in ids for i in t]), torch.tensor([len(t) for t in ids])


@torch.no_grad()
def accuracy(net, dev, n=1024):
    net.eval()
    ok = done = sure = sure_ok = 0
    for i in range(0, n, 256):
        x, y = batch(range(10 ** 9 + i, 10 ** 9 + i + 256))       # seeds never used in training
        out = net(torch.from_numpy(x).to(dev)).cpu()
        for o, t in zip(out, y):
            p, conf = ctc_text(o)
            digits = lambda s: "".join(c for c in s if c.isdigit())
            good = digits(p) == digits(t)
            ok, done = ok + good, done + 1
            sure, sure_ok = sure + (conf > 0.8), sure_ok + (conf > 0.8 and good)
    net.train()
    return ok / done, sure_ok / max(1, sure), sure / done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="models/hud.pt")
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        a.steps, a.batch, a.workers = 600, 128, min(4, a.workers)
    for p in FONTS:
        font_bytes(p)                                             # read once, shared by all workers
    # forked before the GPU is touched: the workers share this process's memory instead of loading torch again
    ex = ProcessPoolExecutor(a.workers, mp_context=get_context("fork"), initializer=cv2.setNumThreads, initargs=(1,))
    ex.submit(int).result()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"{len(FONTS)} fonts, device {dev}")
    net = HudNet().to(dev)
    opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, total_steps=a.steps + 1, pct_start=0.1)
    ctc = torch.nn.CTCLoss(zero_infinity=True)
    t0, best = time.time(), -1.0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with ex:
        jobs = [ex.submit(batch, range(s * a.batch, (s + 1) * a.batch)) for s in range(min(a.steps, 16))]
        for step in range(a.steps):
            x, y = jobs.pop(0).result()
            nxt = step + 16
            if nxt < a.steps:
                jobs.append(ex.submit(batch, range(nxt * a.batch, (nxt + 1) * a.batch)))
            tgt, lens = encode(y)
            lp = net(torch.from_numpy(x).to(dev)).log_softmax(-1).transpose(0, 1)
            loss = ctc(lp, tgt.to(dev), torch.full((len(y),), lp.shape[0]), lens)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            if (step + 1) % max(1, a.steps // (4 if a.smoke else 25)) == 0:
                acc, prec, cover = accuracy(net, dev, 512 if a.smoke else 2048)
                print(f"step {step + 1} loss {loss.item():.3f} exact {acc:.3f} | when confident {prec:.3f} (covers {cover:.2f}) | {time.time() - t0:.0f}s", flush=True)
                if acc >= best:
                    best = acc
                    torch.save({"model": net.state_dict(), "w": net.w, "acc": acc}, a.out)


if __name__ == "__main__":
    main()
