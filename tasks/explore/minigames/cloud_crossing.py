"""PL20403 final rail. Verify a turning profile before the herd overlaps in the left grass."""
import cv2
import numpy as np


def paired_curls(image, x, y, w, h):
    """Measure two separate large curls with bright centres on either side of the face."""
    from tasks.explore.minigames.count_cloud import _distant_views

    patch = cv2.cvtColor(image[y-h//2-5:y+h//2+5, x-w//2-5:x+w//2+5], cv2.COLOR_RGB2GRAY)
    sides = {}
    for tile in _distant_views():
        th, tw = tile.shape
        if not (20 <= tw <= 26 and th > tw):
            continue
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(patch, tile, cv2.TM_CCOEFF_NORMED))
        dx, dy = u + tw//2 - w//2 - 5, v + th//2 - h//2 - 5
        if score < .79 or not 8 <= abs(dx) <= 21 or not -13 <= dy <= 2:
            continue
        coil = patch[v:v+th, u:u+tw]
        centre = coil[round(.39*th):round(.61*th), round(.39*tw):round(.61*tw)]
        if centre.max() >= 158 and centre.mean() >= 132 and coil.min() <= 87:
            side = 1 if dx > 0 else -1
            if side not in sides or score > sides[side][0]:
                sides[side] = score, dx, dy
    if len(sides) != 2:
        return False
    a, left, top = sides[-1]
    b, right, bottom = sides[1]
    return 22 <= right-left <= 35 and abs(bottom-top) <= 4 and max(a, b) >= .82


def broadside(old, current, dt):
    """At 19:35:00 both curls stayed in view as the fleece widened by 20 px."""
    return (old.lane == current.lane == 'left' and old.paired and current.paired
            and .25 <= dt <= .64 and old.score >= .80 and current.score >= .85
            and 17 <= current.width - old.width <= 23 and 2 <= current.height - old.height <= 9
            and 1.12 <= current.area / old.area <= 1.40 and 5 <= current.y - old.y <= 13
            and 109 <= old.mark_x-old.x < current.mark_x-current.x <= 149
            and -95 <= (current.x-old.x)/dt <= -45)


def _marker(image):
    r, g, b = cv2.split(image[281:356, 455:618])
    orange = ((r > 213) & (g > 52) & (g < 170) & (b < 96) & (cv2.subtract(r, g) > 70))
    marks = [(455+x+w//2, 281+y+h//2)
             for x, y, w, h, area in cv2.connectedComponentsWithStats(orange.astype(np.uint8))[2][1:].tolist()
             if 9 <= w <= 21 and 10 <= h <= 39 and 65 <= area <= 330 and 305 <= 281+y+h//2 <= 337]
    return marks[0] if len(marks) == 1 else None


def _merged(image, marker):
    # 19:35:01. A ram at y=433 met a separate animal at y=477.
    # Their fleece formed a single 71x92 patch. The dark lower edge
    # of the next silhouette matched a small curl just before -1.
    rgb = image[375:548, 236:510]
    r, g, b = cv2.split(rgb)
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    wool = ((low > 127) & (high - low < 53)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    for (_, _, w, h, n), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        x, y = 236 + round(cx), 375 + round(cy)
        if (59 <= w <= 101 and 79 <= h <= 113 and 2100 <= n <= 3950 and .29 <= n/(w*h) <= .63
                and 326 <= x <= 422 and 444 <= y <= 482 and 140 <= marker[0]-x <= 225):
            return True
    return False


class CrossingGuard:
    """A recent overlap can only withhold a tap, never create one."""

    def __init__(self):
        self.overlap = None

    def blocks(self, image, now, tap):
        if getattr(image, 'shape', None) != (720, 1280, 3):
            self.overlap = None
            return False
        mark = _marker(image)
        if mark and 530 <= mark[0] <= 590 and _merged(image, mark):
            self.overlap = now, mark
        if self.overlap is None:
            return False
        stamp, before = self.overlap
        if not 0 <= now-stamp <= 1.55:
            self.overlap = None
            return False
        if not tap or not (214 <= tap[0] <= 355 and 413 <= tap[1] <= 473):
            return False
        return (mark is None or (-6 <= before[0]-mark[0] <= 88 and abs(before[1]-mark[1]) <= 14))
