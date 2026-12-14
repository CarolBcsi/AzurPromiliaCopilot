"""Verify the chime at the player's feet and the next unplayed flower together on PL10114."""
import math
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Chime:
    bloom: tuple
    next_plant: tuple
    notes: tuple

    def follows(self, previous):
        if (math.dist(self.bloom, previous.bloom) > 18.
                or math.dist(self.next_plant, previous.next_plant) > 8.):
            return False
        # A second encoding of the same view cannot prove that the notes rose.
        return any(all(math.dist(p, q) >= 8. for q in previous.notes) for p in self.notes)


def _components(mask):
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    for x, y, w, h, area in stats[1:].tolist():
        yield x + w // 2, y + h // 2, w, h, area


def played_and_next(image, expected_x):
    """Return one nearby glowing bloom with notes and a separate flower at the projected bearing."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or not 360 <= expected_x <= 920:
        return None
    r, g, b = cv2.split(image[142:470, 240:1020].astype(np.int16))
    leaf = (g - r >= 46) & (b - r >= 11) & (g - b >= 23) & (g >= 92) & (b < 149)
    bud = (b - g >= 8) & (b - r >= 5) & (abs(r - g) < 26) & (r > 135) & (b > 152)
    glow = (b - r >= 60) & (b - g >= 37) & (g >= 122) & (b >= 185)
    music = (b - r >= 19) & (b - g >= 22) & (b >= 216) & (r >= 133) & (g >= 139)
    notes = [(x, y) for x, y, w, h, area in _components(music)
             if 5 <= w <= 27 and 6 <= h <= 35 and 18 <= area <= 380]
    if len(notes) < 2:
        return None
    foliage = cv2.morphologyEx(leaf.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    active, plants = [], []
    for x, y, w, h, area in _components(foliage):
        if not (13 <= w <= 86 and 19 <= h <= 110 and area >= 165 and area >= .25 * w * h):
            continue
        u, v = x + 240, y + 142
        if not 360 <= u <= 955:
            continue
        head = np.s_[max(0, y-h//2-20):y, x-w//2-24:x+w//2+24]
        around = np.s_[max(0, y-h//2-50):y+10, x-w//2-32:x+w//2+32]
        buds = np.count_nonzero(bud[head])
        light = np.count_nonzero(glow[around])
        if (500 <= u <= 780 and 375 <= v <= 454 and w >= 28 and h >= 35 and area >= 560
                and buds >= 170 and light >= 300 and np.count_nonzero(music[around]) >= 260):
            rising = [(i, j) for i, j in notes if abs(i - x) <= 110 and y - 158 <= j <= y - 64]
            if len(rising) >= 2:
                active.append(((u, v), rising))
        elif (abs(u - expected_x) <= 48 and 188 <= v <= 356 and w <= 52 and h <= 66
              and buds >= 14 and light <= 170):
            plants.append((u, v))
    if not active or len(plants) != 1:
        return None
    # One plant can have two disconnected leaves. Reject a second source of music.
    if any(math.dist(a[0], b[0]) > 66. for a in active for b in active):
        return None
    centre = tuple(sum(p[0][i] for p in active) / len(active) for i in range(2))
    return Chime(centre, plants[0], tuple(sorted({p for _, group in active for p in group})))
