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
    if (leaf.sum() > area + 320 or not 89 <= cx <= 110 or not 43 <= cy <= 58
            or not 36 <= x <= 71 or not 20 <= y <= 38):
        return None
    fill = area / (w * h)
    light = green[labels == idx]
    if not 8. <= light.std() <= 25.:
        return None
    bright = np.mean(light > 170)
    # Frames 126–137: two wide wings. Frames 138–141: ambivalent
    # folds. Frames 142–148: narrow, upright leaves at the same point.
    if (86 <= w <= 115 and 36 <= h <= 47 and 1980 <= area <= 2720
            and .51 <= fill <= .65 and .40 <= bright <= .84 and 49 <= cy <= 56):
        return 'airborne'
    if (65 <= w <= 82 and 46 <= h <= 53 and 1400 <= area <= 1700
            and .35 <= fill <= .50 and .19 <= bright <= .34 and 44 <= cy <= 50):
        return 'grounded'
    return None


def _seed_light(image, upper):
    """Verify separate white glow and green seed pixels, including their bright vertical extent."""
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
        if not (17 <= width <= 58 and 39 <= bottom - top <= 54 and 622 <= x <= 648 and 139 <= y <= 166):
            return None
    elif not (15 <= width <= 45 and 26 <= bottom - top <= 37 and 836 <= x <= 857 and 383 <= y <= 404):
        return None
    # Each light has its own dark surroundings. A single horizontal
    # streak, a scattered effect or two independent lights cannot stand in.
    joined = cv2.morphologyEx(light.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    areas = cv2.connectedComponentsWithStats(joined)[2][1:, cv2.CC_STAT_AREA]
    if np.count_nonzero(areas >= .12 * len(xs)) != 1 or areas.max() < .80 * len(xs):
        return None
    return x, y


def same_height(before, after):
    """Both landmarks stayed nearly level while the chick folded its leaves.

    This is relative visual evidence only. It cannot establish an absolute
    altitude, a pickup, or the presence of a landing surface.
    """
    if air_state(before) != 'airborne' or air_state(after) != 'grounded':
        return False
    shifts = []
    for upper in (True, False):
        a, b = _seed_light(before, upper), _seed_light(after, upper)
        if a is None or b is None:
            return False
        shifts.append((b[0] - a[0], b[1] - a[1]))
    (dx, dy), (rx, ry) = shifts
    # The two seeds bob at different apparent scales. At 09:15:58
    # their vertical shifts were a few pixels. Even from the upper
    # extreme of that bob both remained within 19 and 15 pixels.
    return (abs(dx) <= 17. and abs(rx) <= 10. and abs(dx - 2 * rx) <= 9.
            and abs(dy) <= 19. and abs(ry) <= 15. and abs(dy - ry) <= 7.)
