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


def _foreground(image, hits):
    """Track a large foreground ram whose star lies beyond the generic horn crop."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    front = [p for p in hits if 28 <= p.size <= 33 and p.confidence >= .77
             and 280 <= p.x <= 510 and 343 <= p.y <= 385]
    if not front:
        return None
    pair = sorted(_stars(image))
    if len(pair) != 2:
        return None
    (x, y, large), (u, v, small) = pair
    if (not 20 <= large <= 26 or not 11 <= small <= 16
            or not 95 <= u-x <= 166 or not 16 <= y-v <= 43):
        return None
    near = [p for p in front if 44 <= x-p.x <= 77 and 60 <= p.y-y <= 85]
    return (near[0], (x, y), (u, v)) if len(near) == 1 else None


def _marked_again(old, current, now, tap):
    # 19:34:50. As the animal turns, the orange star moves 70 px
    # right and 77 px above its horn. Require two independently
    # visible stars moving with the ram before vetoing the tap.
    if not old or not current or math.dist(current[0][:2], tap) > 40.:
        return False
    dt = now - old[0]
    dx = [p[0] - q[0] for p, q in zip(current, old[1])]
    dy = [p[1] - q[1] for p, q in zip(current, old[1])]
    return (.25 <= dt <= .85 and all(-207. <= d / dt <= -45. for d in dx)
            and abs(dx[0] - dx[1]) <= 18 and abs(dx[1] - dx[2]) <= 30
            and max(map(abs, dy)) <= 16 and abs(dy[0] - dy[1]) <= 12)


def _low_horn(image, hits):
    """A smaller curl below the same scored foreground star at the left edge."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    front = [p for p in hits if 16 <= p.size <= 19 and p.confidence >= .73
             and 142 <= p.x <= 266 and 379 <= p.y <= 406]
    if len(front) != 1:
        return None
    hit = front[0]
    stars = list(_stars(image))
    own = [(u, v) for u, v, w in stars if 22 <= w <= 27
           and 43 <= u-hit.x <= 65 and 68 <= hit.y-v <= 86]
    if len(own) != 1:
        return None
    x, y = own[0]
    right = [(u, v) for u, v, w in stars if 12 <= w <= 17 and 185 <= u-x <= 258 and 27 <= y-v <= 57]
    horns = [p for p in hits if 21 <= p.size <= 31 and p.confidence >= .81
             and 215 <= p.x-hit.x <= 289 and 55 <= hit.y-p.y <= 87]
    if len(right) != 1 or len(horns) != 1 or not 16 <= right[0][0]-horns[0].x <= 38:
        return None
    return hit, own[0], right[0], horns[0]


def _low_repeat(previous, current, now, tap):
    # 21:27:39: the 17px curl moved 80px beside its own star
    # (291,318) -> (210,315). A second marked sheep moved 40px.
    if not previous or not current or math.dist(tap, current[0][:2]) > 44.:
        return False
    dt = now-previous[0]
    dx = [p[0]-q[0] for p, q in zip(current, previous[1])]
    dy = [p[1]-q[1] for p, q in zip(current, previous[1])]
    return (.23 <= dt <= .61 and all(-245. <= d/dt <= -135. for d in dx[:2])
            and all(-159. <= d/dt <= -65. for d in dx[2:]) and dx[2]-dx[0] >= 16
            and abs(dx[0]-dx[1]) <= 10 and abs(dx[2]-dx[3]) <= 14
            and max(map(abs, dy)) <= 16 and abs(dy[0]-dy[1]) <= 8)


class BetweenStars:
    """One supplementary opportunity and a check for a repeated tap on a marked ram."""

    def __init__(self):
        self.previous = None
        self.foreground = None
        self.low = None
        self.used = False

    def reset(self):
        self.previous = self.foreground = self.low = None

    def observe(self, image, hits, now, tap, observe_only):
        from tasks.explore.minigames.count_cloud import _crowded

        old, self.previous = self.previous, None
        last, self.foreground = self.foreground, None
        prior, self.low = self.low, None
        if game_lang() != 'cn':
            return tap
        edge = _low_horn(image, hits)
        if edge:
            self.low = now, edge
            if tap and _low_repeat(prior, edge, now, tap):
                return None
        front = _foreground(image, hits)
        if front:
            self.foreground = now, front
            if tap and _marked_again(last, front, now, tap):
                return None
        if self.used:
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
