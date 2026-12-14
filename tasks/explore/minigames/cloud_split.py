"""PL20403 last crossing: one unmarked curl separates from a scored ram moving right."""
import math

import cv2
import numpy as np


def _companion(image):
    """Require one star and one matching fleece below it, with both ordinary star checks."""
    from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _bank_star, _crowded

    r, g, b = cv2.split(image[357:425, 228:387])
    orange = ((r > 220) & (g > 145) & (g < 216) & (b > 54) & (b < 154)
              & (cv2.subtract(r, g) > 30) & (cv2.subtract(g, b) > 42))
    stars = [(228 + x + w//2, 357 + y + h//2)
             for x, y, w, h, n in cv2.connectedComponentsWithStats(orange.astype(np.uint8))[2][1:].tolist()
             if 10 <= w <= 19 and 10 <= h <= 19 and abs(w-h) <= 4 and .48 <= n/(w*h) <= .84]
    if len(stars) != 1:
        return None
    u, v = stars[0]
    r, g, b = cv2.split(image[388:488, 238:393])
    low, high = cv2.min(r, cv2.min(g, b)), cv2.max(r, cv2.max(g, b))
    mask = ((low > 127) & (high-low < 53)).astype(np.uint8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(closed)
    bodies = [(238 + round(x), 388 + round(y)) for (_, _, w, h, n), (x, y) in zip(stats[1:].tolist(), centres[1:])
              if 54 <= w <= 79 and 36 <= h <= 51 and 1170 <= n <= 1880 and .36 <= n/(w*h) <= .72]
    if len(bodies) != 1:
        return None
    x, y = bodies[0]
    cloud = Cloud(x, y, 20, 1.)
    if (0 <= u-x <= 16 and 28 <= y-v <= 46 and _already_counted(image, cloud)
            and _bank_star(image, cloud) and not _crowded(image, cloud, (x, y))):
        return x, y, u, v
    return None


def split_view(image, ram, gap):
    """Called only for a unique, unmarked profile on the left of the question mark."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or ram.lane != 'crossing'
            or not 150 <= ram.x <= 218 or not 411 <= ram.y <= 437
            or not 53 <= ram.width <= 76 or not 45 <= ram.height <= 59 or not .76 <= ram.score <= 1.
            or not 408 <= ram.mark_x <= 477 or not 225 <= ram.mark_x-ram.x <= 281
            or not 85 <= ram.y-ram.mark_y <= 114 or gap < 88.):
        return None
    other = _companion(image)
    if other is None or not 89 <= other[0] - ram.x <= 175 or not -5 <= other[1] - ram.y <= 22:
        return None
    x, y = ram[:2]
    tile = cv2.cvtColor(image[y-26:y+26, x-43:x+43], cv2.COLOR_RGB2GRAY)
    return ram, other, tile


def _same_curl(before, after):
    """The central fleece and its right curl must agree on the measured shift."""
    offsets = []
    for dx, radius, threshold in ((0, 12, .83), (22, 9, .76)):
        y, x = 26, 43 + dx
        region = np.s_[y-radius:y+radius, x-radius:x+radius]
        core = after[region]
        if min(before[region].std(), core.std()) < 28. or core.max() < 166 or core.min() > 99:
            return False
        r = radius + 9
        search = before[y-r:y+r, x-r:x+r]
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(search, core, cv2.TM_CCOEFF_NORMED))
        if score < threshold or max(abs(u-9), abs(v-9)) > 7:
            return False
        offsets.append((u, v))
    return math.dist(*offsets) <= 3.


def split_lead(previous, current, dt):
    """21:27:53. The left animal slowed before a reversal. Keep the lead inside its fleece."""
    if not previous or not current or not .22 <= dt <= .64:
        return None
    a, (x, y, u, v), before = previous
    b, (xx, yy, uu, vv), after = current
    velocity = (b.x-a.x)/dt
    if (not -122. <= velocity <= -55. or not -55. <= (b.mark_x-a.mark_x)/dt <= -20.
            or not 38. <= (xx-x)/dt <= 122. or not 32. <= (uu-u)/dt <= 112.
            or abs((xx-x) - (uu-u)) > 9 or abs((yy-y) - (vv-v)) > 7
            or abs(yy-y) > 13 or abs(vv-v) > 10 or abs(b.mark_y-a.mark_y) > 8
            or abs(b.y-a.y) > 7 or abs(a.width-b.width) > 11 or abs(a.height-b.height) > 7
            or max(a.score, b.score) < .79 or not 1.05 <= b.area/a.area <= 1.54
            or not _same_curl(before, after)):
        return None
    return b.x + round(max(-22., velocity*.25)), b.y
