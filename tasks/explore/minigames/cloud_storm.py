"""PL20403 third rail. Check the unmarked horn between a larger left star and a smaller right star."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang


def _stars(image):
    r, g, b = cv2.split(image[215:350, 190:760])
    mask = ((r > 220) & (g > 145) & (g < 216) & (b > 54) & (b < 154)
            & (cv2.subtract(r, g) > 30) & (cv2.subtract(g, b) > 42))
    for x, y, w, h, area in cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:].tolist():
        if 9 <= w <= 27 and 9 <= h <= 26 and abs(h - w) <= 4 and .48 <= area / (w * h) <= .84:
            yield x + 190 + w // 2, y + 215 + h // 2, w


def _middle(image, hits):
    from tasks.explore.minigames.count_cloud import _already_counted, _bank_star, _crowded

    if getattr(image, 'shape', None) != (720, 1280, 3) or len(hits) < 2:
        return None
    pair = sorted(_stars(image))
    if len(pair) != 2:
        return None
    (u, v, large), (s, t, small) = pair
    if not (19 <= large <= 26 and 12 <= small <= 17 and 17 <= v - t <= 44):
        return None
    found = []
    for hit in hits:
        x, y = hit[:2]
        if (not 21 <= hit.size <= 26 or not hit.confidence >= .80 or not 410 <= x <= 570 or not 299 <= y <= 330
                or not 95 <= x - u <= 168 or not 0 <= y - v <= 30
                or not 82 <= s - x <= 146 or not 33 <= y - t <= 62):
            continue
        if _already_counted(image, hit) or _bank_star(image, hit) or _crowded(image, hit, hit[:2]):
            return None
        # The right-hand sheep and its own star must both be visible.
        right = [p for p in hits if 72 <= p.x - x <= 130 and abs(p.y - y) <= 18
                 and p.size >= 25 and p.confidence >= .74 and abs(p.x - s) <= 40 and _already_counted(image, p)]
        if len(right) == 1 and not any(p != hit and math.dist(p[:2], hit[:2]) < 68. for p in hits):
            found.append((hit, (u, v), (s, t), right[0]))
    return found[0] if len(found) == 1 else None


class BetweenStars:
    """One supplementary opportunity on two adjacent frames. Never replace an ordinary tap."""

    def __init__(self):
        self.previous = None
        self.used = False

    def reset(self):
        self.previous = None

    def observe(self, image, hits, now, tap, observe_only):
        from tasks.explore.minigames.count_cloud import _crowded

        old, self.previous = self.previous, None
        if self.used or game_lang() != 'cn':
            return tap
        if tap:
            if any(21 <= hit.size <= 26 and 380 <= hit.x <= 660 and 289 <= hit.y <= 345
                   and math.dist(tap, hit[:2]) <= 65. for hit in hits):
                self.used = True
            return tap
        current = _middle(image, hits)
        if current is None:
            return None
        self.previous = now, current
        if not old or observe_only:
            return None
        dt = now - old[0]
        delta = [p[0] - q[0] for p, q in zip(current, old[1])]
        dy = [p[1] - q[1] for p, q in zip(current, old[1])]
        if (not .25 <= dt <= .85 or not -155. <= delta[0] / dt <= -40.
                or not all(-190. <= d / dt <= -20. for d in delta[1:])
                or max(map(abs, dy)) > 15 or max(abs(d - delta[0]) for d in delta[1:]) > 36):
            return None
        hit, left, _, _ = current
        point = hit.x + round(max(-48., .48 * delta[0] / dt)), hit.y
        if (math.dist(left, point) < 72. or _crowded(image, hit, point)
                or any(p != hit and math.dist(point, p[:2]) < 65. for p in hits)):
            return None
        self.used = True
        return point
