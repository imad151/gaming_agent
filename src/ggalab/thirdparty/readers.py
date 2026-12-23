"""Score readers for third-party BROWSER games, built from each registry entry's "score" field
(source "js"): a JS expression evaluated in the page every animation frame, exactly like the
official readers (gga.state). The file is pinned by its current sha256 at harness build time."""
from __future__ import annotations

import hashlib
import json

from ggalab.thirdparty.registry import DEFAULT_JS_EXPR, load_registry

STATES = ("loading", "menu", "setup", "playing", "terminal")


def _body(expr: str, state_expr: str) -> str:
    return (
        f"const v = (() => {{ try {{ return ({expr}); }} catch (e) {{ return undefined; }} }})();"
        f"const s0 = (() => {{ try {{ return ({state_expr}); }} catch (e) {{ return undefined; }} }})();"
        "if (typeof v !== 'number' || !Number.isFinite(v)) return {state:'loading', value:0};"
        f"const s = {json.dumps(list(STATES))}.includes(s0) ? s0 : 'playing';"
        "return {state:s, value:v};")


def build_thirdparty_readers() -> dict:
    from gga.state import Hook, Reader, reader_js
    readers = {}
    for g in load_registry().values():
        sc = g.score or {}
        if g.kind != "browser" or sc.get("source") != "js" or not g.entry:
            continue
        rel = sc.get("inject_into") or g.entry
        path = g.folder / rel
        js = reader_js(_body(sc.get("expr") or DEFAULT_JS_EXPR, sc.get("state_expr") or "globalThis.__ggaState"))
        append = f"<script>{js}</script>" if path.suffix.lower() in (".html", ".htm") else js
        readers[g.id] = Reader(
            game=g.id,
            hooks=(Hook(path=f"thirdparty/{g.id}/{rel}",
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), append=append),),
            aggregation="min" if (g.scoring or {}).get("direction") == "minimize" else "max",
            note="third-party registry reader")
    return readers
