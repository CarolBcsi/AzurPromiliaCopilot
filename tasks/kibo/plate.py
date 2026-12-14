"""
Name plates of wild kibo.

A wild kibo carries a plate above it, on the world HUD and in star-link mode: 「Lv.N」 in a dark box, a round
icon right of it (a white card glyph in a cyan ring) and the name below. The plate keeps its size on the screen
at any distance, the icon is the same on every kibo, so it is found by one template; the body of the kibo is
below the icon, a little to the left (PLATE_BODY, measured on 嘟噜 and 萤萤 at 5-20 m, day and night).

    plates = kibo_plates(self.device.image)
    plates[0].body  # where to put the crosshair
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from alasio.base.image.color import rgb2luma

from assets.kibo.plate.asset import KIBO_PLATE_ICON
from module.base.button import get_button


# The body of a kibo from the centre of the icon of its plate, screen px: measured on 10 labelled frames of
# 嘟噜, 目绒兔 and 萤萤 at 5-20 m, day and night (r4 / r5 sessions): dx -7 to -18, mean -13; dy 30 to 47, mean 38.
# The plate keeps this offset at any distance, the hit cylinder is 0.5 m: ~62 px at 5 m, ~31 at 10 m, ~16 at 20 m
PLATE_BODY = (-13, 38)
# Plates are looked for in this area: the card column, the buttons and the top bar never carry one
PLATE_AREA = (100, 40, 1180, 640)
# The dot of the crosshair in the plain ring looks like the icon (0.66-0.69), a plate is never right on it
CROSSHAIR_DOT = (640, 360)


@dataclass
class KiboPlate:
    # Centre of the icon of the plate
    icon: tuple
    similarity: float

    @property
    def body(self):
        return self.icon[0] + PLATE_BODY[0], self.icon[1] + PLATE_BODY[1]

    def distance(self, point):
        return math.hypot(self.body[0] - point[0], self.body[1] - point[1])

    def __str__(self):
        return f'KiboPlate({self.icon[0]}, {self.icon[1]}, {self.similarity:.2f})'

    __repr__ = __str__


def kibo_plates(image, area=PLATE_AREA, similarity=None):
    """
    Args:
        image: Screenshot, RGB
        area (tuple): (x1, y1, x2, y2) to look in
        similarity (float): None for the similarity of KIBO_PLATE_ICON

    Returns:
        list[KiboPlate]: Best first
    """
    templates = get_button(KIBO_PLATE_ICON).templates
    similarity = templates[0].similarity if similarity is None else similarity
    th, tw = templates[0].image_luma.shape[:2]
    x1, y1, x2, y2 = area
    luma = rgb2luma(image[y1:y2, x1:x2])
    # The icon over a dark scene, the sky, bright grass: the best of the frames
    res = np.max([cv2.matchTemplate(luma, t.image_luma, cv2.TM_CCOEFF_NORMED) for t in templates], axis=0)
    res[~np.isfinite(res)] = -1
    plates = []
    while True:
        _, sim, _, (x, y) = cv2.minMaxLoc(res)
        if sim < similarity:
            break
        res[max(y - 12, 0):y + 13, max(x - 12, 0):x + 13] = -1
        icon = (x + x1 + tw // 2, y + y1 + th // 2)
        if abs(icon[0] - CROSSHAIR_DOT[0]) <= 4 and abs(icon[1] - CROSSHAIR_DOT[1]) <= 4:
            continue
        plates.append(KiboPlate(icon=icon, similarity=round(float(sim), 3)))
    return plates


def has_label(image, plate):
    """
    A plate carries 「Lv.N」 in a dark box left of its icon. A firefly above the PL10222 tent matched the icon at
    0.71 with a flat night sky there (grey std 2.3); real plates measured 28-48, near or far, day or night.
    """
    x, y = plate.icon
    if getattr(image, 'shape', None) is None or x < 44 or y < 6:
        return True
    level = cv2.cvtColor(np.ascontiguousarray(image[y - 6:y + 6, x - 44:x - 10]), cv2.COLOR_RGB2GRAY)
    return level.size == 0 or float(level.std()) >= 12.
