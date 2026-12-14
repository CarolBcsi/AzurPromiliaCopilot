"""PL10105 at 229 degrees. Verify the bright leaves and both green tips, even under blue markers."""
import math
import time
from dataclasses import dataclass

import cv2
import numpy as np

from module.base.lang import game_lang

_COLUMN = (161.336, -475.379)
_HIGH = (555, 95, 686, 245)
_SIDE = (742, 328, 847, 438)
_LEAVES = (548, 373, 732, 493)


@dataclass(frozen=True)
class BrightSpread:
    """Two complete views from the original 12/19 stack, without retaining whole frames."""

    position: tuple
    camera: float
    tips: tuple
    stamp: float


def _leaves(image, spread):
    x0, y0, x1, y1 = _LEAVES
    r, g, b = cv2.split(image[y0:y1, x0:x1].astype(np.int16))
    mask = (g > 136) & (g-r > 27) & (g-b > 64) & (r-b > 25) & (r > 77)
    _, labels, stats, centres = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    large = np.flatnonzero(stats[1:, 4] > 1200) + 1
    if len(large) != 1:
        return False
    i = large[0]
    x, y, w, h, area = stats[i].tolist()
    cx, cy = centres[i]
    light = g[labels == i]
    if not (93 <= cx <= 106 and 45 <= cy <= 57 and 9. <= light.std() <= 16.):
        return False
    other = mask.sum() - area
    darkness = np.mean(image[495:532, 585:695].max(axis=2) < 53)
    bright = np.mean(light > 170)
    top, shoulder, stem, base = np.array_split(labels[y:y+h, x:x+w] == i, 4)
    lean = np.nonzero(base)[1].mean() - np.nonzero(top)[1].mean()
    if not spread:
        return (darkness >= .96 and other <= 36 and 48 <= x <= 66 and 17 <= y <= 28
                and 72 <= w <= 87 and 53 <= h <= 62 and 1570 <= area <= 1910
                and .32 <= area/(w*h) <= .43 and .60 <= bright <= .81 and 17. <= lean <= 32.
                and 275 <= top.sum() <= 425 and 600 <= shoulder.sum() <= 774
                and 295 <= stem.sum() <= 490 and 255 <= base.sum() <= 365)
    if other > 145:
        # 19:41:02.970: one detached patch in the lower right. Never
        # merge it into the spread crown or accept a second body.
        extra = [row for j, row in enumerate(stats[1:].tolist(), 1) if j != i and row[4] > 80]
        if len(extra) != 1:
            return False
        u, v, ew, eh, n = extra[0]
        if not (124 <= u <= 136 and 67 <= v <= 78 and 31 <= ew <= 44 and 37 <= eh <= 48
                and 490 <= n <= 755 and other <= n+95 and darkness >= .85):
            return False
    elif darkness < .95:
        return False
    return (39 <= x <= 54 and 27 <= y <= 37 and 96 <= w <= 110 and 38 <= h <= 47
            and 2200 <= area <= 2800 and .52 <= area/(w*h) <= .65
            and .77 <= bright <= .94 and -3. <= lean <= 12.
            and 362 <= top.sum() <= 535 and 645 <= shoulder.sum() <= 915
            and 640 <= stem.sum() <= 953 and 395 <= base.sum() <= 640)


def _tip(image, high):
    x0, y0, x1, y1 = _HIGH if high else _SIDE
    r, g, b = cv2.split(image[y0:y1, x0:x1].astype(np.int16))
    green = (g > 115) & (g-b >= 36) & (g-r >= 21) & (r > 41)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(green.astype(np.uint8))
    parts = np.flatnonzero(stats[1:, 4] > 24) + 1
    if not 1 <= len(parts) <= 3:
        return None
    mask = np.isin(labels, parts)
    ys, xs = np.nonzero(mask)
    # Only the tip below the disc is stable as the distance label
    # partially covers the seed. Never infer a tip from the label.
    x = x0 + float(np.median(xs[ys >= np.percentile(ys, 72)]))
    y = y0 + float(np.percentile(ys, 97))
    w, h, n = np.ptp(xs), np.ptp(ys), len(ys)
    white = np.count_nonzero((g > 220) & (b > 220) & (r > 180))
    blue = (b > 163) & (b-r >= 67) & (b-g >= 15)
    if not ((603 <= x <= 623 if high else 786 <= x <= 804) and 42 <= (g[mask]-b[mask]).mean() <= 99):
        return None
    covered = blue.sum() > 25
    if covered:
        v, u = np.nonzero(blue)
        dx, dy = x0 + np.median(u) - x, y - y0 - np.median(v)
        if high:
            if not (210 <= len(v) <= 730 and 130 <= white <= 840 and 32 <= np.ptp(u) <= 44
                    and 26 <= np.ptp(v) <= 42 and abs(dx) <= 17 and 40. <= dy <= 56.
                    and 120 <= n <= 254 and 10 <= w <= 35 and 12 <= h <= 42):
                return None
        elif not (180 <= len(v) <= 365 and 95 <= white <= 435 and 21 <= np.ptp(u) <= 35
                  and 20 <= np.ptp(v) <= 34 and abs(dx) <= 7 and 20. <= dy <= 33.
                  and 30 <= n <= 97 and 4 <= w <= 14 and 6 <= h <= 13):
            return None
        if len(parts) > 2 or max(stats[parts, 4]) < .79*n or g[mask].max() < 190:
            return None
    elif white > 25:
        return None
    elif high:
        if not (385 <= n <= 620 and 16 <= w <= 54 and 44 <= h <= 57 and (g[mask] > 190).sum() > 165):
            return None
    elif not (124 <= n <= 229 and 9 <= w <= 24 and 26 <= h <= 37 and (g[mask] > 190).sum() > 43):
        return None
    return x, y, covered


def _view(image, spread):
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or not _leaves(image, spread)):
        return None
    high, side = _tip(image, True), _tip(image, False)
    if not high or not side or high[2] != side[2] or not 174 <= side[0]-high[0] <= 193:
        return None
    if spread:
        if high[2] or not (196 <= high[1] <= 226 and 402 <= side[1] <= 425):
            return None
    elif not (168 <= high[1] <= 183 and 384 <= side[1] <= 399):
        return None
    return high[:2], side[:2]


def _pair(first, second, before, after, spread):
    if game_lang() != 'cn' or not all(
            getattr(f, 'plane', None) == 100000 and f.local and f.position is not None
            and math.dist(f.position, _COLUMN) <= .34 and f.camera is not None
            and 226.5 <= f.camera <= 231.5 and f.similarity >= .88 and f.inlier >= .58
            for f in (first, second)):
        return None
    if math.dist(first.position, second.position) > .16 or abs(first.camera - second.camera) > 1.5:
        return None
    a, b = _view(before, spread), _view(after, spread)
    if not a or not b:
        return None
    for (x0, y0, x1, y1), minimum in ((_LEAVES, 300), (_HIGH, 95), (_SIDE, 60)):
        change = cv2.absdiff(before[y0:y1, x0:x1], after[y0:y1, x0:x1])
        if np.count_nonzero(change.max(axis=2) > 20) < minimum:
            return None
    if any(abs(x-u) > (7 if spread else 10) or abs(y-v) > (20 if spread else 6)
           for (x, y), (u, v) in zip(a, b)):
        return None
    return a, b


def bright_view(first, second, before, after):
    tips = _pair(first, second, before, after, True)
    return BrightSpread(second.position, second.camera, tips, time.perf_counter()) if tips else None


def bright_landing(spread, first, second, before, after):
    if not 2. <= time.perf_counter() - spread.stamp <= 6.8:
        return False
    folds = _pair(first, second, before, after, False)
    if not folds or not all(math.dist(f.position, spread.position) <= .18
                            and abs(f.camera-spread.camera) <= 1.6 for f in (first, second)):
        return False
    # 19:41:02–06: the near tip rose 26–46 px as the side tip
    # rose 15–29 px. Check perspective in all four pairings.
    for a in spread.tips:
        for b in folds:
            (x, y), (u, v) = [(p[0]-q[0], p[1]-q[1]) for p, q in zip(a, b)]
            if not (abs(x) <= 11 and abs(u) <= 9 and abs(x-u) <= 9
                    and 18 <= y <= 54 and 10 <= v <= 35 and abs(y-1.7*v) <= 10):
                return False
    return True
