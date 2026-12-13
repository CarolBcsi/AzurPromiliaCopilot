"""Verify the shaded left horn of a nearby turning ram on PL20403's opening rail."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang


def _ribbon_and_fleece(image, x, y):
    r, g, b = np.moveaxis(image[y-48:y+48, x-48:x+48].astype(np.int16), 2, 0)
    wool = ((r >= 205) & (g >= 180) & (b >= 155) & (r >= g) & (r - g <= 32) & (g - b <= 45))
    if wool.mean() < .67 or wool.reshape(2, 48, 2, 48).mean(axis=(1, 3)).min() < .45:
        return False
    ribbon = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ribbon)
    return any(48 <= u <= 74 and 64 <= v <= 84 and 5 <= w <= 20 and 9 <= h <= 26 and 35 <= area <= 160
               for u, v, w, h, area in stats[1:].tolist())


def verified_horn(image, cloud, hits, patch, labels, label, box):
    """Reclassify just one component. The tracker still owns the two-view and click decisions."""
    from tasks.explore.minigames.count_cloud import _bank_star, _crowded, _sunlit_bank

    x, y, w, h, area = box
    if (game_lang() != 'cn' or getattr(image, 'shape', None) != (720, 1280, 3)
            or not 29 <= cloud.size <= 39 or not 100 <= cloud.x <= 1180 or not 300 <= cloud.y <= 400
            or not 13 <= w <= 20 or not 15 <= h <= 24 or not 120 <= area <= 220
            or not .47 < area / (w*h) <= .67 or x < 3 or y < 3
            or x + w + 3 > patch.shape[1] or y + h + 3 > patch.shape[0]):
        return False
    # 07:01: the same dark patch stayed 43–48px left and 32–37px
    # above the body as it moved from (683,357) through (600,351).
    if (not 36 <= patch.shape[1] / 2 - x - w / 2 <= 52
            or not 26 <= patch.shape[0] + 5 - y - h / 2 <= 45
            or not any(other is cloud for other in hits)
            or any(other is not cloud and math.dist(other[:2], cloud[:2]) <= 95. for other in hits)):
        return False
    pixels = patch[y:y+h, x:x+w][labels[y:y+h, x:x+w] == label]
    r, g, b = np.median(pixels, axis=0)
    if (not 218 <= r <= 232 or not 185 <= g <= 205 or not 150 <= b <= 170 or r - g > 34
            or np.count_nonzero(pixels[:, 0] >= 239) > .25 * area):
        return False
    # A clipped star can leave too few pixels for the ordinary shape
    # test. Any saturated orange remnant in the whole patch vetoes this exception.
    red, green, blue = np.moveaxis(patch.astype(np.int16), 2, 0)
    if np.any((red > 237) & (green > 148) & (green <= 215) & (blue >= 72) & (blue < 150)
              & (red - green > 32) & (green - blue >= 35)):
        return False
    # Include the component itself because a pale rim can merge with
    # the shaded pixels after compression.
    border = patch[y-2:y+h+2, x-2:x+w+2]
    rim = cv2.inRange(border, (248, 204, 140), (255, 255, 255))
    return (cv2.countNonZero(rim) <= 5 and _sunlit_bank(*np.moveaxis(image, 2, 0))
            and _ribbon_and_fleece(image, cloud.x, cloud.y) and not _bank_star(image, cloud)
            and not _crowded(image, cloud, cloud[:2]))
