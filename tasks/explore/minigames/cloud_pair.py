"""Follow the two distant sheep next to the orange question mark on the last PL20403 rail."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec


def _find_pair(image):
    """A pair on the same row, separated by the measured gap, with the question above the left sheep."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    view = image[263:391, 172:1110]
    r, g, b = cv2.split(view)
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    fleece = ((low > 130) & (cv2.subtract(high, low) < 53)).astype(np.uint8)
    bodies = cv2.morphologyEx(fleece, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(bodies)
    row = []
    for (x, y, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (21 <= w <= 40 and 16 <= h <= 32 and 245 <= area <= 550
                and .32 <= area / (w*h) <= .76 and 48 <= cy <= 98 and 35 < cx < 903):
            continue
        # A dark curl interrupts the upper part of each animal's outline.
        face = low[y:y+h, x:x+w]
        if (np.max(face) < 152 or np.min(face) >= 98
                or np.count_nonzero(face < 117) < .16 * w * h):
            continue
        row.append((round(cx), round(cy)))
    if len(row) < 2:
        return None
    question = ((r > 213) & (g > 52) & (g < 170) & (b < 96) & (cv2.subtract(r, g) > 70)).astype(np.uint8)
    _, _, marks, _ = cv2.connectedComponentsWithStats(question)
    pairs = []
    for x, y, w, h, n in marks[1:].tolist():
        if not 8 <= w <= 22 or not 5 <= h <= 39 or not 37 <= n <= 330:
            continue
        for u, v in row:
            if not (7 <= x + w / 2 - u <= 23 and 18 <= v - (y + h / 2) <= 43):
                continue
            for other_x, other_y in row:
                if 64 <= other_x - u <= 78 and abs(other_y - v) <= 4:
                    pairs.append(((u + 172, v + 263), (other_x + 172, other_y + 263)))
    return pairs[0] if len(set(pairs)) == 1 else None


def _available(image, position):
    from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _bank_star, _crowded

    cloud = Cloud(*position, 12, 1.)
    return (not _already_counted(image, cloud) and not _bank_star(image, cloud)
            and not _crowded(image, cloud, position))


def _fence_tick(image, point):
    """The small apricot star moves with its own sheep, even under the orange question mark."""
    x, y = point
    r, g, b = cv2.split(image[y-27:y-6, x+6:x+31].astype(np.int16))
    gold = (r > 210) & (g > 163) & (g < 225) & (b > 110) & (b < 188) & (r-g >= 24) & (g-b >= 31)
    _, _, stats, centres = cv2.connectedComponentsWithStats(gold.astype(np.uint8))
    # 16:46:16/17: the question mark split the left star into two
    # highlights. The right star was a single 10x9 component on both views.
    parts = [(u, v, w, h, n) for (u, v, w, h, n), (cx, cy) in zip(stats[1:].tolist(), centres[1:])
             if 3 <= w <= 12 and 5 <= h <= 12 and n >= 12 and 7 <= cx <= 16 and 6 <= cy <= 14]
    if not 1 <= len(parts) <= 2:
        return False
    width = max(x+w for x, _, w, _, _ in parts) - min(p[0] for p in parts)
    height = max(y+h for _, y, _, h, _ in parts) - min(p[1] for p in parts)
    return 7 <= width <= 12 and 7 <= height <= 12 and 39 <= sum(p[4] for p in parts) <= 103


def _parallel(old, pair, now):
    if not old or not .16 <= now - old[0] <= 1.15:
        return None
    dt = now - old[0]
    dx = [p[0] - q[0] for p, q in zip(pair, old[1])]
    dy = [p[1] - q[1] for p, q in zip(pair, old[1])]
    if (not all(-68. <= d / dt <= -15. for d in dx)
            or max(abs(v) for v in dy) > 6 or abs(dx[0] - dx[1]) > 5):
        return None
    return sum(dx) / (2 * dt)


class FencePair:
    """Only add a tap on a free frame after two views show a matching, unmarked pair."""

    def __init__(self):
        from tasks.explore.minigames.cloud_front import FrontRow

        self.previous = None
        self.earlier = None
        self.marked = set()
        self.attempted = {}
        self.retried = set()
        self.front = FrontRow()

    def observe(self, image, now, tolerance, tap, observe_only):
        old, self.previous = self.previous, None
        earlier, self.earlier = self.earlier, old
        if game_lang() != 'cn' or tolerance != 32:
            return tap
        spec = minigame_spec(20403)
        if (not spec or spec.parsed_params().get('cameraId') != '152'
                or len([o for o in spec.objects_by_tag('qibo4') if o.spawner == 7000]) != 7):
            return tap
        point = self._fence(image, now, tolerance, tap, observe_only, old, earlier)
        return self.front.observe(image, now, point, observe_only or tap is not None)

    def _fence(self, image, now, tolerance, tap, observe_only, old, earlier):
        pair = _find_pair(image)
        if not pair:
            return tap
        ticks = [_fence_tick(image, p) for p in pair]
        clear = [not ticks[i] and _available(image, point) for i, point in enumerate(pair)]
        self.previous = now, pair, clear, ticks
        speed = _parallel(old, pair, now)
        if speed is not None:
            self.marked.update(i for i in range(2) if ticks[i] and old[3][i])
        if tap:
            near = [i for i, p in enumerate(pair) if math.dist(p, tap) <= 32.]
            if len(near) != 1:
                return tap
            i = near[0]
            if i in self.marked or ticks[i] or i in self.retried:
                return None
            if i in self.attempted:
                # The click itself does not prove a hit. Honour at most one
                # fresh proposal, with two clear views on the same rail.
                stamp, original = self.attempted[i]
                dt = now - stamp
                if (speed is None or observe_only or not 2.5 <= dt <= 5.
                        or not -68. <= (pair[i][0] - original[0]) / dt <= -15.
                        or abs(pair[i][1] - original[1]) > 12
                        or not clear[i] or not old[2][i] or not _available(image, tap)):
                    return None
                self.retried.add(i)
            self.attempted[i] = now, pair[i]
            return tap
        if observe_only or not old:
            return None
        # The nearest other moving animal can cross the same row. The
        # second sheep is clear of the question mark on the first one.
        for i in (1, 0):
            if i in self.attempted or i in self.marked or not clear[i]:
                continue
            pace = speed if old[2][i] else None
            extended = pace is None
            # 18:40:08–10: the question mark covered the star window
            # on one frame. Require two clean views, with the marked
            # companion continuously visible on the same side in all three.
            if (extended and earlier and 1-i in self.marked and earlier[2][i] and not old[3][i]
                    and earlier[0] + .12 < old[0] < now - .12
                    and ticks[1-i] and old[3][1-i] and earlier[3][1-i]
                    and all(c[0] < b[0] < a[0] and abs(b[1] - c[1]) <= 5
                            for a, b, c in zip(earlier[1], old[1], pair))):
                pace = _parallel(earlier, pair, now)
            if pace is not None:
                point = pair[i][0] + round(max(-tolerance, .48 * pace)), pair[i][1]
                if extended and not _available(image, point):
                    continue
                self.attempted[i] = now, pair[i]
                return point
        return None


def _trailing(image, hits):
    """Locate the lone profile to the right of two already marked flock members."""
    from tasks.explore.minigames.count_cloud import Cloud, _crowded

    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    view = image[170:441, 100:1170]
    r, g, b = cv2.split(view)
    orange = ((r > 220) & (g > 145) & (g < 216) & (b > 54) & (b < 154)
              & (cv2.subtract(r, g) > 30) & (cv2.subtract(g, b) > 42))
    stars = [(100 + x + w // 2, 170 + y + h // 2, w)
             for x, y, w, h, n in cv2.connectedComponentsWithStats(orange.astype(np.uint8))[2][1:].tolist()
             if 9 <= w <= 27 and 9 <= h <= 26 and abs(h - w) <= 4 and .48 <= n / (w*h) <= .84]
    if len(stars) < 2:
        return None
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    mask = ((low > 134) & (cv2.subtract(high, low) < 53)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for (x, y, w, h, n), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (102 <= w <= 145 and 62 <= h <= 102 and 4450 <= n <= 7400 and .44 <= n / (w*h) <= .75):
            continue
        u, v = 100 + round(cx), 170 + round(cy)
        if not (570 <= u <= 1000 and 280 <= v <= 338):
            continue
        # 11:32:43–45: both stars drift with their own animals.
        # The smaller one is higher and belongs to the farther row.
        near = [(a, b) for a, b, d in stars if 18 <= d <= 26 and 85 <= u-a <= 254 and 3 <= v-b < 42]
        far = [(a, b) for a, b, d in stars if 10 <= d <= 15 and 73 <= u-a <= 123 and 24 <= v-b <= 62]
        if len(near) != 1 or len(far) != 1 or not 11 <= near[0][1] - far[0][1] <= 41:
            continue
        if not _available(image, (u, v)) or any(abs(u-a) <= 70 and 0 <= v-b <= 92 for a, b, _ in stars):
            continue
        # The same animal can hide the horn for a single frame when
        # it turns away. The pair must still have a real horn detection.
        horn = any(hit.size >= 15 and hit.confidence >= .74 and math.dist(hit[:2], (u, v)) <= 33 for hit in hits)
        cloud = Cloud(u, v, 30, .8)
        if not _crowded(image, cloud, (u, v)):
            candidates.append((cloud, horn, far[0]))
    return candidates[0] if len(candidates) == 1 else None


class LastRam:
    """One opportunity during the third pass. Do not retry a tap on the same sheep."""

    def __init__(self):
        self.previous = None
        self.used = False

    def observe(self, image, hits, now, tap, observe_only):
        from tasks.explore.minigames.count_cloud import _crowded

        old, self.previous = self.previous, None
        if self.used or game_lang() != 'cn':
            return tap
        candidate = _trailing(image, hits)
        if candidate is None:
            return tap
        cloud, horn, star = candidate
        self.previous = now, cloud, horn, star
        if tap:
            self.used = math.dist(tap, cloud[:2]) <= 90.
            return tap
        if observe_only or not old or not (horn or old[2]):
            return None
        dt = now - old[0]
        dx, dy = cloud.x - old[1].x, cloud.y - old[1].y
        if (not .25 <= dt <= .95 or not -167. <= dx / dt <= -44.
                or abs(dy) > 16 or abs(dx - (star[0] - old[3][0])) > 26):
            return None
        point = cloud.x + round(max(-48., .48 * dx/dt)), cloud.y
        if math.dist(star, point) < 44. or _crowded(image, cloud, point):
            return None
        self.used = True
        return point
