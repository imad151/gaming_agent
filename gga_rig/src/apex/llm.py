"""Model backends: an OpenAI-compatible server (SGLang / vLLM / scripts/serve_hf.py) or a mock."""
from __future__ import annotations

import base64
import http.client
import json
import re
import threading
import time
from urllib.parse import urlparse

import cv2
import numpy as np


def jpeg_url(img: np.ndarray, side: int, quality: int = 88) -> str:
    h, w = img.shape[:2]
    s = side / max(h, w)
    if abs(s - 1) > 0.02:
        s = min(s, 3.0)
        img = cv2.resize(img, (max(28, round(w * s)), max(28, round(h * s))),
                         interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


class LLMError(RuntimeError):
    pass


class OpenAIBackend:
    def __init__(self, url: str, model: str):
        u = urlparse(url)
        self.host, self.port, self.model = u.hostname, u.port or 80, model
        self.local = threading.local()
        self._ready, self._polled = False, 0.0
        self.stats = {"calls": 0, "errors": 0, "seconds": 0.0, "out_tokens": 0}

    def ready(self) -> bool:
        """Cheap and non-blocking after the first success; polls /health at most every 3 s."""
        now = time.time()
        if self._ready or now - self._polled < 3.0:
            return self._ready
        self._polled = now
        for path in ("/health", "/v1/models"):
            try:
                c = http.client.HTTPConnection(self.host, self.port, timeout=0.08)
                c.request("GET", path)
                ok = c.getresponse().status == 200
                c.close()
                if ok:
                    self._ready = True
                    break
            except (OSError, http.client.HTTPException):
                pass
        return self._ready

    def wait(self, seconds: float) -> bool:
        end = time.time() + seconds
        while not self.ready() and time.time() < end:
            time.sleep(1.0)
        return self._ready

    def chat(self, system: str, messages: list[dict], max_tokens: int, think: int = 0, temperature: float = 0.0,
             stop=None, timeout: float = 60.0, kind: str = "") -> tuple[str, str]:
        """(reply, reasoning). A reply whose reasoning used up all tokens is finished without thinking."""
        text, thought = self._chat(system, messages, max_tokens, think, temperature, stop, timeout)
        if think and not text and thought:
            last = messages[-1]
            tail = {"type": "text", "text": "YOUR ANALYSIS SO FAR (unfinished):\n" + thought[-3000:]
                    + "\n\nNow reply in exactly the required format."}
            again = messages[:-1] + [{**last, "content": list(last["content"]) + [tail]}]
            text, _ = self._chat(system, again, max_tokens, 0, 0.0, stop, timeout)
        return text, thought

    def _chat(self, system, messages, max_tokens, think, temperature, stop, timeout):
        body = {"model": self.model, "messages": [{"role": "system", "content": system}] + messages,
                "max_tokens": int(max_tokens + think), "temperature": temperature,
                "chat_template_kwargs": {"enable_thinking": think > 0}}
        if temperature > 0:
            body["top_p"] = 0.95
        if stop:
            body["stop"] = stop
        payload = json.dumps(body).encode()
        t0 = time.time()
        for attempt in (0, 1):
            conn = getattr(self.local, "conn", None)
            try:
                if conn is None:
                    conn = self.local.conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
                conn.timeout = timeout
                if conn.sock is not None:
                    conn.sock.settimeout(timeout)
                conn.request("POST", "/v1/chat/completions", payload, {"Content-Type": "application/json"})
                r = conn.getresponse()
                data = r.read()
                if r.status != 200:
                    raise LLMError(f"HTTP {r.status}: {data[:200]!r}")
                d = json.loads(data)
                break
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
                self.local.conn = None                  # an idle keep-alive connection was closed: once more
                if attempt:
                    self.stats["errors"] += 1
                    raise
            except Exception:
                self.local.conn = None
                self.stats["errors"] += 1
                raise
        msg = d["choices"][0]["message"]
        text, thought = msg.get("content") or "", msg.get("reasoning_content") or msg.get("reasoning") or ""
        m = re.search(r"(?s)<think>(.*?)</think>", text)
        if m:
            thought, text = thought or m.group(1), text.replace(m.group(0), "")
        self.stats["calls"] += 1
        self.stats["seconds"] += time.time() - t0
        self.stats["out_tokens"] += int((d.get("usage") or {}).get("completion_tokens") or 0)
        return text.strip(), thought.strip()


class MockBackend:
    """Canned but valid replies with realistic delays: exercises every code path without a model."""

    def __init__(self, delays=None):
        self.delays = {"actor": 0.35, "coach": 1.5, "coder": 2.0, "turn": 0.8, **(delays or {})}
        self.n = 0
        self.stats = {"calls": 0, "errors": 0, "seconds": 0.0, "out_tokens": 0}

    def ready(self):
        return True

    def wait(self, seconds):
        return True

    def chat(self, system, messages, max_tokens, think=0, temperature=0.0, stop=None, timeout=60.0, kind=""):
        time.sleep(self.delays.get(kind, 0.3))
        self.stats["calls"] += 1
        self.n += 1
        text = json.dumps(messages[-1]["content"])
        low = text.lower()
        wasd = "wasd" in low and "arrow" not in low
        k = dict(left="a", right="d", up="w", down="s") if wasd else \
            dict(left="ArrowLeft", right="ArrowRight", up="ArrowUp", down="ArrowDown")
        if kind in ("actor", "turn"):
            return ["hold %s 300; hold %s" % (k["right"], k["up"]), "hold %s 300; tap Space" % k["left"],
                    "click 500 500", "hold %s 200" % k["down"]][self.n % 4], ""
        colours = [tuple(int(v) for v in m) for m in re.findall(r"rgb\((\d+), (\d+), (\d+)\)\) v=", text)]
        roles = [{"role": r, "rgb": c, "tol": 30} for r, c in zip(("bad", "good", "bad"), colours)]
        if kind == "coach":
            spec = {"mode": "skill", "skills": [{"name": "avoid_collect", "params": {}}, {"name": "arena"}], "move": "dirs4", "keys": {**k, "fire": "Space"}, "fire": "none", "aim": False,
                    "roles": roles, "start": "tap Space", "restart": "tap Space", "score": None, "score_box": None,
                    "ended": False}
            return "NOTES: mock notes\nACT: tap Space\n```json\n" + json.dumps(spec) + "\n```", ""
        return ("```python\ndef control(s):\n    if s.me is None:\n        return 'hold %s 200' if int(s.t) %% 2 else 'hold %s 200'\n"
                "    dx, dy = s.plan(s.good, s.bad, 'dirs4')\n    k = s.keys(dx, dy)\n"
                "    return 'hold ' + k if k else 'release'\n```" % (k["left"], k["right"])), ""


class SpecBackend(MockBackend):
    """A coach that always returns one given JSON spec (file), to test skills with correct roles."""

    def __init__(self, path: str):
        super().__init__()
        with open(path, encoding="utf-8") as f:
            self.spec = f.read()

    def chat(self, system, messages, max_tokens, think=0, temperature=0.0, stop=None, timeout=60.0, kind=""):
        if kind == "coach":
            time.sleep(self.delays["coach"])
            self.stats["calls"] += 1
            return "NOTES: given spec\nACT: wait 50\n```json\n" + self.spec + "\n```", ""
        return super().chat(system, messages, max_tokens, think, temperature, stop, timeout, kind)


class Recorder:
    """Wraps a backend and stores its calls in the samples.jsonl layout of train/sft_vlm.py."""

    def __init__(self, inner, folder: str):
        import os
        self.inner, self.folder, self.lock, self.n = inner, folder, threading.Lock(), 0
        self.game, self.clock = "", 0.0                 # set by the agent
        os.makedirs(os.path.join(folder, "images"), exist_ok=True)

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def chat(self, system, messages, max_tokens, think=0, temperature=0.0, stop=None, timeout=60.0, kind=""):
        t = self.clock
        out, thought = self.inner.chat(system, messages, max_tokens, think, temperature, stop, timeout, kind)
        with self.lock:
            self.n += 1
            stem, imgs, text = f"{int(time.time())}_{self.n:06d}", [], []
            for p in messages[-1]["content"]:
                if p["type"] == "text":
                    text.append(p["text"])
                    continue
                imgs.append(f"images/{stem}_{len(imgs)}.jpg")
                with open(f"{self.folder}/{imgs[-1]}", "wb") as f:
                    f.write(base64.b64decode(p["image_url"]["url"].split(",", 1)[1]))
            with open(f"{self.folder}/samples.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": kind, "family": self.game, "t": t, "images": imgs, "system": system,
                                    "user": "\n".join(text), "assistant": out, "thought": thought}) + "\n")
        return out, thought


def make_backend(cfg):
    b = _make_backend(cfg)
    return Recorder(b, cfg.record_dir) if b is not None and cfg.record_dir else b


def _make_backend(cfg):
    if cfg.llm.startswith("spec:"):
        return SpecBackend(cfg.llm[5:])
    if cfg.llm == "mock":
        return MockBackend()
    if cfg.llm == "none":
        return None
    return OpenAIBackend(cfg.llm_url, cfg.llm_model)
