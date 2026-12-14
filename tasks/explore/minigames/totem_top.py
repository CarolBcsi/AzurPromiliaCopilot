"""Use the visible top of the current tower to refine an already approved right-side release."""
import math
import time
from collections import deque

import cv2
import numpy as np

from module.base.lang import game_lang


def _locate(gray, patch, top, bottom, threshold):
    """Reject weak peaks and a second plausible carving in the same height band."""
    h, w = patch.shape
    low, high, _, _ = cv2.minMaxLoc(patch)
    if high - low < 16:
        return None
    region = gray[top-470:bottom-470]
    matches = cv2.matchTemplate(region, patch, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(matches)
    if score < threshold:
        return None
    matches[max(y-7, 0):y+8, max(x-10, 0):x+11] = -1.
    if cv2.minMaxLoc(matches)[1] > score - .055:
        return None
    return x + 482 + w // 2, y + top


def _top(gray, initial, carvings):
    # The first block is a flat-topped carving. Match its central
    # relief rather than the grass behind its outline.
    flat = _locate(gray, initial, 510, 625, .92)
    if flat and 519 <= flat[1] <= 531:
        return flat
    # An owl has a different relief. Use two agreeing patches from
    # the same sculpture seen earlier under the carrier in this run.
    candidates = []
    for face, belly in reversed(carvings):
        a = _locate(gray, face, 515, 627, .81)
        if a is None:
            continue
        b = _locate(gray, belly, 533, 634, .85)
        if b and abs(a[0] - b[0]) <= 4 and abs(a[1] + 18 - b[1]) <= 4:
            candidates.append(a)
    if not candidates or any(math.dist(a, candidates[0]) > 9. for a in candidates[1:]):
        return None
    return candidates[0]


def _shift(left, right, delay):
    if (left is None or right is None or math.dist(left, right) > 5.
            or not all(545 <= p[0] <= 625 for p in (left, right))):
        return delay
    # Same 3.9s figure eight as the ordinary release. When the bird
    # returns from the right, a tower left of centre is reached later.
    # Limit the adjustment for the drop's momentum and tower sway.
    offset = 645. - (left[0] + right[0]) / 2.
    shift = math.asin(offset / 191.) * 3.9 / (2 * math.pi)
    return min(.52, delay + min(.12, shift))


class TowerTop:
    """Per-attempt visual references only. Never infer a score from the throw counter."""

    def __init__(self):
        self.initial = self.last = None
        self.carvings = deque(maxlen=6)

    @classmethod
    def for_board(cls, spec):
        if (game_lang() != 'cn' or spec.type != 16 or spec.plane != 100000
                or spec.id not in (10223, 10224)):
            return None
        params = spec.parsed_params()
        if ((params.get('TargetMaxCount'), params.get('JengaArchiveName')) != {
                10223: ('17', 'TestDieDieLe_6'), 10224: ('14', 'TestDieDieLe_7'),
        }[spec.id] or params.get('CameraUpHeight') != '0.35' or params.get('SculptureCreateHeight') != '0.7'):
            return None
        return cls()

    def observe(self, image, count, previous, sample, interval, delay):
        """Only change the delay of a valid pair, never create a new opportunity to tap."""
        last, self.last = self.last, None
        if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
            return delay
        started = time.perf_counter()
        t, x, y = sample
        gray = cv2.cvtColor(image[470:640, 482:795], cv2.COLOR_RGB2GRAY)
        # A stationary tower can be pixel-identical on successive
        # frames. Check freshness on the moving carrier instead.
        motion = image[24:262:4, 385:890:4].copy()
        self.last = sample, gray, motion
        if delay is None:
            return None
        if (last and last[0] == previous and .09 <= t - previous[0] <= .95
                and np.count_nonzero(cv2.absdiff(motion, last[2]).max(axis=2) > 20) >= 16):
            if count == 0:
                # The base is centred at x=647, y=525 in both views.
                base = gray[55:139, 145:185].copy()
                match = _locate(last[1], base, 510, 625, .93)
                if match is not None and math.dist(match, (647, 525)) <= 2.:
                    self.initial = base
            elif (self.initial is not None and .20 <= interval <= .32 and .10 <= delay <= .46
                  and 825 <= x <= 840 and 78 <= y <= 140 and 775 <= previous[1] <= x
                  and 12 <= y - previous[2] <= 82 and .15 <= t - previous[0] <= .42):
                revised = _shift(_top(last[1], self.initial, self.carvings),
                                 _top(gray, self.initial, self.carvings), delay)
                if revised > delay:
                    # The correction includes the time spent matching
                    # both frames. Do not add that cost to the wait.
                    delay = max(delay, revised - (time.perf_counter() - started))
        if 426 <= x <= 870 and 25 <= y <= 210:
            tile = cv2.cvtColor(image[y+42:y+115, x-28:x+28], cv2.COLOR_RGB2GRAY)
            self.carvings.append((tile[:66], tile[18:, 2:-2]))
        self.last = None
        return delay
