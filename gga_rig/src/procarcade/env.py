"""Fast rollouts of the ProcArcade games: no harness, no real time, several games per page.

    env = ProcArcadeEnv(size=(640, 400))
    obs = env.reset("snake", 7)                      # uint8 array (400, 640, 3)
    obs, info = env.step(keys=["ArrowUp"], pointer=None, buttons=[], frames=4)
    info["score"], info["state"], info["objects"], info["oracle"], info["viewport"]

    vec = VecProcArcade(16, pages=4, size=(320, 200))
    obs, infos = vec.reset([("dodge", s) for s in range(16)])
    obs, infos = vec.step([info["oracle"] for info in infos])          # or "oracle" for every game

An action is the input held during the step, {"keys": [...], "pointer": [x, y] | None, "buttons": [...]},
in the harness's key names; whatever it does not list is released. A key that must be pressed again
(one grid step per press) therefore has to be left out for a step in between, which the oracle does.
`frames` counts 20 fps frames: 4 is one decision of the competition harness (200 ms).
Pointer and object coordinates are CSS pixels of info["viewport"], not of the returned picture:
multiply by obs.shape[1] / viewport[0]. size=None returns the variant's own full viewport.

The pages run the same engine.js and family files as the harness games; only the clock differs.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import threading
from pathlib import Path
from typing import Any, Iterable, Optional, Union

import numpy as np

RIG = Path(os.environ.get("GGA_RIG_ROOT") or Path(__file__).resolve().parents[2])
GAME_DIR = RIG / "third_party" / "games" / "procarcade"
HOLDOUT_SEED = 1000                       # seeds from here on are never for training
SPLITS = {
    "train": ("dodge", "platformer", "shooter", "racer", "snake", "sokoban", "clicker", "rhythm", "stealth"),
    "dev": ("breakout", "match"),
    "holdout": ("rogue", "towerdef", "flappy"),
}
FAMILIES = tuple(f for fams in SPLITS.values() for f in fams)
ARGS = ["--disable-gpu", "--no-first-run", "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding", "--disable-dev-shm-usage"]
Action = Union[None, str, dict]


def split_of(family: str, seed: int) -> str:
    return "holdout" if seed >= HOLDOUT_SEED else next(s for s, f in SPLITS.items() if family in f)


def browsers_path() -> Optional[str]:
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    for comp in (os.environ.get("GGA_COMP_DIR"), RIG / "data/raw/competition", RIG.parent / "data/raw/competition"):
        if comp and (Path(comp) / "kit" / "browsers").is_dir():
            return str(Path(comp) / "kit" / "browsers")
    return None


class VecProcArcade:
    """n games spread over `pages` browser pages (one renderer process each, so pages run in parallel)."""

    def __init__(self, n: int = 1, pages: int = 1, size: Optional[tuple[int, int]] = (640, 400),
                 objects: bool = True, oracle: bool = True, pixels: bool = True):
        self.n, self.size = n, size
        self.pages_n = max(1, min(pages, n))
        self.flags = {"objects": objects, "oracle": oracle, "pixels": pixels}
        self.shapes: list = [None] * n
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._pw = self._browser = self._server = None
        try:
            self._run(self._open())
        except BaseException:
            self.close()
            raise

    def _run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result()

    async def _open(self) -> None:
        from playwright.async_api import async_playwright
        path = browsers_path()
        if path:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = path
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=True, args=ARGS)
        self._bodies: dict[int, bytes] = {}
        self._token = secrets.token_hex(8)
        self._server = await asyncio.start_server(self._receive, "127.0.0.1", 0, limit=1 << 22)
        self._port = self._server.sockets[0].getsockname()[1]
        self._pages = []
        for _ in range(self.pages_n):
            page = await (await self._browser.new_context(viewport={"width": 320, "height": 200})).new_page()
            await page.goto((GAME_DIR / "index.html").as_uri() + "?bare=1")
            self._pages.append(page)

    async def _receive(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """A minimal loopback HTTP server: a page POSTs its pictures to /<token>/<page>."""
        try:
            while True:
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
                path = head.split(" ", 2)[1].strip("/").split("/")
                size = next(int(ln.split(":")[1]) for ln in head.split("\r\n") if ln.lower().startswith("content-length:"))
                body = await reader.readexactly(size)
                if len(path) == 2 and path[0] == self._token:
                    self._bodies[int(path[1])] = body
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nAccess-Control-Allow-Origin: *\r\n\r\n")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError, StopIteration, ValueError):
            pass
        finally:
            writer.close()

    # -- batches
    def _decode(self, idx: list[int], runs: list[int], body: bytes, frames: list) -> None:
        buf, at = np.frombuffer(body, np.uint32), 0            # per picture: run values, then run lengths
        for i, k in zip(idx, runs):
            w, h = self.shapes[i]
            rgba = np.repeat(buf[at:at + k], buf[at + k:at + 2 * k]).view(np.uint8).reshape(h, w, 4)
            frames[i] = rgba[..., :3].copy()
            at += 2 * k

    async def _call(self, fn: str, items: dict[int, dict], *args: Any) -> tuple[list, list]:
        """items: {game index: job}. Each page gets its share in one round trip."""
        async def one(p: int, page) -> None:
            idx = [i for i in items if i % self.pages_n == p]
            if not idx:
                return
            url = f"http://127.0.0.1:{self._port}/{self._token}/{p}"
            out = await page.evaluate(f"([jobs, args]) => PA.{fn}(jobs, ...args)",
                                      [[{**items[i], "i": i} for i in idx], [*args[:-1], {**args[-1], "url": url}]])
            for i, info in zip(idx, out["infos"]):
                if "image" in info:
                    self.shapes[i] = info["image"]
                infos[i] = info
            if out["runs"]:
                self._decode(idx, out["runs"], self._bodies.pop(p), frames)
        frames, infos = [None] * self.n, [None] * self.n
        await asyncio.gather(*(one(p, page) for p, page in enumerate(self._pages)))
        return frames, infos

    def reset(self, specs: Iterable[tuple[str, int]], which: Optional[Iterable[int]] = None) -> tuple[list, list]:
        """Start (family, seed) games in slots `which` (default 0, 1, ...). Lists are indexed by slot;
        info also has "brief" and "cfg" (the variant's mechanic knobs)."""
        specs = list(specs)
        slots = list(which) if which is not None else list(range(len(specs)))
        w, h = self.size or (0, 0)
        jobs = {i: {"family": f, "seed": int(s), "w": w, "h": h} for i, (f, s) in zip(slots, specs, strict=True)}
        return self._run(self._call("vecReset", jobs, {**self.flags, "cfg": True}))

    def step(self, actions: Union[str, Iterable[Action]], frames: int = 4) -> tuple[list, list]:
        """One action per slot; "oracle" plays the scripted policy, None holds nothing. A slot never reset is skipped."""
        acts = [actions] * self.n if isinstance(actions, str) else list(actions)
        jobs = {}
        for i, a in enumerate(acts):
            if self.shapes[i] is None:
                continue
            jobs[i] = {"oracle": True} if a == "oracle" else {
                "keys": list((a or {}).get("keys") or []), "pointer": (a or {}).get("pointer"),
                "buttons": list((a or {}).get("buttons") or [])}
        return self._run(self._call("vecStep", jobs, int(frames), self.flags))

    def rollouts(self, jobs: Iterable[tuple], seconds: float, every: int = 4) -> list[dict]:
        """Whole episodes inside the pages, without pictures: jobs of (family, seed, policy[, policy seed]) with
        policy "oracle" | "idle" | "random". Returns {"best", "first", "runs", "ends", "state"} per job."""
        jobs = list(jobs)
        out: list = [None] * len(jobs)

        async def worker(page, queue) -> None:
            while queue:
                k = queue.pop()
                f, s, policy, *r = jobs[k]
                out[k] = await page.evaluate("a => PA.rollout(...a)", [f, s, policy, seconds, every, r[0] if r else 0])

        async def run() -> None:
            queue = list(range(len(jobs)))[::-1]
            await asyncio.gather(*(worker(p, queue) for p in self._pages))
        self._run(run())
        return out

    def evaluate(self, js: str, arg: Any = None) -> Any:
        """JavaScript in the first page (tests, one-off queries)."""
        return self._run(self._pages[0].evaluate(js, arg))

    def close(self) -> None:
        async def stop() -> None:
            if self._browser:
                await self._browser.close()
            if self._pw:
                await self._pw.stop()
            if self._server:
                self._server.close()
        if self._loop.is_running():
            try:
                self._run(stop())
            finally:
                self._loop.call_soon_threadsafe(self._loop.stop)
                self._thread.join(5)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class ProcArcadeEnv:
    """One game. Several of these open one browser each: use VecProcArcade for throughput."""

    def __init__(self, size: Optional[tuple[int, int]] = (640, 400), **kw: Any):
        self.vec = VecProcArcade(1, 1, size, **kw)
        self.info: dict = {}

    def reset(self, family: str, seed: int) -> np.ndarray:
        obs, infos = self.vec.reset([(family, seed)])
        self.info = infos[0]
        return obs[0]

    def step(self, keys: Iterable[str] = (), pointer=None, buttons: Iterable[str] = (), frames: int = 4):
        obs, infos = self.vec.step([{"keys": list(keys), "pointer": pointer, "buttons": list(buttons)}], frames)
        self.info = infos[0]
        return obs[0], infos[0]

    def close(self) -> None:
        self.vec.close()
