"""PL20356: verify an incoming fire bar over the wheat or at the right portrait edge."""
import math

import cv2
import numpy as np

from tasks.combat.enemy import EnemyBar


def _label(image, x, y, elite):
    """The warm element disc has a white core and a separate, shadowed level label."""
    header = image[y-29:y-5, x:x+55]
    icon = header[:, :18]
    warm = cv2.inRange(cv2.cvtColor(icon, cv2.COLOR_RGB2HSV), (6, 60, 172), (28, 255, 255))
    rows, cols = np.nonzero(icon.min(axis=2) > 175)
    if not (18 <= len(cols) <= 95 and cv2.countNonZero(warm) >= 100 and 3. <= np.median(cols) <= 10.):
        return False
    cy = round(np.median(rows))
    if not 8 <= cy <= 18:
        return False
    text = header[cy-6:cy+7, 18:].min(axis=2)
    v, u = np.nonzero(text > 175)
    # 00:57:08: the label moves behind the portrait, leaving a
    # shorter bright stroke. Its separate white gauge is mandatory.
    return (18 <= len(u) <= 105 and len(np.unique(u)) >= 11 and len(np.unique(v)) >= 6
            and 12 <= np.median(u) <= 31 and (text < 135).mean() >= (.75 if elite else .17))


def wheat_bar(image):
    """Find one fully shaded red strip. Neither the timer nor warm scenery is sufficient."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    r, g, b = cv2.split(image[150:435, 605:])
    dark = ((r >= 140) & (g < 121) & (b < 129)
            & (cv2.subtract(r, g) >= 86) & (cv2.subtract(r, b) >= 73)).astype(np.uint8)
    # The portrait can interrupt the elite's red fill. Do not repair
    # gaps in a normal bar or anywhere near the skill cluster.
    edge = dark[:55, 460:]
    edge[:] = cv2.morphologyEx(edge, cv2.MORPH_CLOSE, np.ones((1, 25), np.uint8))
    strip = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((1, 43), np.uint8))
    hits = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats(strip)[2][1:].tolist():
        x, y = x+605, y+150
        elite = 1070 <= x <= 1155 and 155 <= y <= 188 and 128 <= w <= 165
        if not (2 <= h <= 5 and area >= (.65 if elite else .80)*w*h):
            continue
        if not elite and not (640 <= x <= 985 and 215 <= y <= 418 and 75 <= w <= 148
                              and (y <= 340 or x < 800)):
            continue
        # 00:57:17: sunlit wheat is brighter than the lower edge of
        # the fill. Compare the upper and lower colours within the bar.
        patch = image[y-4:y+h, x+4:x+w-4]
        rows = patch.mean(axis=1)
        top, bottom = int(rows[:4, 0].argmax()), 4 + int(rows[4:, 1].argmin())
        high, low = rows[top], rows[bottom]
        if (not 2 <= bottom-top <= 5 or not 230 <= high[0] <= 255 or not 120 <= high[1] <= 167
                or not 104 <= high[2] <= 162 or not 165 <= low[0] <= 216
                or not 48 <= low[1] <= 88 or not 35 <= low[2] <= 90
                or high[1]-low[1] < 54 or high[0]-low[0] < 30
                or (cv2.subtract(patch[top, :, 1], patch[bottom, :, 1]) > 42).mean() < .9):
            continue
        if elite:
            band = image[y+bottom-3:y+bottom+8, x+2:x+w-2].min(axis=2)
            light = band.mean(axis=1)
            peak = int(light.argmax())
            if (not 7 <= peak <= 9 or np.count_nonzero(light[7:10] >= 170) < 2
                    or (band[peak] > 170).mean() < .60
                    or light[peak] - max(light[:5].mean(), light[-1]) < 65):
                continue
        if _label(image, x, y+top-4, elite):
            hits.append(EnemyBar(x, y+top-4, w, bottom-top+1))
    return hits[0] if len(hits) == 1 else None


def same_bar(previous, current):
    """Require two distinct recent scenes with the same type of bar before resuming the controller."""
    if not previous:
        return False
    stamp, bar, view = previous
    now, new, frame = current
    return (.1 <= now-stamp <= 1.2 and (bar.x >= 1070) == (new.x >= 1070)
            and math.dist(bar.center, new.center) <= 75 and .75 <= new.w/bar.w <= 1.33
            and np.count_nonzero(cv2.absdiff(view, frame).max(axis=2) > 20) >= 8)
