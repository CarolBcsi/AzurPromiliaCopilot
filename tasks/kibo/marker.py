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
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, MINIMAP_RADIUS

# UI/Icon/MapNode/tex_icon_mapnode_specialqibo.png, the big map's markers 9901-9905 use it too
MARKER_ICON = 'assets/map/icons/d3f6505dda21b1ab.webp'
# Sizes of the icon on the 1280x720 screen as a share of the texture. 0.39-0.41 in the guides' pictures, of the PC
# layout. The mobile layout is larger: the quest marker 1.13-1.25 times, the minimap 1.26 times, which gives
# 0.45-0.51; the 70 px icon of the chest's HUD point would be 0.43
MARKER_SCALES = (0.39, 0.415, 0.44, 0.465, 0.49, 0.52)
# First pass at half size on (red + blue) / 2 - green, where the figure stands out: candidates above this
FIRST_SCALES = (0.42, 0.49)
FIRST_SIMILARITY = 0.70
FIRST_CANDIDATES = 14
# Second pass in colour at full size. Measured on 2500 recorded frames of all tasks: 0.557 at most without the marker,
# 0.707 at least with the texture put on them at 0.385-0.46; the guides' pictures 0.75 and 0.78
MARKER_SIMILARITY = 0.63
# The same figure on the minimap, half as big. On 700 frames 0.664 at most without it, 0.853 at least with it; one
# guide's picture 0.76, the other shows none
MINIMAP_SCALES = (0.22, 0.235, 0.25, 0.27, 0.29, 0.31)
MINIMAP_SIMILARITY = 0.72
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
def _first_template(scale):
    colour, mask = marker_template(scale / 2)
    return _contrast(colour), mask


def _match(image, template, mask):
    result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED, mask=mask)
    # Flat windows divide by zero
    result[~np.isfinite(result) | (result > 1.01)] = 0.
    return result


def _candidates(image):
    small = _contrast(cv2.resize(image, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
    for scale in FIRST_SCALES:
        template, mask = _first_template(scale)
        result = _match(small, template, mask)
        for _ in range(FIRST_CANDIDATES):
            _, score, _, (x, y) = cv2.minMaxLoc(result)
            if score < FIRST_SIMILARITY:
                break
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
        x0, y0 = max(0, x - 8), max(0, y - 8)
        window = image[y0:y0 + 60, x0:x0 + 54]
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


@dataclass
class MinimapSpecial:
    # Screen centre of the figure on the minimap
    point: tuple
    similarity: float

    @property
    def offset(self):
        """
        Returns:
            tuple[float, float]: Screen pixels from the player on the minimap to it
        """
        (cx, cy), (dx, dy) = MINIMAP_CENTER, MINIMAP_CENTER_OFFSET
        return self.point[0] - (cx + 0.5 + dx), self.point[1] - (cy + 0.5 + dy)


def minimap_special(image):
    """
    The figure on the minimap, for a kibo whose marker on the screen is hidden or missed.

    Args:
        image (np.ndarray): World HUD, RGB 1280x720

    Returns:
        MinimapSpecial | None:
    """
    (cx, cy), r = MINIMAP_CENTER, MINIMAP_RADIUS + 6
    x0, y0 = max(cx - r, 0), max(cy - r, 0)
    window = image[y0:cy + r, x0:cx + r]
    best = None
    for scale in MINIMAP_SCALES:
        template, mask = marker_template(scale)
        h, w = template.shape[:2]
        _, score, _, (x, y) = cv2.minMaxLoc(_match(window, template, mask))
        if best is None or score > best.similarity:
            best = MinimapSpecial((x0 + x + w / 2, y0 + y + h / 2), float(score))
    if best.similarity < MINIMAP_SIMILARITY:
        return None
    logger.info(f'Special kibo on the minimap: {best}')
    return best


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
