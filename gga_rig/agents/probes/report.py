"""report.py RUN_DIR [FRAMES_DIR SHEET.jpg]: status, the times the score changed, a contact sheet of the frames."""
import json
import sys
from pathlib import Path

for ep in sorted(Path(sys.argv[1]).glob("*/episode.json")):
    e = json.loads(ep.read_text())
    rows = [json.loads(l) for l in (ep.parent / "steps.jsonl").open()]
    ch, last = [], object()
    for r in (r for r in rows if r.get("value") is not None):
        if r.get("value") != last:
            last = r.get("value")
            ch.append(f"{r['elapsed_s']:.1f}s={last:g}[{r['state']}]" if isinstance(last, (int, float)) else str(last))
    shown = ch if len(ch) <= 24 else ch[:12] + ["..."] + ch[-10:]
    print(e["game"], e["status"], "best", e["raw_best"], "score", e["score"], "speed", e["render_stats"].get("speed"),
          "errs", sum(1 for r in rows if r.get("ok") is False), "|", " ".join(shown))
if len(sys.argv) > 3:
    from PIL import Image, ImageDraw
    fs = sorted(Path(sys.argv[2]).glob("t*.jpg"))
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    fs = [fs[round(i * (len(fs) - 1) / max(1, min(n, len(fs)) - 1))] for i in range(min(n, len(fs)))] if fs else []
    if fs:
        w0, h0 = Image.open(fs[0]).size
        W = 420; H = round(W * h0 / w0); cols = 4
        im = Image.new("RGB", (cols * W, -(-len(fs) // cols) * (H + 12)), "white")
        d = ImageDraw.Draw(im)
        for k, f in enumerate(fs):
            x, y = k % cols * W, k // cols * (H + 12)
            im.paste(Image.open(f).convert("RGB").resize((W, H)), (x, y + 12)); d.text((x + 2, y), f.stem, fill="black")
        im.save(sys.argv[3], quality=82)
