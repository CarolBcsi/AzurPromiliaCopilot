"""Recheck unmarked profiles below the PL20403 final fence."""
import math
from typing import NamedTuple

import cv2
import numpy as np


class Profile(NamedTuple):
    x: int
    y: int
    width: int
    height: int
    area: int
    score: float
    mark_x: int
    mark_y: int
    paired: bool = False

    @property
    def left(self):
        return self.x < self.mark_x

    @property
    def lane(self):
        if not self.left:
            return 'right'
        return 'crossing' if self.x <= 410 else 'left'


def _horn(image, x, y, w, h):
    from tasks.explore.minigames.count_cloud import _distant_views

    patch = cv2.cvtColor(image[y-h//2-5:y+h//2+5, x-w//2-5:x+w//2+5], cv2.COLOR_RGB2GRAY)
    best = 0.
    for tile in _distant_views():
        th, tw = tile.shape
        if not .25 * h <= tw <= min(w * .75, h * .8) or th > patch.shape[0]:
            continue
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(patch, tile, cv2.TM_CCOEFF_NORMED))
        if score < max(best, .745):
            continue
        dx, dy = u + tw//2 - w//2 - 5, v + th//2 - h//2 - 5
        if abs(dy) > .29 * h or abs(dx) > .46 * w:
            continue
        coil = patch[v:v+th, u:u+tw]
        inner = coil[round(.27*th):round(.74*th), round(.27*tw):round(.74*tw)]
        if (coil.max() - coil.min() >= 108 and inner.mean() <= 159 and inner.min() <= 91
                and np.median(coil[:, [0, -1]]) >= 111):
            best = score
    return best


def _profile(image, trail=None):
    from tasks.explore.minigames.cloud_crossing import paired_curls
    from tasks.explore.minigames.cloud_pair import _available

    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    r, g, b = cv2.split(image[263:375, 248:870])
    orange = ((r > 213) & (g > 52) & (g < 170) & (b < 96) & (cv2.subtract(r, g) > 70))
    # 16:46:20: the dot merged with the question mark for one frame.
    # A full-height component is valid only above the measured left turn.
    markers = [(x + 248 + w//2, y + 263 + h//2, h)
               for x, y, w, h, area in cv2.connectedComponentsWithStats(orange.astype(np.uint8))[2][1:].tolist()
               if 9 <= w <= 21 and (10 <= h <= 34 or (35 <= h <= 39 and 16 <= w <= 21 and area >= 230))
               and 65 <= area <= 330
               and 270 <= x + 248 + w//2 <= 830 and 302 <= y + 263 + h//2 <= 338]
    if not markers:
        return None
    r, g, b = cv2.split(image[300:554, 98:828])
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    wool = ((low > 127) & (cv2.subtract(high, low) < 53)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    bodies = [(round(cx) + 98, round(cy) + 300, w, h, area)
              for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:])
              if w >= 20 and h >= 15 and area >= 210]
    found = []
    for x, y, w, h, n in bodies:
        crossing = 210 <= x <= 410 and 401 <= y <= 449 and 46 <= w <= 78 and 40 <= h <= 62 and 990 <= n <= 1950
        middle = 428 <= x <= 694 and 404 <= y <= 450 and 40 <= w <= 78 and 38 <= h <= 60 and 940 <= n <= 1900
        bend = (trail is not None and (150 <= x <= 397 or 445 <= x <= 620)
                and 401 <= y <= 449 and 43 <= w <= 78 and 38 <= h <= 60 and 825 <= n <= 1850)
        if not ((crossing or middle or bend) and .3 <= n / (w*h) <= .7):
            continue
        gap = min((math.hypot(u-x, v-y) for u, v, *_ in bodies if (u, v) != (x, y)), default=math.inf)
        if gap < 65.:
            continue
        score = None
        clear = None
        if bend:
            relative = [(u, v) for u, v, mh in markers if 15 <= mh <= 39 and 80 <= y-v <= 130 and (
                (x > 410 and 610 <= u <= 730 and 100 <= u-x <= 178)
                or (x < 400 and 356 <= u <= 557 and 110 <= u-x <= 281))]
            if len(relative) == 1:
                clear = _available(image, (x, y))
                if clear:
                    score = _horn(image, x, y, w, h)
                    if score >= .75:
                        trail.append((Profile(x, y, w, h, n, score, *relative[0]), gap))
        if gap < 75. or not (crossing or middle):
            continue
        marks = [(u, v) for u, v, mh in markers if 82 <= y-v <= 134
                 and (mh <= 34 or (510 <= x <= 610 and 640 <= u <= 730 and 105 <= u-x <= 156)) and (
            (crossing and 490 <= u <= 632 and 193 <= u-x <= 272)
            or (middle and (92 <= u-x <= 193 or 228 <= x-u <= 333)))]
        if len(marks) != 1 or not (clear if clear is not None else _available(image, (x, y))):
            continue
        if score is None:
            score = _horn(image, x, y, w, h)
        if score:
            paired = False
            if (score >= .80 and 449 <= x <= 522 and 402 <= y <= 436
                    and 578 <= marks[0][0] <= 642 and 42 <= w <= 72 and 40 <= h <= 59):
                paired = paired_curls(image, x, y, w, h)
            found.append(Profile(x, y, w, h, n, score, *marks[0], paired))
    return found[0] if len(found) == 1 else None


def _lead(image, old, current, dt):
    from tasks.explore.minigames.cloud_crossing import broadside
    from tasks.explore.minigames.cloud_pair import _available
    from tasks.explore.minigames.count_cloud import Cloud, _crowded

    # 14:40:57: the left animal moved 54 px in .637 s. At 14:41:06
    # the right animal moved 29 px in .739 s. Both turned their heads.
    if (not .22 <= dt <= .96 or old.lane != current.lane
            or min(old.score, current.score) < .745 or max(old.score, current.score) < .80
            or not -65. <= (current.mark_x - old.mark_x) / dt <= -15.
            or abs(current.mark_y - old.mark_y) > 12 or abs(current.y - old.y) > 14
            or (abs(current.width - old.width) > 16 and not broadside(old, current, dt))
            or abs(current.height - old.height) > 11
            or not .60 <= current.area / old.area <= 1.55):
        return None
    vx = (current.x - old.x) / dt
    if not -170. <= vx <= -35.:
        return None
    # A separate ram came from the fence as the first one turned back.
    # 14:41:01: it moved from (328,418) to (273,425) as the orange
    # marker moved 26 px. Do not follow it across its own reversal.
    if current.lane == 'crossing' and not (-126. <= vx <= -60. and current.mark_x-current.x > old.mark_x-old.x
                                        and abs(current.width - old.width) <= 10
                                        and abs(current.height - old.height) <= 8):
        return None
    lead = min(.43, 32. / math.hypot(vx, (current.y - old.y) / dt))
    # The left profile slowed to 17 px/s relative to the rail, dipped
    # and reversed from x548 to x562. At this turn aim at the centre.
    rail = (current.mark_x - old.mark_x) / dt
    if (current.lane == 'left' and 510 <= current.x <= 585 and 420 <= current.y <= 443
            and -60. <= vx <= -35. and -23. <= vx - rail <= 0. and current.y - old.y >= 6):
        lead = 0.
    point = current.x + int(lead * vx), current.y + round(min(.16, lead) * (current.y - old.y) / dt)
    cloud = Cloud(current.x, current.y, 20, current.score)
    if (math.dist(point, cloud[:2]) > 32. or not _available(image, point)
            or _crowded(image, cloud, point)):
        return None
    return point


class FrontRow:
    """Check proposed taps and allow at most one extra attempt on each measured pass."""

    def __init__(self):
        from tasks.explore.minigames.cloud_crossing import CrossingGuard
        from tasks.explore.minigames.cloud_turn import TurnHistory

        self.previous = None
        self.used = set()
        self.last_tap = None
        self.turn = TurnHistory()
        self.crossing = CrossingGuard()

    def observe(self, image, now, tap, observe_only):
        point = self._candidate(image, now, tap, observe_only)
        if self.crossing.blocks(image, now, point):
            return None
        return point

    def _candidate(self, image, now, tap, observe_only):
        old, self.previous = self.previous, None
        if len(self.used) == 3 and not self.turn.tracking(now):
            return tap
        trail = []
        current = _profile(image, trail)
        turn = self.turn.follow(image, now, trail)
        if self.turn.returning(now, tap):
            return None
        prior = self.last_tap
        if tap:
            self.last_tap = now, tap
        if turn and not tap and not observe_only and turn[0] not in self.used:
            lane, point = turn
            if not prior or now - prior[0] > 1.5 or math.dist(prior[1], point) > 125.:
                self.used.add(lane)
                self.last_tap = now, point
                self.turn.sent(now, lane)
                return point
        if not current or current.lane in self.used:
            return tap
        if ((tap and math.dist(tap, current[:2]) <= 92.)
                or (prior and 0 <= now - prior[0] <= 1.5 and math.dist(prior[1], current[:2]) <= 107.)):
            self.used.add(current.lane)
            return tap
        self.previous = now, current
        if tap or observe_only or not old:
            return tap
        point = _lead(image, old[1], current, now - old[0])
        if point:
            self.used.add(current.lane)
            self.last_tap = now, point
        return point
