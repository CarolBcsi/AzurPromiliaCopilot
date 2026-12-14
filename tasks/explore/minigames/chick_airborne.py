"""PL10105: check the chick's leaves and two seed lights beside the dark ledge.

These are observations of the transformed scene, never input or score evidence.
"""
import cv2
import numpy as np


def air_state(image):
    """Distinguish spread and folded leaves in the measured view. Abstain during a transition."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    # The dark ledge rules out similarly coloured turf under the chick.
    if np.mean(image[476:535, 585:695].max(axis=2) < 50) < .94:
        return None
    red, green, blue = cv2.split(image[373:493, 548:732].astype(np.int16))
    leaf = (green > 136) & (green - red > 27) & (green - blue > 64) & (red - blue > 25) & (red > 77)
    _, labels, stats, centres = cv2.connectedComponentsWithStats(leaf.astype(np.uint8))
    # A single broad leaf silhouette with a textured, lighter top. Do
    # not infer landing just from the absence of the outstretched pose.
    large = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= 1200) + 1
    if len(large) != 1:
        return None
    idx = large[0]
    x, y, w, h, area = stats[idx].tolist()
    cx, cy = centres[idx]
    if leaf.sum() > area + 320:
        return None
    fill = area / (w * h)
    light = green[labels == idx]
    if not 8. <= light.std() <= 25.:
        return None
    bright = np.mean(light > 170)
    # 12:35:15–22: in the oblique view the folded leaves reach 66–68
    # rows and lean to the right. Reject a broad flap or a partial fold.
    if (64 <= h <= 70 and 66 <= w <= 96 and 1700 <= area <= 2100 and leaf.sum() <= area + 55
            and .30 <= fill <= .40 and .19 <= bright <= .33 and 98 <= cx <= 117 and 53 <= cy <= 62
            and 50 <= x <= 78 and 21 <= y <= 30):
        body = labels[y:y+h, x:x+w] == idx
        top, _, _, base = np.array_split(body, 4)
        if (420 <= top.sum() <= 550 and 370 <= base.sum() <= 560
                and 26 <= np.nonzero(base)[1].mean() - np.nonzero(top)[1].mean() <= 40
                and _oblique_pair(image) is not None):
            return 'grounded'
    if not (89 <= cx <= 110 and 43 <= cy <= 58 and 36 <= x <= 71 and 20 <= y <= 38):
        return None
    # Frames 126–137: two wide wings. Frames 138–141: ambivalent
    # folds. Frames 142–148: narrow, upright leaves at the same point.
    if (86 <= w <= 115 and 36 <= h <= 47 and 1980 <= area <= 2720
            and .51 <= fill <= .65 and .40 <= bright <= .84 and 49 <= cy <= 56):
        return 'airborne'
    if (65 <= w <= 82 and 46 <= h <= 53 and 1400 <= area <= 1700
            and .35 <= fill <= .50 and .19 <= bright <= .34 and 44 <= cy <= 50):
        return 'grounded'
    return None


def _seed_light(image, upper, *, oblique=False):
    """Verify separate white glow and green seed pixels, including their bright vertical extent."""
    if oblique:
        x0, y0, x1, y1 = (612, 118, 720, 224) if upper else (830, 356, 935, 451)
    else:
        x0, y0, x1, y1 = (583, 97, 687, 208) if upper else (798, 350, 902, 434)
    hue, sat, value = cv2.split(cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_RGB2HSV))
    light = value > 134
    white = (value > 204) & (sat < 88)
    green = (hue >= 37) & (hue < 92) & (sat > 75) & (value > 146)
    if upper:
        if not (360 <= light.sum() <= 660 and 125 <= white.sum() <= 310 and 115 <= green.sum() <= 380):
            return None
    elif not (165 <= light.sum() <= 315 and 35 <= white.sum() <= 150 and 48 <= green.sum() <= 160):
        return None
    ys, xs = np.nonzero(light)
    top, bottom = np.percentile(ys, (5, 95))
    width = np.ptp(xs)
    x = x0 + float(np.median(xs))
    y = y0 + float(top + bottom) / 2
    if upper:
        inside = (654 <= x <= 673 and 161 <= y <= 185) if oblique else (622 <= x <= 648 and 139 <= y <= 166)
        if not (17 <= width <= 58 and 39 <= bottom - top <= 54 and inside):
            return None
    else:
        inside = (875 <= x <= 892 and 397 <= y <= 417) if oblique else (836 <= x <= 857 and 383 <= y <= 404)
        if not (15 <= width <= 45 and 26 <= bottom - top <= 37 and inside):
            return None
    # Each light has its own dark surroundings. A single horizontal
    # streak, a scattered effect or two independent lights cannot stand in.
    joined = cv2.morphologyEx(light.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    areas = cv2.connectedComponentsWithStats(joined)[2][1:, cv2.CC_STAT_AREA]
    if np.count_nonzero(areas >= .12 * len(xs)) != 1 or areas.max() < .80 * len(xs):
        return None
    return x, y


def _oblique_pair(image):
    """The upper and right seeds shift by different amounts at 212°."""
    high = _seed_light(image, True, oblique=True)
    side = _seed_light(image, False, oblique=True)
    if high and side and 212 <= side[0] - high[0] <= 226 and 228 <= side[1] - high[1] <= 242:
        return high, side
    return None


def oblique_still(before, after):
    """Corroborate the oblique camera on consecutive spread or consecutive folded views."""
    first, second = _oblique_pair(before), _oblique_pair(after)
    return bool(first and second and all(abs(x - u) <= 5 and abs(y - v) <= 6
                                        for (x, y), (u, v) in zip(first, second)))


def same_height(before, after):
    """Both landmarks stayed nearly level while the chick folded its leaves.

    This is relative visual evidence only. It cannot establish an absolute
    altitude, a pickup, or the presence of a landing surface.
    """
    if air_state(before) != 'airborne' or air_state(after) != 'grounded':
        return False
    first, second = _oblique_pair(before), _oblique_pair(after)
    if first is None and second is None:
        first = [_seed_light(before, upper) for upper in (True, False)]
        second = [_seed_light(after, upper) for upper in (True, False)]
    if not first or not second or not all(first) or not all(second):
        return False
    shifts = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(first, second)]
    (dx, dy), (rx, ry) = shifts
    # The two seeds bob at different apparent scales. At 09:15:58
    # their vertical shifts were a few pixels. Even from the upper
    # extreme of that bob both remained within 19 and 15 pixels.
    return (abs(dx) <= 17. and abs(rx) <= 10. and abs(dx - 2 * rx) <= 9.
            and abs(dy) <= 19. and abs(ry) <= 15. and abs(dy - ry) <= 7.)
