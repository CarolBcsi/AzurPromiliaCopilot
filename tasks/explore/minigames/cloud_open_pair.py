"""Reacquire the opening pair of PL20403 when the field switches between shade and straw."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang


def _landing(image):
    """The lone first ram lands in the grass below a fading blue and green arc."""
    from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _crowded

    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    r, g, b = cv2.split(image[195:391, 284:956].astype(np.int16))
    blue = ((b > 124) & (b - r > 58) & (g - r > 20) & (b - g > 15)).astype(np.uint8)
    _, _, stats, centres = cv2.connectedComponentsWithStats(blue)
    arcs = []
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (54 <= w <= 175 and 39 <= h <= 99 and 800 <= area <= 3400):
            continue
        x, y = round(cx) + 284, round(cy) + 195
        if not 460 <= x <= 915 or not 235 <= y <= 303:
            continue
        r, g, b = cv2.split(image[y-12:y+50, x-39:x+40].astype(np.int16))
        if np.count_nonzero((g - r > 18) & (g - b > 8)) >= 260:
            arcs.append((x, y))
    if len(arcs) != 1:
        return None
    x, y = arcs[0]
    r, g, b = cv2.split(image[424:601, 220:908])
    low, high = cv2.min(r, cv2.min(g, b)), cv2.max(r, cv2.max(g, b))
    wool = ((low >= 137) & (high - low < 51)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    near = []
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (66 <= w <= 127 and 50 <= h <= 98 and 2250 <= area <= 6500 and .34 < area / (w*h) < .82):
            continue
        u, v = round(cx) + 220, round(cy) + 424
        if abs(u - x) <= 140 and 246 <= v - y <= 320 and 515 <= v < 570:
            near.append(Cloud(u, v, 26, .9))
    if len(near) != 1 or _already_counted(image, near[0], sunlit=True) or _crowded(image, near[0], near[0][:2]):
        return None
    return x, y, near[0]


def _lead(image, previous, current, dt):
    """The animal doubles back under the arc. Wait until both are moving left."""
    from tasks.explore.minigames.count_cloud import _crowded

    if not previous or not current or not .19 <= dt <= 1.05:
        return None
    x, y, body = current
    u, v, old = previous
    rail = (x - u) / dt
    speed = (body.x - old.x) / dt
    if (abs(body.x - x) > 61 or abs(body.y - old.y) > 19 or abs(y - v) > 16
            or not -185. <= rail <= -47. or not -227. <= speed <= -38. or abs(speed - rail) > 120.):
        return None
    # The rail is steadier than the fleece centre as the ram turns its head.
    point = body.x + round(max(-60., (2 * rail + speed) * .49 / 3)), body.y
    return None if _crowded(image, body, point) else point


def _low_shadow(image, centre):
    """PL20403 at sunset: lightning splits the violet strip right below the wool."""
    x, y = centre
    r, g, b = cv2.split(image[y+29:y+98, x-90:x+90].astype(np.int16))
    violet = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
    if not 5100 <= cv2.countNonZero(violet) <= 9700 or np.median(g[violet != 0]) > 120:
        return False
    closed = cv2.morphologyEx(violet, cv2.MORPH_CLOSE, np.ones((7, 13), np.uint8))
    return any(u <= 15 and v <= 12 and w >= 145 and h >= 55 and area >= 5700
               for u, v, w, h, area in cv2.connectedComponentsWithStats(closed)[2][1:].tolist())


def _bodies(image):
    """The small cloud floats above a violet shadow. The nearer one wears a blue ribbon."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    view = image[236:461, 106:1188]
    r, g, b = cv2.split(view)
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    wool = ((low > 134) & (cv2.subtract(high, low) < 53)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    near, far = [], []
    for (x, y, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (60 <= w <= 200 and 50 <= h <= 125 and .37 <= area/(w*h) <= .84):
            continue
        x, y = x + 106, y + 236
        centre = round(cx) + 106, round(cy) + 236
        if not 301 <= centre[1] <= 375 or not 245 <= centre[0] <= 1055:
            continue
        r, g, b = cv2.split(image[y:y+h+14, x:x+w].astype(np.int16))
        violet = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
        shapes = cv2.connectedComponentsWithStats(violet)[2][1:].tolist()
        if 125 <= w <= 192 and 94 <= h <= 124 and 7300 <= area <= 16000:
            if any(5 <= wd <= 22 and 14 <= ht <= 40 and 45 <= n <= 240
                   and .32*w < u < .79*w and .55*h < v <= h
                   for u, v, wd, ht, n in shapes):
                near.append(centre)
        elif 78 <= w <= 161 and 54 <= h <= 81 and 3150 <= area <= 6700:
            solid = any(wd >= .61*w and 10 <= ht <= 44 and n >= 500 and v >= .52*h
                        for u, v, wd, ht, n in shapes)
            # At 16:46:02 the nearer ribbon remained visible. Under the
            # farther animal two separate fragments met in the lower cloud.
            pieces = [(u, wd) for u, v, wd, ht, n in shapes
                      if wd >= 18 and 10 <= ht <= 32 and n >= 200 and v >= .63*h]
            split = (len(pieces) == 2 and max(u + wd for u, wd in pieces) - min(u for u, _ in pieces) >= .7*w
                     and sum(wd for _, wd in pieces) >= .53*w and _low_shadow(image, centre))
            if solid or split:
                far.append(centre)
    if len(near) != 1 or len(far) != 1:
        return None
    first, second = near[0], far[0]
    if not (134 <= second[0] - first[0] <= 292 and 11 <= first[1] - second[1] <= 46):
        return None
    return first, second


class OpeningPair:
    """Two unsynchronised leftward speeds. Lead each animal independently from a fresh pair of frames."""

    def __init__(self):
        self.previous = None
        self.landing = None
        self.used = set()

    def reset(self):
        self.previous = self.landing = None

    def observe(self, image, now, tap, observe_only, *, first=False):
        from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _crowded

        old, self.previous = self.previous, None
        landing, self.landing = self.landing, None
        if game_lang() != 'cn' or len(self.used) == 2:
            return tap
        if first and not tap:
            view = _landing(image)
            if view:
                self.landing = now, view
                if landing and not observe_only:
                    point = _lead(image, landing[1], view, now - landing[0])
                    if point:
                        return point
        pair = _bodies(image)
        if not pair:
            return tap
        clouds = [Cloud(*point, size, .9) for point, size in zip(pair, (39, 24))]
        safe = [not _already_counted(image, cloud) and not _crowded(image, cloud, cloud[:2]) for cloud in clouds]
        self.previous = now, pair, safe
        if tap:
            for i, p in enumerate(pair):
                if math.dist(p, tap) < 98.:
                    self.used.add(i)
            return tap
        if not old or observe_only:
            return None
        dt = now - old[0]
        dx = [p[0] - q[0] for p, q in zip(pair, old[1])]
        dy = [p[1] - q[1] for p, q in zip(pair, old[1])]
        if (not .19 <= dt <= 1.05 or not -185. <= dx[0] / dt <= -47. or not -135. <= dx[1] / dt <= -31.
                or not -70 <= dx[0] - dx[1] <= 12 or max(map(abs, dy)) > 19):
            return None
        for i, cloud in enumerate(clouds):
            if i in self.used or not old[2][i] or not safe[i]:
                continue
            point = cloud.x + round(max(-72. if i == 0 else -52., .49 * dx[i]/dt)), cloud.y
            if _crowded(image, cloud, point):
                continue
            self.used.add(i)
            return point
        return None
