"""
The marker of a tracked node on the world HUD. 追踪 on the big map detail of a node (BigMap.teleport_track) puts its
icon on the world HUD where the node is, with the distance below ("296m"); 取消追踪 takes it off, the quest's own
marker comes back. The view cone of the minimap is drawn under the fog of war too: its bearing and the marker's
screen x give the bearing of the node, the distance the rest, a position where neither the minimap nor the big map
gives one (a map never explored is all fog).

Only a node of the map the character is on can be tracked: from another map the game asks to teleport there.
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from module.ocr.ocr import Digit

# The marker's icon is the node's blue crystal with a white outline and no background of its own: found by colour,
# not a template (the scene behind it changes, a template with it did not match the same icon 712 m away)
CRYSTAL_SIZE = ((6, 16), (14, 30))
CRYSTAL_AREA = 40
# The distance below the crystal, from the crystal's bottom centre: white digits, a few dozen pixels of them
DISTANCE_OFFSET = (-22, 14, 30, 36)
DISTANCE_WHITE = (25, 150)
# Where the HUD has blue icons of its own: minimap, the icons of the quest list (the marker may pass over its
# text), top bar, right column, skills, bottom bar
HUD_AREAS = ((0, 0, 260, 220), (40, 220, 135, 400), (0, 0, 1280, 70), (1180, 0, 1280, 720),
             (840, 340, 1280, 720), (0, 620, 1280, 720))
# Horizontal field of view of the world camera, degrees [estimate], as the chest indicator
CAMERA_FOV = 70.
SCREEN_CENTRE_X = 640


@dataclass
class TrackedMarker:
    # Screen centre of the crystal
    point: tuple
    # Metres to the node, 0 if unreadable
    distance: int

    def __str__(self):
        return f'TrackedMarker(({self.point[0]:.0f}, {self.point[1]:.0f}), {self.distance}m)'

    __repr__ = __str__


def tracked_marker(main, kind=None):
    """
    Args:
        main (ModuleBase): On the world HUD
        kind (str): Kind of the node tracked, its icon is the same crystal for every kind

    Returns:
        TrackedMarker | None: The marker on the current frame, None if not on screen
    """
    image = main.device.image
    r, g, b = (image[..., k].astype(np.int16) for k in range(3))
    mask = ((b > 170) & (b - r > 60) & (g > 110)).astype(np.uint8)
    for x1, y1, x2, y2 in HUD_AREAS:
        mask[y1:y2, x1:x2] = 0
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    (wmin, wmax), (hmin, hmax) = CRYSTAL_SIZE
    for k in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[k])
        if not (wmin <= w <= wmax and hmin <= h <= hmax and area >= CRYSTAL_AREA):
            continue
        cx, bottom = x + w / 2, y + h
        dx1, dy1, dx2, dy2 = DISTANCE_OFFSET
        box = (int(cx + dx1), int(bottom + dy1), int(cx + dx2), int(bottom + dy2))
        text = image[box[1]:box[3], box[0]:box[2]]
        white = int((text.min(axis=2) > 225).sum()) if text.size else 0
        if not DISTANCE_WHITE[0] <= white <= DISTANCE_WHITE[1]:
            continue
        distance = Digit(box, name='OCR_TRACK_DISTANCE').ocr_single_line(image)
        if distance:
            return TrackedMarker(point=(cx, y + h / 2), distance=distance)
    return None


def marker_position(marker, node, camera, fov=CAMERA_FOV, height=0.):
    """
    Where the player is from a tracked marker.

    Args:
        marker (TrackedMarker):
        node (tuple[float, float]): World (x, z) of the node tracked
        camera (float): Bearing of the screen centre, degrees clockwise from north (z up)
        fov (float): Horizontal field of view, degrees
        height (float): Metres the node is above the player: the distance on the HUD is 3D (296 m to 雾叶密林 from
            灰石遗迹, 60 m higher, 290 m on the map; 712 m to 融冬湖 from 弗利斯城邦's landing, 99 m lower, 705 m)

    Returns:
        tuple[float, float] | None: World (x, z) of the player, None if the distance is unreadable
    """
    if not marker.distance:
        return None
    distance = math.sqrt(max(marker.distance ** 2 - height ** 2, 0.))
    focal = SCREEN_CENTRE_X / math.tan(math.radians(fov / 2))
    bearing = math.radians(camera) + math.atan2(marker.point[0] - SCREEN_CENTRE_X, focal)
    return (node[0] - distance * math.sin(bearing), node[1] - distance * math.cos(bearing))
