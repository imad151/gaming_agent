"""Labels must sit on the pixels they describe: a shifted box trains without any error and teaches nonsense."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("playwright")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "train"))
from procarcade.env import VecProcArcade, browsers_path  # noqa: E402

if browsers_path() is None:
    pytest.skip("no Chromium", allow_module_level=True)

from gen_perception_data import boxes_of  # noqa: E402
from make_vlm_data import role_colors  # noqa: E402

from apex.nets import P_CLASSES  # noqa: E402

GAMES = [(f, s) for f in ("dodge", "shooter", "snake", "platformer") for s in (3, 4, 5)]


@pytest.fixture(scope="module")
def frames():
    with VecProcArcade(len(GAMES), pages=2, size=(960, 600)) as vec:
        obs, infos = vec.reset(GAMES)
        for _ in range(40):
            obs, infos = vec.step("oracle")
        yield [(o.copy(), i) for o, i in zip(obs, infos)]


def contrast(img, x, y, w, h):
    """How much the inside of a box differs from the ring around it."""
    H, W = img.shape[:2]
    x0, x1, y0, y1 = (x - w / 2) * W / 1000, (x + w / 2) * W / 1000, (y - h / 2) * H / 1000, (y + h / 2) * H / 1000
    a = img[max(0, int(y0)):int(y1) + 1, max(0, int(x0)):int(x1) + 1].reshape(-1, 3).astype(float)
    m = 0.6
    b = img[max(0, int(y0 - m * (y1 - y0))):int(y1 + m * (y1 - y0)) + 1, max(0, int(x0 - m * (x1 - x0))):int(x1 + m * (x1 - x0)) + 1].reshape(-1, 3)
    return float(np.abs(a - np.median(b, axis=0)).max(1).mean()) if len(a) else 0.0


def test_boxes_lie_on_their_objects(frames):
    right = wrong = 0
    for img, info in frames:
        for c, x, y, w, h in boxes_of(info):
            if P_CLASSES[int(c)] in ("player", "enemy", "pickup") and 60 < x < 940 and 100 < y < 900 and max(w, h) < 150:
                best = max(contrast(img, x + dx * w, y + dy * h, w, h) for dx, dy in ((-.5, -.5), (.5, .5), (-.5, .5), (.5, -.5)))
                right, wrong = right + (contrast(img, x, y, w, h) > best), wrong + (contrast(img, x, y, w, h) <= best)
    assert right + wrong >= 20 and right > 0.8 * (right + wrong), (right, wrong)


def test_role_colours_come_from_the_object_not_the_background():
    good = bad = 0
    with VecProcArcade(16, pages=2, size=(960, 600)) as vec:              # many looks: hollow outlines, stripes, sprites
        vec.reset([(f, s) for f in ("dodge", "shooter") for s in range(8)])
        for _ in range(40):
            obs, infos = vec.step("oracle")
        for img, info in zip(obs, infos):
            if info["state"] != "playing":
                continue
            small = img[::4, ::4].reshape(-1, 3).astype(int)
            for role, name, rgb, lo, hi in role_colors(img, info["objects"], *info["viewport"], (0, 0, 1, 1)):
                if name in ("player", "enemy", "pickup"):
                    share = (np.abs(small - np.array(rgb)).max(1) < 16).mean()      # a sprite's colour covers little of the screen
                    good, bad = good + (share < 0.08), bad + (share >= 0.08)
    assert good >= 15 and good > 0.9 * (good + bad), (good, bad)
