"""Fit the two pasture triangles when wheat obscures the barrel faces in daylight."""
import math

import cv2
import numpy as np


# Centres in the 21:53:36 view. Each rim is then measured again and
# must independently fit its depth and angle in the board's 3D layout.
RIMS = (
    (574, 327, 36, 9, .72),
    (580, 317, 24, 8, .70),
    (610, 325, 24, 10, .48),
    (693, 325, 21, 11, .80),
    (726, 317, 32, 7, .51),
    (736, 328, 30, 10, .51),
)


def _pasture(image, offset):
    """Look for the broken rail to the right, two separate west posts and the intervening straw."""
    rgb = image[301:409, 365+offset:927+offset].astype(np.int16)
    r, g, b = cv2.split(rgb)
    straw = (r > 160) & (r-g > 15) & (g-b > 17)
    if not (.61 <= straw[40:97, 152:405].mean() <= .94
            and .42 <= straw[31:72, :167].mean() <= .82
            and .42 <= straw[31:72, 397:].mean() <= .82):
        return False
    dark = ((r < 75) & (g < 66) & (b < 53)).astype(np.uint8)
    posts = cv2.morphologyEx(dark[:, :167], cv2.MORPH_OPEN, np.ones((14, 1), np.uint8))
    components = cv2.connectedComponentsWithStats(posts)[2][1:].tolist()
    xs = [x for x, y, w, h, area in components if 39 <= y <= 60 and 4 <= w <= 13 and 30 <= h <= 55 and area >= 120]
    if len(xs) != 2 or not 27 <= abs(xs[0] - xs[1]) <= 55:
        return False
    rails = cv2.morphologyEx(dark[:, 385:], cv2.MORPH_OPEN, np.ones((1, 9), np.uint8))
    components = cv2.connectedComponentsWithStats(rails)[2][1:].tolist()
    return any(12 <= y <= 29 and 32 <= w <= 104 and 3 <= h <= 10 and area >= 90
               for _, y, w, h, area in components)


def daylight_pose(layout, image, *, after_turn):
    """Use one unambiguous bright rim to register a scene, then verify every barrel."""
    from tasks.explore.minigames.bowling import _night_rim
    from tasks.explore.minigames.bowling_pasture import _pose

    if not layout or getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    grass, fence = _night_rim(20203), _night_rim(20095)
    if grass is None or fence is None:
        return None
    gray = cv2.cvtColor(image[300:347, 522:846], cv2.COLOR_RGB2GRAY)
    offset = None
    hits = []
    for i in (3, 0, 1, 2, 4, 5):
        x, y, w, h, minimum = RIMS[i]
        source = fence if i in (2, 3) else grass
        tile = cv2.resize(source[0], (w, h), interpolation=cv2.INTER_LINEAR)
        if offset is None:
            # Inspect the shoulders outside the expected pan as well.
            # A second strong candidate there makes registration ambiguous.
            left, right = (24, 108) if after_turn else (-32, 32)
        else:
            left, right = offset-8, offset+8
        u, v = x + left - w//2, y - 2 - h//2
        region = gray[v-300:v-300+h+4, u-522:u-522+w+right-left]
        scores = cv2.matchTemplate(region, tile, cv2.TM_CCOEFF_NORMED)
        _, score, _, (dx, dy) = cv2.minMaxLoc(scores)
        if score < minimum:
            return None
        if offset is None:
            offset = left + dx
            if not (46 <= offset <= 81 if after_turn else -9 <= offset <= 9):
                return None
            if not _pasture(image, offset) or np.any(scores[:, np.abs(np.arange(scores.shape[1])-dx) > 5] >= minimum):
                return None
        elif abs(left + dx - offset) > 4:
            return None
        hits.append((x + left + dx, y + dy - 2, score))
    pose = _pose(layout, hits)
    if not pose or len(pose[1]) != 6:
        return None
    # A translated copy of the scene must agree with the independent
    # angular fit. The first sighting can request one small pan only.
    yaw, _ = pose
    if abs(yaw + 1.45 + math.degrees(math.atan2(offset, 525.))) > .75:
        return None
    return pose
