"""Fixed-layout 1280x720 RGB HUD recognition. Does not use the device."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image


_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "map_round_trip"
_THRESHOLD = 0.80
_TITLE_THRESHOLD = 0.90
_MARGIN = 0.10
_DRIFT = 2

# Center of the registered-user start label; lifecycle owns confirmation and input.
TITLE_START_XY = (640, 556)


@lru_cache(maxsize=1)
def _anchors():
    result = {}
    for name, spec in json.loads((_ASSETS / "anchors.json").read_text()).items():
        x, y, w, h = spec["xywh"]
        with Image.open(_ASSETS / (name + ".png")) as im:
            mask = np.asarray(im)
        if mask.shape != (h, w):
            raise ValueError(f"Invalid anchor size: {name}")
        edges = []
        for bit, (dy, dx) in enumerate(((-2, 0), (2, 0), (0, -2), (0, 2))):
            iy, ix = np.nonzero(mask & (1 << bit))
            edges.append((iy, ix, iy + dy, ix + dx))
        pairs = np.concatenate(edges, axis=1)
        if pairs.shape[1] < 40:
            raise ValueError(f"Insufficient HUD edges: {name}")
        result[name] = (x, y, w, h, pairs, spec["ink"] * 0.60)
    return result


def _score(rgb, anchor):
    x, y, w, h, (iy, ix, oy, ox), ink_floor = anchor
    d = _DRIFT
    region = rgb[y-d:y+h+d, x-d:x+w+d].astype(np.int16)
    lum = (region[:, :, 0] + 2 * region[:, :, 1] + region[:, :, 2]) // 4
    best = 0.0
    # Only sample opposing sides of known glyph contours. An arbitrary
    # background, even inside a transparent button, need not match the crop.
    for sy in range(2 * d + 1):
        for sx in range(2 * d + 1):
            ink = lum[iy + sy, ix + sx]
            diff = ink - lum[oy + sy, ox + sx]
            # Contrast alone still matches the old HUD behind a dim veil.
            support = np.clip(diff - 2, 0, 24) * (ink >= ink_floor)
            score = float(support.mean()) / 24
            best = max(best, score)
    return best


def classify(rgb):
    """Return page, conservative match confidence, and JSON-native diagnostics.

    Confidence is support from matching icon edges, not a calibrated probability.
    Unknown pages never authorize an action, including malformed screenshots.
    """
    if not isinstance(rgb, np.ndarray) or rgb.shape != (720, 1280, 3) or rgb.dtype != np.uint8:
        return {"page": "unknown", "confidence": 0.0, "reason": "invalid_rgb",
                "anchors": {}, "scores": {}}
    a = {name: _score(rgb, anchor) for name, anchor in _anchors().items()}
    # Three of four world glyphs implies evidence both beside the minimap and
    # on the right. No terrain, tracked quest, character or time of day is used.
    world = sorted((a["world_menu"], a["world_book"], a["world_bag"], a["world_switch"]))
    scores = {
        "world": world[1],
        "map": min(a["map_title"], a["map_filter"], a["map_close"]),
        "main_menu": min(a["menu_settings"], a["menu_gift"]),
        "settings": min(a["settings_title"], a["close"]),
        # Logo contrast can disappear on a bright animated background. Never
        # substitute a logo or toolbar match for the actual start label.
        "title": min(a["title_start"], a["title_age"], max(a["title_logo"], a["title_tool"])),
    }
    top, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[top] < (_TITLE_THRESHOLD if top == "title" else _THRESHOLD):
        page, reason = "unknown", "weak_anchors"
    elif scores[top] - scores[second] < _MARGIN or scores[second] >= _THRESHOLD:
        page, reason = "unknown", "conflicting_anchors"
    else:
        page, reason = top, "matched"
    return {"page": page, "confidence": round(scores.get(page, 0.0), 4), "reason": reason,
            "anchors": {k: round(v, 4) for k, v in a.items()},
            "scores": {k: round(v, 4) for k, v in scores.items()}}
