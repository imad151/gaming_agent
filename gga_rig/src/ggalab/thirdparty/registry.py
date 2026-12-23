"""Registry of our own / third-party games: third_party/games.json + third_party/games/<id>/.

Two kinds:
  browser  a folder with an HTML entry (plain HTML5/JS, Unity WebGL, Godot Web, GameMaker
           HTML5, Ebitengine WASM...). Played by the OFFICIAL harness, exactly like the
           competition games (lockstep clock, same actions, same recording).
  native   a desktop build with a main executable (Unity/Godot/... for Linux or Windows).
           Played by ggalab.native: same Observation/Action contract, but wall-clock timing
           (the game cannot be paused or stepped), so it is close to, not identical to, Kaggle.

Entry fields (games.json -> "games" -> <id>):
  title, genre, description, controls   the brief the agent receives (obs.info)
  kind          "browser" | "native"
  entry         browser: HTML path relative to the game folder
  exec          native: executable path relative to the game folder (per platform, see below)
  args          native: extra command-line arguments (list)
  viewport      [width, height]
  minutes       episode length (default 10, like the competition)
  scoring       {"metric", "direction": "maximize"|"minimize", "reference", "floor"}: same rule
                as the competition, score = clamp((value - floor) / (reference - floor), 0, 1)
  score         where the raw value comes from:
                  {"source": "js", "expr": "<JS expression>", "state_expr": "<JS, optional>",
                   "inject_into": "<file relative to game folder, default the entry>"}
                  {"source": "stdout", "regex": "GGA_SCORE[=:]\\s*(-?[0-9.]+)"}   (native)
                  {"source": "file", "path": "<file the game writes>"}            (native)
                  {"source": "none"}
                Convention for games we write ourselves: browser games set window.__ggaScore
                (and optionally window.__ggaState = 'menu'|'playing'|'terminal'); native games
                print "GGA_SCORE=<value>" lines to stdout.
  license, source_url, notes            provenance (needed if we train on it; see README)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

from ggalab.envs import ROOT

TP_DIR = ROOT / "third_party"
GAMES_DIR = TP_DIR / "games"
REGISTRY = TP_DIR / "games.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{1,47}$")
DEFAULT_STDOUT_RE = r"GGA_SCORE[=:]\s*(-?\d+(?:\.\d+)?)"
DEFAULT_JS_EXPR = "globalThis.__ggaScore"


@dataclass
class TPGame:
    id: str
    title: str
    kind: str                              # browser | native
    description: str = ""
    controls: str = ""
    genre: str = "ThirdParty"
    entry: Optional[str] = None            # browser
    exec: Optional[dict[str, str]] = None  # native: {"linux": "...", "windows": "..."}
    args: list[str] = field(default_factory=list)
    viewport: list[int] = field(default_factory=lambda: [1280, 720])
    minutes: float = 10
    scoring: Optional[dict[str, Any]] = None
    score: dict[str, Any] = field(default_factory=lambda: {"source": "none"})
    license: str = ""
    source_url: str = ""
    notes: str = ""
    split: str = "train"                   # train | dev | holdout (see docs/GAMES.md)
    tags: list[str] = field(default_factory=list)

    @property
    def folder(self) -> Path:
        return GAMES_DIR / self.id

    def executable(self, platform: str | None = None) -> Path:
        platform = platform or ("windows" if sys.platform == "win32" else "linux")
        rel = (self.exec or {}).get(platform)
        if not rel:
            raise RuntimeError(f"{self.id}: no executable for {platform} (have: {list((self.exec or {}))})")
        return self.folder / rel


def _fragment_rows() -> dict[str, dict[str, Any]]:
    """Rows of third_party/registry.d/*.json (same {"games": {...}} layout as games.json)."""
    rows: dict[str, dict[str, Any]] = {}
    for p in sorted((TP_DIR / "registry.d").glob("*.json")):
        rows.update(json.loads(p.read_text(encoding="utf-8")).get("games", {}))
    return rows


def load_registry() -> dict[str, TPGame]:
    """games.json + registry.d/*.json (games.json wins); unknown fields are ignored."""
    rows = _fragment_rows()
    if REGISTRY.exists():
        rows.update(json.loads(REGISTRY.read_text(encoding="utf-8")).get("games", {}))
    known = set(TPGame.__dataclass_fields__)
    return {gid: TPGame(id=gid, **{k: v for k, v in row.items() if k in known and k != "id"})
            for gid, row in rows.items()}


def save_registry(games: dict[str, TPGame]) -> None:
    TP_DIR.mkdir(parents=True, exist_ok=True)
    rows = {}
    fragments = _fragment_rows()               # those games stay in their own file
    games = {k: g for k, g in games.items() if k not in fragments}
    for g in sorted(games.values(), key=lambda g: g.id):
        row = asdict(g)
        row.pop("id")
        rows[g.id] = {k: v for k, v in row.items() if v not in (None, "", [])}
    REGISTRY.write_text(json.dumps({"comment": "Our own / third-party games. Edit freely; see "
                                    "src/ggalab/thirdparty/registry.py for the fields.",
                                    "games": rows}, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- detection

NATIVE_SKIP = re.compile(r"(?i)(unitycrashhandler|crashpad|uninstall|setup|vc_redist|dxsetup|unins\d*)")


def _is_elf(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def _is_script(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def detect(folder: Path) -> dict[str, Any]:
    """Guess kind / entry / executables / engine for an unpacked game folder."""
    files = [p for p in folder.rglob("*") if p.is_file()]
    rel = lambda p: p.relative_to(folder).as_posix()
    depth = lambda p: len(p.relative_to(folder).parts)
    engine = "unknown"
    names = {p.name.lower() for p in files}
    if any(n.endswith((".unityweb", ".framework.js", ".framework.js.br", ".framework.js.gz")) for n in names) \
            or any(n.endswith("unityplayer.dll") or n == "unityplayer.so" for n in names) \
            or any(p.name.endswith("_Data") for p in folder.rglob("*_Data")):
        engine = "unity"
    elif any(n.endswith(".pck") for n in names):
        engine = "godot"
    out: dict[str, Any] = {"engine": engine, "warnings": []}

    exes_win = sorted((p for p in files if p.suffix.lower() == ".exe" and not NATIVE_SKIP.search(p.name)), key=depth)
    exes_linux = sorted((p for p in files if (p.suffix.lower() in (".x86_64", ".x86", ".arm64", "")
                                              and _is_elf(p)) or p.suffix.lower() in (".x86_64", ".x86")
                         or (p.suffix.lower() == ".sh" and _is_script(p))), key=depth)
    htmls = sorted((p for p in files if p.name.lower() == "index.html"), key=depth) or \
            sorted((p for p in files if p.suffix.lower() == ".html"), key=depth)

    if htmls and not (exes_win or exes_linux):
        out["kind"], out["entry"] = "browser", rel(htmls[0])
    elif exes_win or exes_linux:
        out["kind"] = "native"
        out["exec"] = {}
        if exes_linux:
            out["exec"]["linux"] = rel(exes_linux[0])
        if exes_win:
            out["exec"]["windows"] = rel(exes_win[0])
    else:
        raise ValueError(f"no index.html / .html and no executable found in {folder}")
    if htmls:
        out.setdefault("entry", rel(htmls[0]))     # also lets --kind browser override a guess

    if out["kind"] == "browser":
        if any(n.endswith((".br", ".gz")) for n in names) and engine == "unity":
            out["warnings"].append("Unity WebGL build is compressed (.br/.gz): served with Content-Encoding "
                                   "by our harness patch; if it fails, rebuild with Compression=Disabled or "
                                   "'Decompression Fallback' on.")
        if engine == "godot":
            out["warnings"].append("Godot Web export: prefer Thread Support OFF. Threaded builds need "
                                   "cross-origin isolation, which our harness patch adds for third-party games.")
    return out


# --------------------------------------------------------------------------- add

def _unpack(src: Path, dest: Path) -> None:
    if src.is_dir():
        shutil.copytree(src, dest)
    elif zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            for m in z.infolist():                       # refuse path traversal
                target = (dest / m.filename).resolve()
                if not str(target).startswith(str(dest.resolve())):
                    raise ValueError(f"unsafe path in zip: {m.filename}")
            z.extractall(dest)
            for m in z.infolist():                       # keep unix exec bits
                mode = (m.external_attr >> 16) & 0o777
                if mode:
                    os.chmod(dest / m.filename, mode)
    else:
        raise ValueError(f"{src} is neither a folder nor a zip file")
    # a zip with a single top folder: hoist it
    kids = [p for p in dest.iterdir() if not p.name.startswith("__MACOSX")]
    if len(kids) == 1 and kids[0].is_dir():
        inner = kids[0]
        tmp = dest.with_name(dest.name + ".hoist")
        inner.rename(tmp)
        shutil.rmtree(dest)
        tmp.rename(dest)


def add_game(src: Path, game_id: str, title: str = "", description: str = "", controls: str = "",
             overwrite: bool = False, **fields: Any) -> tuple[TPGame, dict[str, Any]]:
    if not ID_RE.match(game_id):
        raise ValueError("id must be lowercase letters, digits and _, 2-48 chars, e.g. my_platformer")
    games = load_registry()
    dest = GAMES_DIR / game_id
    if game_id in games or dest.exists():
        if not overwrite:
            raise FileExistsError(f"{game_id} already exists (use --overwrite)")
        shutil.rmtree(dest, ignore_errors=True)
    GAMES_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=GAMES_DIR) as tmp:
        stage = Path(tmp) / "g"
        _unpack(Path(src), stage)
        found = detect(stage)
        stage.rename(dest)
    for rel in (found.get("exec") or {}).values():          # executables must be executable
        p = dest / rel
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    kind = fields.pop("kind", None) or found["kind"]
    score = fields.pop("score", None) or (
        {"source": "js", "expr": DEFAULT_JS_EXPR} if kind == "browser" else
        {"source": "stdout", "regex": DEFAULT_STDOUT_RE})
    g = TPGame(id=game_id, title=title or game_id.replace("_", " ").title(), kind=kind,
               description=description, controls=controls,
               entry=fields.pop("entry", None) or found.get("entry"),
               exec=fields.pop("exec", None) or found.get("exec"), score=score,
               notes=fields.pop("notes", "") or f"engine: {found['engine']}", **fields)
    games[game_id] = g
    save_registry(games)
    return g, found
