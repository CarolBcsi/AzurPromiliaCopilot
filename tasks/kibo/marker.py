"""
The marker of a special kibo on the world HUD: near a 异色 / 闪光 / 星彩 kibo the game draws the coloured kibo figure of
the big map's special markers, the distance below it (「38m」), at the kibo, or at the edge of the screen with a green
arrow pointing to it, the way it does for a chest (tasks/chest/indicator.py). It is the same for every kind; a kibo
with the marker and no tag in its name is a 闪光 one.

Known from: the owner (「就和宝箱、蛋之类的一样」, picture confirmed 12-22) and pictures of two player guides, which is
where the size comes from. No frame of our own yet: tests put the client's texture on real frames.

Range: 35 m on foot (world_area_unit_define 100, a circle of 35 m; GAME_MAIN_SCREEN_SPECIAL_KIBO_HUD_RANGE 35|10).
Riding, the game searches 100 m around when getting on and about every 15 s [players' guides, not checked by us].
"""
import math
import os
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from alasio.ext import env
from alasio.logger import logger

from module.ocr.ocr import Digit
from tasks.chest.indicator import CAMERA_FOV, DISTANCE_OFFSET, SCREEN_CENTRE_X, arrow_side

# UI/Icon/MapNode/tex_icon_mapnode_specialqibo.png, the big map's markers 9901-9905 use it too
MARKER_ICON = 'assets/map/icons/d3f6505dda21b1ab.webp'
# Sizes of the icon on the 1280x720 screen as a share of the texture. 0.39-0.41 in the guides' pictures; 0.43 is the
# 70 px icon of the chest's HUD point, the class that draws both
MARKER_SCALES = (0.38, 0.405, 0.43, 0.46)
# First pass at half size on (red + blue) / 2 - green, where the figure stands out: candidates above this
FIRST_SCALE = 0.42
FIRST_SIMILARITY = 0.70
FIRST_CANDIDATES = 8
# Second pass in colour at full size. Texture on 2500 real frames: see tests/kibo/test_marker.py
MARKER_SIMILARITY = 0.65
# HUD drawn over the marker, and the icons that are always there
MARKER_MASKS = ((0, 0, 245, 205),)
# Metres on foot within which the marker shows
MARKER_RANGE = 35.


@dataclass
class SpecialMarker:
    # Screen centre of the figure
    point: tuple
    # Metres to the kibo, 0 if unreadable
    distance: int
    # Where the arrow points: 'left', 'right', 'up', 'down', '' if the kibo is on screen
    side: str = ''
    similarity: float = 0.

    def __str__(self):
        side = f', {self.side}' if self.side else ''
        return (f'SpecialMarker(({self.point[0]:.0f}, {self.point[1]:.0f}), {self.distance}m{side}, '
                f'{self.similarity:.2f})')

    __repr__ = __str__


def _contrast(image):
    image = image.astype(np.float32)
    return (image[..., 0] + image[..., 2]) / 2 - image[..., 1]


@lru_cache(maxsize=None)
def marker_template(scale):
    """
    Returns:
        tuple[np.ndarray, np.ndarray]: The figure in RGB at a scale of the texture, and its opaque pixels (float mask)
    """
    icon = cv2.imread(os.path.join(str(env.PROJECT_ROOT), MARKER_ICON), cv2.IMREAD_UNCHANGED)
    icon = cv2.cvtColor(icon, cv2.COLOR_BGRA2RGBA)
    alpha = icon[..., 3:4].astype(np.float32) / 255
    colour = cv2.resize(icon[..., :3] * alpha, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(alpha, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    colour = np.clip(colour / np.maximum(alpha[..., None], 1e-3), 0, 255).astype(np.uint8)
    return colour, (alpha > 0.9).astype(np.float32)


@lru_cache(maxsize=None)
def _first_template():
    colour, mask = marker_template(FIRST_SCALE / 2)
    return _contrast(colour), mask


def _match(image, template, mask):
    result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED, mask=mask)
    # Flat windows divide by zero
    result[~np.isfinite(result) | (result > 1.01)] = 0.
    return result


def _candidates(image):
    template, mask = _first_template()
    small = _contrast(cv2.resize(image, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
    result = _match(small, template, mask)
    for _ in range(FIRST_CANDIDATES):
        _, score, _, (x, y) = cv2.minMaxLoc(result)
        if score < FIRST_SIMILARITY:
            return
        result[max(0, y - 6):y + 7, max(0, x - 6):x + 7] = 0
        yield 2 * x, 2 * y


def special_markers(image):
    """
    Args:
        image (np.ndarray): World HUD, RGB 1280x720

    Returns:
        list[SpecialMarker]: Best match first
    """
    found = []
    for x, y in _candidates(image):
        x0, y0 = max(0, x - 6), max(0, y - 6)
        window = image[y0:y0 + 54, x0:x0 + 48]
        best = None
        for scale in MARKER_SCALES:
            template, mask = marker_template(scale)
            h, w = template.shape[:2]
            if window.shape[0] < h or window.shape[1] < w:
                continue
            _, score, _, (dx, dy) = cv2.minMaxLoc(_match(window, template, mask))
            if best is None or score > best[0]:
                best = (score, (x0 + dx + w / 2, y0 + dy + h / 2))
        if best is None or best[0] < MARKER_SIMILARITY:
            continue
        score, point = best
        if any(x1 <= point[0] <= x2 and y1 <= point[1] <= y2 for x1, y1, x2, y2 in MARKER_MASKS):
            continue
        if any(math.dist(point, other.point) < 20 for other in found):
            continue
        dx1, dy1, dx2, dy2 = DISTANCE_OFFSET
        area = (int(point[0] + dx1), int(point[1] + dy1), int(point[0] + dx2), int(point[1] + dy2))
        distance = Digit(area, name='OCR_SPECIAL_DISTANCE').ocr_single_line(image)
        found.append(SpecialMarker(point=point, distance=distance, side=arrow_side(image, point), similarity=score))
    found.sort(key=lambda marker: -marker.similarity)
    if found:
        logger.info(f'Special kibo marker: {found}')
    return found


def marker_bearing(marker, camera, fov=CAMERA_FOV):
    """
    Args:
        marker (SpecialMarker):
        camera (float): Bearing of the screen centre, degrees

    Returns:
        float: World bearing of the kibo, degrees. To the side the arrow points if it is off screen
    """
    if marker.side in ('left', 'right'):
        return (camera + (-90 if marker.side == 'left' else 90)) % 360
    focal = SCREEN_CENTRE_X / math.tan(math.radians(fov / 2))
    return (camera + math.degrees(math.atan2(marker.point[0] - SCREEN_CENTRE_X, focal))) % 360
