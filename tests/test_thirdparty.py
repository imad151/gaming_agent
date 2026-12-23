"""Third-party connector: action compilation, game detection, registry, harness build."""
import json
import zipfile
from pathlib import Path

import pytest

from ggalab.native.programs import FRAME_S, HeldState, compile_action
from ggalab.thirdparty import registry


# --------------------------------------------------------------------------- programs

def ops(prog):
    return [(e.t, e.op, e.arg) for e in prog.events]


def test_skip_is_none():
    assert compile_action("skip", {}, HeldState()) is None


def test_click_and_press():
    assert ops(compile_action("click", {"x": 3, "y": 4}, HeldState())) == [
        (0, "move", (3, 4)), (0, "btn_down", "left"), (FRAME_S, "btn_up", "left")]
    p = compile_action("press_key", {"key": "Space", "hold_ms": 300}, HeldState())
    assert ops(p) == [(0, "key_down", "Space"), (0.3, "key_up", "Space")]
    assert p.releases == {("key", "Space")}


def test_sequence_is_complete_state():
    held = HeldState(keys={"a", "ArrowLeft"})
    p = compile_action("sequence", {"steps": [
        {"keys": ["ArrowLeft", "ArrowUp"], "duration_ms": 200},
        {"x": 10, "y": 20, "duration_frames": 2},
    ]}, held)
    assert ops(p) == [(0, "key_up", "a"), (0, "key_down", "ArrowUp"),
                      (0.2, "key_up", "ArrowLeft"), (0.2, "key_up", "ArrowUp"), (0.2, "move", (10, 20))]
    assert p.end_t == pytest.approx(0.3)


def test_drag_moves_then_releases():
    p = compile_action("drag", {"x": 0, "y": 0, "x2": 100, "y2": 0, "hold_ms": 100}, HeldState())
    e = ops(p)
    assert e[0] == (0, "move", (0, 0)) and e[1] == (0, "btn_down", "left")
    assert e[-1][1] == "btn_up" and e[-2] == (pytest.approx(e[-1][0] - FRAME_S), "move", (100, 0))


# --------------------------------------------------------------------------- detection / registry

def _browser(dir_: Path) -> Path:
    (dir_ / "build").mkdir(parents=True)
    (dir_ / "build" / "index.html").write_text("<html></html>")
    (dir_ / "build" / "game.js").write_text("")
    return dir_


def test_detect_browser(tmp_path):
    d = registry.detect(_browser(tmp_path / "g"))
    assert d["kind"] == "browser" and d["entry"] == "build/index.html"


def test_detect_native(tmp_path):
    g = tmp_path / "g"
    (g / "Game_Data").mkdir(parents=True)
    (g / "Game.exe").write_bytes(b"MZ")
    (g / "UnityCrashHandler64.exe").write_bytes(b"MZ")
    (g / "Game.x86_64").write_bytes(b"\x7fELF....")
    d = registry.detect(g)
    assert d["kind"] == "native" and d["engine"] == "unity"
    assert d["exec"] == {"windows": "Game.exe", "linux": "Game.x86_64"}


def test_add_game_from_zip(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "TP_DIR", tmp_path / "tp")
    monkeypatch.setattr(registry, "GAMES_DIR", tmp_path / "tp" / "games")
    monkeypatch.setattr(registry, "REGISTRY", tmp_path / "tp" / "games.json")
    src = _browser(tmp_path / "src" / "mygame")
    z = tmp_path / "mygame.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for f in src.rglob("*"):
            zf.write(f, f.relative_to(src.parent))            # single top folder: gets hoisted
    g, _ = registry.add_game(z, "my_game", description="d", controls="c", scoring={"reference": 5})
    assert (g.folder / "build" / "index.html").exists()
    row = json.loads(registry.REGISTRY.read_text())["games"]["my_game"]
    assert row["kind"] == "browser" and row["score"]["source"] == "js"
    assert registry.load_registry()["my_game"].scoring == {"reference": 5}
    with pytest.raises(FileExistsError):
        registry.add_game(z, "my_game")


# --------------------------------------------------------------------------- harness

@pytest.mark.skipif(not (registry.ROOT / "data/raw/competition/gga/protocol.py").exists(),
                    reason="competition data not downloaded")
def test_harness_build_selects_games():
    from ggalab.thirdparty import harness
    out = harness.build("pytest", select=["off_line"])
    try:
        games = json.loads((out / "games.json").read_text())["games"]
        assert games["off_line"]["split"] == "selected"
        assert "_ggalab_patch" in (out / "gga" / "browser.py").read_text()
        assert (out / "assets" / "Racing").exists()
    finally:
        import shutil
        shutil.rmtree(out, ignore_errors=True)
