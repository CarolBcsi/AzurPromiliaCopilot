"""Veto a backwards lead on the lower bank during the last PL20406 camera turn."""
import cv2
import numpy as np

from module.base.lang import game_lang


def unsafe_bank_turn(image, cloud, velocity, point):
    """Reject the proposed point only. Do not shift it or mark the animal as tapped."""
    from tasks.explore.minigames.count_cloud import _wool_mask

    x, y = point
    if (game_lang() != 'cn' or getattr(image, 'shape', None) != (720, 1280, 3)
            or image.dtype != np.uint8 or not (45 < x < 640 and 393 <= y <= 505)
            or velocity[0] >= 0 or cloud.x - x < 10):
        return False
    # Use the same fleece mask as the tracker. Inspect just the part
    # of the bank surrounding the candidate, well clear of the HUD.
    left = max(0, x - 125)
    crop = image[:571, left:x+189]
    wool = _wool_mask(*cv2.split(crop), overhead=False, daylight=False)
    kernel = np.ones((6, 6), np.uint8)
    blobs = cv2.morphologyEx(wool[310:], cv2.MORPH_CLOSE, kernel)
    blobs = cv2.morphologyEx(blobs, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(blobs)
    for (u, v, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:].tolist()):
        u, v, cx, cy = u + left, v + 310, cx + left, cy + 310
        if not (u <= cloud.x < u+w and v <= cloud.y < v+h and abs(cy-y) <= 27.):
            continue
        # 14:38:11: the horn and back exchanged places in the track.
        # The 193x96 fleece moved right but the tap led left of its
        # centre by 27 px. The successful 11:28 and 12:14 edge taps
        # were both to the right of their smaller clipped silhouettes.
        if (u <= 10 and w >= 155 and h >= 72 and area >= 8500
                and cx - x >= 14 and u+w - x >= 80):
            return True
        # 14:38:13: a second curl turned upwards on the bend. Its
        # predicted tap was 11 px outside the 55x60 silhouette in
        # almost bare grass, 40 px to the left of the fleece centre.
        if (38 <= w <= 80 and 40 <= h <= 78 and 1200 <= area <= 3700
                and 3 <= u - x <= 24 and cx - x >= 28
                and wool[y-10:y+11, x-left-10:x-left+11].mean() < .28):
            return True
    return False
