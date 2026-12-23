"""Small helpers for run_all.sh.

  python scripts/pipeline.py arm BASE.json OUT.json key=value ...     BASE with some settings changed
  python scripts/pipeline.py best BENCH_DIR BASE.json OUT.json [ARM ...]
        BASE plus the settings of every arm (or only the named ones) that the benchmark judged "better" than its first arm
"""
import json
import sys
from pathlib import Path


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def value(v: str):
    try:
        return json.loads(v)
    except json.JSONDecodeError:
        return v


def save(p, cfg):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")


def best(bench, base, out, only=()):
    arms, res, cfg = load(Path(bench) / "setup.json")["arms"], load(Path(bench) / "summary.json"), load(base)
    first = load(next(iter(arms.values())))
    won = [a for a, r in res.items() if r.get("verdict") == "better" and arms.get(a, "").endswith(".json") and (not only or a in only)]
    for a in sorted(won, key=lambda a: res[a]["diff"]):              # the largest gain is applied last and wins a conflict
        cfg.update({k: v for k, v in load(arms[a]).items() if first.get(k) != v and not k.startswith(("_", "llm"))})
    cfg["_comment"] = f"{Path(base).name} plus the winners of {Path(bench).name}: {', '.join(won) or 'none'}"
    save(out, cfg)
    print(f"{out}: {cfg['_comment']}")
    return won


if __name__ == "__main__":
    cmd, *a = sys.argv[1:] or [""]
    if cmd == "arm" and len(a) >= 2:
        save(a[1], {**load(a[0]), **{k: value(v) for k, v in (x.split("=", 1) for x in a[2:])}})
    elif cmd == "best" and len(a) >= 3:
        best(*a[:3], a[3:])
    else:
        sys.exit(__doc__)
