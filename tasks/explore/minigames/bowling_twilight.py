"""Verify the six warm-lit rims at PL20203 without loosening the blue-band detector."""
from itertools import combinations

import cv2
import numpy as np


def _stripes(image):
    # 19:04:49. The dark band is warmer than the grass at sunset.
    # Both bright metal edges still span at least 12 adjacent pixels.
    gray = cv2.cvtColor(image[298:350, 260:1020], cv2.COLOR_RGB2GRAY)
    rows = cv2.blur(gray.astype(np.float32), (12, 1))
    top = np.maximum(rows[1:-7], rows[2:-6])
    bottom = np.maximum(rows[6:-2], rows[7:-1])
    contrast = np.minimum(top, bottom) - rows[4:-4]
    peaks = (contrast >= 44) & (contrast == cv2.dilate(contrast, np.ones((11, 25), np.uint8)))
    if not 6 <= np.count_nonzero(peaks) <= 24:
        return []
    bands = []
    for v, u in zip(*np.where(peaks)):
        x, y = 260 + int(u), 302 + int(v)
        red, green, blue = np.median(image[y-3:y+4, x-7:x+7], axis=1).T
        if (45 <= green[3] <= 95 and -29 <= blue[3] - red[3] <= 2 and -13 <= green[3] - red[3] <= 8
                and min(max(green[:2]), max(green[-2:])) - green[3] >= 42):
            bands.append((x, y))
    return bands


def _match(image, x, y, templates):
    # The brightest point often lies on the left end of a rim. Measure
    # the centre independently before fitting the two triangles.
    crop = cv2.cvtColor(image[y-7:y+8, x-28:x+29], cv2.COLOR_RGB2GRAY)
    matches = []
    for tile in templates:
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(crop, tile, cv2.TM_CCOEFF_NORMED))
        matches.append((score, x + u + tile.shape[1] // 2 - 28, y + v + tile.shape[0] // 2 - 7))
    score, x, y = max(matches)
    return x, y, score


def twilight_pose(layout, image):
    from tasks.explore.minigames.bowling import _night_rim
    from tasks.explore.minigames.bowling_pasture import _pose

    bands = _stripes(image)
    if not 6 <= len(bands) <= 9:
        return None
    grass, fence = _night_rim(20203), _night_rim(20095)
    if grass is None or fence is None:
        return None
    templates = [cv2.resize(rim[0], size, interpolation=cv2.INTER_CUBIC)
                 for rim, size in ((grass, (28, 8)), (grass, (36, 9)), (fence, (34, 9)))]
    # Adjacent equal maxima may describe the same rim. Reject a seventh
    # distinct reading, weak anchors, or a fit that discards any barrel.
    hits = {}
    for x, y in bands:
        u, v, score = _match(image, x, y, templates)
        hits[u, v] = max(score, hits.get((u, v), 0.))
    if len(hits) != 6 or min(hits.values()) < .46:
        return None
    rims = [(x, y, score) for (x, y), score in hits.items()]
    if not any(93 <= abs(a - b) <= 180 and min(s, t) >= .72 and max(s, t) >= .80
               for (a, _, s), (b, _, t) in combinations(rims, 2)):
        return None
    pose = _pose(layout, rims)
    if pose and len(pose[1]) == 6 and abs(pose[0]) <= 20.:
        return pose
    return None
