"""
Wild kibo on the minimap.

The world HUD draws every wild kibo near the player on the minimap as a small white kibo head
(tex_areamap_icon_field_pet, ~12x16 px) at the place where it stands. Measured on captures: the heads are fixed in
the world (running north for 3 s moves a head 12.6 px down the minimap, running back moves it up again), they are
there on the open ground around the landings and missing in the village, and a caught kibo leaves its head behind
only until it is gone. The minimap shows the map up to POSITION_RADIUS px from the player, 44 m on 新芽山谷, so
standing anywhere tells which kibo are near, how far and in which direction, before star-link mode is opened.

    kibo = self.radar_kibo(self.minimap.update(self.device.image))
    kibo[0].position, kibo[0].distance, kibo[0].bearing
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from assets.kibo.radar.asset import RADAR_KIBO
from module.base.button import get_button, white_mask
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, POSITION_RADIUS
from tasks.map.resource.resource import MapImage

# Where the player is on the screen, the minimap is centred on it
PLAYER = (MINIMAP_CENTER[0] + 0.5 + MINIMAP_CENTER_OFFSET[0], MINIMAP_CENTER[1] + 0.5 + MINIMAP_CENTER_OFFSET[1])
# Heads closer than this to the player hide under the arrow
RADAR_ARROW = 5
# A pixel of the head is white if all of its channels reach this
RADAR_WHITE = 215


@dataclass
class RadarKibo:
    # px from the player on the minimap, x right, y down
    offset: tuple
    # Similarity of the head
    similarity: float
    # World (x, z) metres, None if the player position is unknown
    position: tuple = None
    # Metres from the player
    distance: float = 0.
    # World bearing from the player, degrees, 0 is north, clockwise
    bearing: float = 0.

    def __str__(self):
        where = '' if self.position is None else f' at ({self.position[0]:.1f}, {self.position[1]:.1f})'
        return f'RadarKibo({self.distance:.1f}m {self.bearing:.0f}deg{where})'

    __repr__ = __str__


def radar_heads(image, similarity=None):
    """
    Args:
        image: Screenshot of the world HUD, RGB
        similarity (float): None for the similarity of RADAR_KIBO

    Returns:
        list[tuple[float, float, float]]: (dx, dy, similarity) of each kibo head, px from the player,
            nearest first
    """
    button = get_button(RADAR_KIBO)
    template = button.templates[0]
    similarity = template.similarity if similarity is None else similarity
    tpl = template.image_white(RADAR_WHITE)
    th, tw = tpl.shape[:2]
    x1, y1, x2, y2 = template.search
    mask = white_mask(image[y1:y2, x1:x2], RADAR_WHITE)
    if not mask.any():
        return []
    res = cv2.matchTemplate(mask, tpl, cv2.TM_CCOEFF_NORMED)
    res[~np.isfinite(res)] = -1
    heads = []
    while True:
        _, sim, _, (x, y) = cv2.minMaxLoc(res)
        if sim < similarity:
            break
        # Each head once
        res[max(y - 6, 0):y + 7, max(x - 6, 0):x + 7] = -1
        dx = x + x1 + tw / 2 - PLAYER[0]
        dy = y + y1 + th / 2 - PLAYER[1]
        if RADAR_ARROW <= math.hypot(dx, dy) <= POSITION_RADIUS:
            heads.append((round(dx, 1), round(dy, 1), round(float(sim), 3)))
    heads.sort(key=lambda h: math.hypot(h[0], h[1]))
    return heads


def radar_kibo(image, plane=None, position=None, similarity=None):
    """
    Args:
        image: Screenshot of the world HUD, RGB
        plane: MapPlane keyword or id, None to leave the world positions out
        position (tuple): (x, z) of the player, None if unknown
        similarity (float):

    Returns:
        list[RadarKibo]: Nearest first
    """
    heads = radar_heads(image, similarity=similarity)
    if plane is None:
        return [RadarKibo(offset=(dx, dy), similarity=sim) for dx, dy, sim in heads]
    image_map = MapImage(plane)
    # The minimap draws the map image around the player at its own scale and turn; without a position the
    # directions and distances are still right, measured from any point
    here = image_map.centre if position is None else position
    u, v = image_map.world_to_image(*here)
    out = []
    for dx, dy, sim in heads:
        x, z = image_map.image_to_world(u + dx, v + dy)
        kibo = RadarKibo(offset=(dx, dy), similarity=sim)
        if position is not None:
            kibo.position = (round(x, 1), round(z, 1))
        kibo.distance = round(math.hypot(x - here[0], z - here[1]), 1)
        kibo.bearing = round(math.degrees(math.atan2(x - here[0], z - here[1])) % 360, 1)
        out.append(kibo)
    return out
