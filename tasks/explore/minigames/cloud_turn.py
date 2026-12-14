"""Track a front-row curl through the two bends on PL20403's last pass."""
import math
from collections import deque
from itertools import combinations

import cv2


def _step(a, b, dt):
    if (a.lane != b.lane or not .22 <= dt <= .85 or not -62. <= (b.mark_x-a.mark_x)/dt <= -18.
            or abs(a.mark_y-b.mark_y) > 10 or not -4 <= b.y-a.y <= 22
            or abs(a.height-b.height) > 12 or abs(a.width-b.width) > 23
            or not .72 <= b.area/a.area <= 1.94):
        return None
    return (b.x-a.x)/dt


def _turn(views):
    (t0, a, gap0, first), (t1, b, gap1, middle), (t2, c, gap2, _) = views
    if (min(gap0, gap2) < 75. or gap1 < 65. or not .65 <= t2-t0 <= 1.55
            or min(a.score, b.score, c.score) < .75 or sum(p.score >= .78 for p in (a, b, c)) < 2):
        return None
    v0, v1 = _step(a, b, t1-t0), _step(b, c, t2-t1)
    if v0 is None or v1 is None:
        return None
    if c.lane == 'left':
        # 18:40:09–11: 553 -> 506 -> 497, then 536. The first
        # two profiles agree in texture, and the final one is turning.
        if (not -136. <= v0 <= -64. or not -32. <= v1 <= -3.
                or not 8 <= c.y-b.y <= 18 or not 428 <= c.y <= 444
                or not 463 <= c.x <= 554 or abs(a.width-b.width) > 9
                or not .8 <= b.area/a.area <= 1.28
                or min(first.std(), middle[6:-6, 6:-6].std()) < 16.
                or cv2.matchTemplate(first, middle[6:-6, 6:-6], cv2.TM_CCOEFF_NORMED).max() < .7):
            return None
        # Bounded acceleration over the observed ~.48s tap delay.
        accel = 2 * (v1-v0) / (t2-t0)
        dx = round(min(.22*c.width, .48*v1 + .5*.48**2*accel))
        if dx <= 0:
            return None
        return c.x + dx, c.y
    if c.lane == 'crossing':
        # 18:40:14–16: one profile grows on the diagonal, slows down
        # in the foreground and still moves left relative to the rail.
        if (not -193. <= v0 <= -112. or not -104. <= v1 <= -52.
                or not 1.35 <= b.area/a.area <= 1.94 or not .82 <= c.area/b.area <= 1.17
                or not 165 <= c.x <= 255 or not 416 <= c.y <= 447 or abs(c.y-b.y) > 7
                or not a.mark_x-a.x < b.mark_x-b.x < c.mark_x-c.x):
            return None
        return c.x + round(max(-22., v1*.25)), c.y
    return None


class TurnHistory:
    """Follow a turn or a separating pair. Never bridge a missing or ambiguous observation."""

    def __init__(self):
        self.views = deque(maxlen=4)
        self.sent_at = None
        self.last = None
        self.split = None

    def follow(self, image, now, trail):
        from tasks.explore.minigames.cloud_pair import _available
        from tasks.explore.minigames.cloud_split import split_lead, split_view
        from tasks.explore.minigames.count_cloud import Cloud, _crowded

        prior, self.split = self.split, None
        if len(trail) != 1:
            self.views.clear()
            return None
        current, gap = trail[0]
        x, y = current[:2]
        tile = cv2.cvtColor(image[y-26:y+26, x-26:x+26], cv2.COLOR_RGB2GRAY)
        if self.views:
            stamp, before, *_ = self.views[-1]
            dt = now-stamp
            if (not .1 <= dt <= .85 or current.lane != before.lane or not -220. <= (x-before.x)/dt < 0.
                    or abs(y-before.y) > 22 or not -80. <= (current.mark_x-before.mark_x)/dt < 0.):
                self.views.clear()
        self.views.append((now, current, gap, tile))
        if self.last is not None:
            stamp, body = self.last
            if (current.lane == body.lane and .1 <= now-stamp <= .85 and 0 < now-self.sent_at <= 2.5
                    and 0 < body.mark_x-current.mark_x <= 44 and abs(current.y-body.y) <= 23
                    and math.dist(body[:2], current[:2]) <= 120.*(now-stamp)):
                self.last = now, current
        self.split = split_view(image, current, gap)
        if len(self.views) < 2:
            return None
        # A faster capture can insert another view during the bend.
        # All intermediate frames must still show one continuous track.
        point = None
        for a, b in combinations(tuple(self.views)[:-1], 2):
            point = _turn((a, b, self.views[-1]))
            if point:
                break
        if not point and self.split:
            point = split_lead(prior, self.split, now-self.views[-2][0])
        if (not point or math.dist(point, current[:2]) > 32. or not _available(image, point)
                or _crowded(image, Cloud(x, y, 20, current.score), point)):
            return None
        return current.lane, point

    def sent(self, now, lane):
        if lane == 'crossing':
            self.sent_at = now
            self.last = now, self.views[-1][1]

    def tracking(self, now):
        return self.last is not None and 0 < now-self.sent_at <= 2.5

    def returning(self, now, tap):
        # A missed curl recognition on the jump can still veto a duplicate
        # proposal. It cannot create a fresh proposal or confirm a point.
        return (tap is not None and self.tracking(now)
                and 0 <= now-self.last[0] <= .48 and math.dist(tap, self.last[1][:2]) <= 33.)
