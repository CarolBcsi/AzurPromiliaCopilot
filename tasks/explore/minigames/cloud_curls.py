"""Recheck a distant horn when wool segmentation misses one or two observations."""
import math
from collections import deque

import cv2
import numpy as np


def _clear(image, cloud, point):
    from tasks.explore.minigames.count_cloud import _already_counted, _bank_star, _crowded

    return (not _already_counted(image, cloud) and not _bank_star(image, cloud)
            and not _crowded(image, cloud, point))


def _match(image, point, core, margin):
    x, y = point
    r = len(core) // 2 + margin
    search = cv2.cvtColor(image[y-r:y+r, x-r:x+r], cv2.COLOR_RGB2GRAY)
    _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(search, core, cv2.TM_CCOEFF_NORMED))
    return score, (x + u - margin, y + v - margin)


def _path(before, middle, current, hit, leftward):
    """Two independent curl detections must locate the same moving feature in every intermediate frame."""
    stamp, first, old = before
    now, last = current
    dt = now - stamp
    dx, dy = hit.x - old.x, hit.y - old.y
    if not (.7 <= dt <= 1.45 and abs(dy) <= 20 and abs(old.size - hit.size) <= 4
            and min(old.confidence, hit.confidence) >= .745 and max(old.confidence, hit.confidence) >= .77):
        return None
    if leftward:
        if not (len(middle) == 1 and -150 <= dx <= -65 and abs(dy) <= 10 and dx / dt >= -150):
            return None
    elif not (28 <= dx <= 110 and 18 <= dx / dt <= 125):
        return None
    # PL20406: (780,327) and (811,325) are 1.37s apart. The same
    # central 20px curl stays visible in both intervening observations.
    cores = [cv2.cvtColor(frame[h.y-10:h.y+10, h.x-10:h.x+10], cv2.COLOR_RGB2GRAY)
             for frame, h in ((first, old), (last, hit))]
    if any(int(tile.max()) - int(tile.min()) < 80 for tile in cores):
        return None
    for frame, cloud, core in ((first, old, cores[1]), (last, hit, cores[0])):
        score, point = _match(frame, cloud[:2], core, 9)
        if score < (.65 if leftward else .80) or math.dist(point, cloud[:2]) > 6.:
            return None
    previous = old.x
    for t, frame, hits, tap in middle:
        fraction = (t - stamp) / dt
        if not .2 <= fraction <= .8:
            return None
        expected = round(old.x + dx * fraction), round(old.y + dy * fraction)
        # A nearby detected animal or its tap is ambiguous. A detection
        # across the screen is harmless (PL20403 final sweep, frame 81).
        if any(math.dist(h[:2], expected) < 60 for h in hits) or (tap and math.dist(tap, expected) < 80):
            return None
        (a, p), (b, q) = [_match(frame, expected, core, 30) for core in cores]
        if (min(a, b) < .79 or math.dist(p, q) > 5. or math.dist(expected, p) > 27.
                or not (hit.x < p[0] < previous if leftward else previous < p[0] < hit.x)):
            return None
        candidate = old._replace(x=p[0], y=p[1])
        if not _clear(frame, candidate, p):
            return None
        previous = p[0]
    return dx / dt, dy / dt


class CurlHistory:
    """Only for the measured T41 waves. A normal tracked tap always has priority."""

    def __init__(self):
        self.frames = deque(maxlen=3)
        self.wave = None
        self.pair = None

    def observe(self, tracker, image, hits, now, tolerance, wave, tap, observe_only):
        if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
            self.frames.clear()
            self.pair = self.wave = None
            return None
        if self.wave != wave:
            self.frames.clear()
            self.wave = wave
        if self.frames:
            previous = self.frames[-1]
            view = image[150:573:8, ::8]
            if (not .1 <= now - previous[0] <= 1.1
                    or np.count_nonzero(cv2.absdiff(view, previous[1][150:573:8, ::8]).max(axis=2) > 20) < 8):
                self.frames.clear()
        if not tap and not observe_only and len(self.frames) >= 2:
            tap = self._recover(tracker, image, now, tolerance)
        if wave == 4 and getattr(tracker, 'dense', False) and getattr(tracker, 'distant', False):
            # Only PL20403's fourth wave uses dense tracking here. A
            # normal tracked point or a recovered curl has priority.
            if self.pair is None:
                from tasks.explore.minigames.cloud_pair import FencePair

                self.pair = FencePair()
            tap = self.pair.observe(image, now, tolerance, tap, observe_only)
        else:
            self.pair = None
        self.frames.append((now, image.copy(), hits, tap))
        return tap

    def _recover(self, tracker, image, now, tolerance):
        candidates = []
        history = list(self.frames)
        for track in tracker.tracks:
            hit = track.cloud
            if (track.stamp != now or track.attempts or track.blocked or not _eligible(hit)
                    or not _clear(image, hit, hit[:2])):
                continue
            for i, (stamp, first, old_hits, tap) in enumerate(history[:-1]):
                for old in old_hits:
                    if not _eligible(old) or (tap and math.dist(old[:2], tap) < 80):
                        continue
                    if any(h is not old and math.dist(old[:2], h[:2]) < 48 for h in old_hits):
                        continue
                    speed = _path((stamp, first, old), history[i+1:], (now, image), hit, tracker.dense)
                    if speed is None or not _clear(first, old, old[:2]):
                        continue
                    vx, vy = speed
                    lead = min(.45, tolerance / max(1., math.hypot(vx, vy)))
                    point = round(hit.x + lead * vx), round(hit.y + min(.18, lead) * vy)
                    if not _clear(image, hit, point) or any(
                        other is not track and other.stamp == now
                        and math.dist(point, other.predict(lead)) <= max(40, hit.size + other.cloud.size)
                        for other in tracker.tracks
                    ):
                        continue
                    candidates.append((track, point, speed))
        if len(candidates) != 1:
            return None
        track, point, speed = candidates[0]
        track.velocity = speed
        track.tapped_at = now
        track.attempts = 1
        return point


def _eligible(cloud):
    return 80 < cloud.x < 1200 and 256 <= cloud.y <= 488 and 11 <= cloud.size <= 22
