"""Summary of an APEX_LOG_PATH trace: who acted, step times, life-cycle changes."""
import collections
import json
import sys

rows = [json.loads(l) for l in open(sys.argv[1])]
if not rows:
    sys.exit("empty trace")
ms = sorted(r["ms"] for r in rows)
print(len(rows), "decisions; who:", dict(collections.Counter(r["who"] for r in rows)))
print(f"step ms p50 {ms[len(ms) // 2]} p95 {ms[int(len(ms) * .95)]} max {ms[-1]}; player known {sum(r['me'] for r in rows) / len(rows):.0%}")
prev = None
for r in rows:
    key = (r["life"], r["arm"])
    if key != prev:
        print(f"  t={r['t']:.1f} life={r['life']} arm={r['arm']} who={r['who']} cmd={r['cmd']} score={r['score']} objs={r['objs']}")
    prev = key
