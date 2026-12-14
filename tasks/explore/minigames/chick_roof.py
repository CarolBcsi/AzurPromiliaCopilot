"""Verify the PL20010 transition from flight to a stationary chick on the lower roof."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def roof_stack(spec, target, remaining, height, total):
    """Only the untouched middle and top seeds after the first four real pickups."""
    if (spec.id != 20010 or spec.type != 5 or spec.plane != 101000 or game_lang() != 'cn'
            or spec != minigame_spec(20010) or total != 26 or len(remaining) != 22 or height != 209.799
            or target != (672.389, 491.563, 212.901)):
        return False
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    return (len(layout) == len(set(layout)) == total and layout[10] == target
            and layout[11] == (*target[:2], 215.631) and sorted(remaining) == sorted(layout[:6] + layout[10:]))


def _light(image, band):
    """Both the luminous edge and three sections of the narrow green seed must be visible."""
    y0, y1 = ((82, 182), (187, 266), (267, 366))[band]
    hue, sat, value = cv2.split(cv2.cvtColor(image[y0:y1, 605:703], cv2.COLOR_RGB2HSV))
    green = (hue >= 37) & (hue <= 86) & (sat >= 65) & (value >= 161)
    if not 135 <= green.sum() <= 370:
        return None
    ys, xs = np.nonzero(green)
    x = int(np.median(xs))
    y = (ys.min() + ys.max()) / 2. + y0
    if (not 633 <= x + 605 <= 661 or not 11 <= np.ptp(xs) <= 42 or not 36 <= np.ptp(ys) <= 54
            or min(part.sum() for part in np.array_split(green[ys.min():ys.max()+1], 3)) < 26):
        return None
    white = ((value > 204) & (sat < 88))[:, x-20:x+21]
    if not 120 <= white.sum() <= 340 or not 36 <= np.ptp(np.nonzero(white)[0]) <= 56:
        return None
    return x + 605, float(y)


def _pose(image, folded):
    """Reject the intermediate sideways rolls even when the lower light has already moved."""
    body = image[385:565, 510:760]
    r, g, b = cv2.split(body.astype(np.int16))
    leaf = (g > 115) & (g-r > 18) & (g-b > 60) & (r > 72)
    white = (body.min(axis=2) > 145) & (np.ptp(body, axis=2) < 50)
    if (not 2950 <= leaf.sum() <= 5500 or leaf[120:].sum() > 25
            or not 4700 <= white.sum() <= 6600 or not 14. <= g[leaf].std() <= 27.):
        return False
    left, right = np.percentile(np.nonzero(leaf)[1], (2, 98))
    cy = np.nonzero(white)[0].mean()
    _, labels, stats, centres = cv2.connectedComponentsWithStats(white.astype(np.uint8))
    idx = np.argmax(stats[1:, 4]) + 1
    x, _, w, h, area = stats[idx].tolist()
    if (not 4900 <= area <= 5900 or not 73 <= h <= 101 or not 121. <= centres[idx, 0] <= 133.
            or not 11. <= g[labels == idx].std() <= 20.):
        return False
    upper, middle, lower = (_light(image, i) for i in range(3))
    if folded:
        # 12:46:35–42: the lower seed rose from y315 to y230 as the
        # camera dropped. The near white plumage now starts at x586.
        return bool(middle and not upper and not lower and 637 <= middle[0] <= 648 and 225 <= middle[1] <= 235
                    and 73 <= x <= 83 and 94 <= w <= 104 and 87 <= cy <= 93 and white.sum() - area >= 850
                    and 36 <= left <= 54 and 132 <= right <= 175 and 900 <= leaf[30:60].sum() <= 1580)
    return bool(upper and lower and not middle and abs(upper[0] - lower[0]) <= 6
                and 113 <= upper[1] <= 133 and 303 <= lower[1] <= 329 and 184 <= lower[1] - upper[1] <= 202
                and 57 <= x <= 68 and 107 <= w <= 119 and 99 <= cy <= 106 and white.sum() - area <= 290
                and 48 <= left <= 68 and 161 <= right <= 201 and 1940 <= leaf[30:60].sum() <= 3350)


def _aligned(before, after, *, falling=False, folded=False):
    """Match the distant skyline and the right eave independently across the two images."""
    for near, (x, y, w, h) in enumerate(((425, 187, 115, 98), (730, 495, 95, 100))):
        patch = before[y:y+h, x:x+w]
        if patch.std() < (18. if near else 5.):
            return False
        # At 12:46:33 the eave shifted up 63–73 px but the horizon
        # only moved 5 px. A camera pan cannot replace that parallax.
        view = after[y-94:y+h+28, x-20:x+w+20]
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(view, patch, cv2.TM_CCOEFF_NORMED))
        dx, dy = u-20, v-94
        if falling:
            if near:
                if not (score >= .77 and -11 <= dx <= 5 and -83 <= dy <= -55):
                    return False
            elif not (score >= .87 and abs(dx) <= 3 and -8 <= dy <= -3):
                return False
        elif (score < .90 or abs(dx) > (8 if near and not folded else 3)
              or abs(dy) > (19 if near and not folded else 3)):
            return False
    return True


def _pair(first, second, before, after, *, folded):
    if (game_lang() != 'cn'
            or any(getattr(im, 'shape', None) != (720, 1280, 3) or im.dtype != np.uint8
                   for im in (before, after))):
        return False
    for fix in (first, second):
        if (not fix or not fix.local or fix.plane != 101000 or fix.position is None or fix.camera is None
                or not (fix.similarity >= .92 and fix.inlier >= .54)
                or not all(map(math.isfinite, (*fix.position, fix.camera)))
                or math.dist(fix.position, (671.9, 492.02)) > .18):
            return False
    # One minimap cone can flip to 336° or 45°. Still require an
    # independent reading of 127° and both fixed landmarks in this pair.
    if (math.dist(first.position, second.position) > .12
            or not any(abs(angle_diff(fix.camera, 127.)) <= 5. for fix in (first, second))):
        return False
    delta = cv2.absdiff(before[385:565, 510:760], after[385:565, 510:760])
    return (np.count_nonzero(delta.max(axis=2) > 20) >= 300 and _pose(before, folded) and _pose(after, folded)
            and _aligned(cv2.cvtColor(before, cv2.COLOR_RGB2GRAY), cv2.cvtColor(after, cv2.COLOR_RGB2GRAY),
                         folded=folded))


def roof_view(first, second, before, after):
    """The controller must already have two active 4/26 frames. No action or pickup is inferred."""
    if _pair(first, second, before, after, folded=False):
        return second.position, cv2.cvtColor(after, cv2.COLOR_RGB2GRAY)
    return None


def landed_on_roof(takeoff, first, second, before, after):
    """Only a matching pair after the fold permits one further lift at the same column."""
    return bool(takeoff and _pair(first, second, before, after, folded=True)
                and all(math.dist(fix.position, takeoff[0]) <= .15 for fix in (first, second))
                and all(_aligned(takeoff[1], cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), falling=True)
                        for im in (before, after)))
