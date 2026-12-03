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

from assets.map.track.asset import TRACK_SIMPLE_NODE, TRACK_STAR_NODE
from module.ocr.ocr import Digit

# Distance text below the icon, from the icon centre
DISTANCE_OFFSET = (-26, 26, 28, 44)
# Horizontal field of view of the world camera, degrees [estimate], as the chest indicator
CAMERA_FOV = 70.
SCREEN_CENTRE_X = 640
# Icon of the marker by node kind
TRACK_ICONS = {'star_node': TRACK_STAR_NODE, 'simple_node': TRACK_SIMPLE_NODE}


@dataclass
class TrackedMarker:
    # Screen centre of the icon
    point: tuple
    # Metres to the node, 0 if unreadable
    distance: int

    def __str__(self):
        return f'TrackedMarker(({self.point[0]:.0f}, {self.point[1]:.0f}), {self.distance}m)'

    __repr__ = __str__


def tracked_marker(main, kind='star_node'):
    """
    Args:
        main (ModuleBase): On the world HUD
        kind (str): Kind of the node tracked, its icon

    Returns:
        TrackedMarker | None: The marker on the current frame, None if not on screen
    """
    icon = TRACK_ICONS.get(kind)
    if icon is None:
        return None
    best = None
    for button in main.match_multi(icon, similarity=0.75):
        x1, y1, x2, y2 = button.area
        point = ((x1 + x2) / 2, (y1 + y2) / 2)
        dx1, dy1, dx2, dy2 = DISTANCE_OFFSET
        area = (int(point[0] + dx1), int(point[1] + dy1), int(point[0] + dx2), int(point[1] + dy2))
        distance = Digit(area, name='OCR_TRACK_DISTANCE').ocr_single_line(main.device.image)
        marker = TrackedMarker(point=point, distance=distance)
        # The node icon on the minimap is smaller than the template; a second match is the minimap edge
        if best is None or (marker.distance and not best.distance):
            best = marker
    return best


def marker_position(marker, node, camera, fov=CAMERA_FOV):
    """
    Where the player is from a tracked marker.

    Args:
        marker (TrackedMarker):
        node (tuple[float, float]): World (x, z) of the node tracked
        camera (float): Bearing of the screen centre, degrees clockwise from north (z up)
        fov (float): Horizontal field of view, degrees

    Returns:
        tuple[float, float] | None: World (x, z) of the player, None if the distance is unreadable
    """
    if not marker.distance:
        return None
    focal = SCREEN_CENTRE_X / math.tan(math.radians(fov / 2))
    bearing = math.radians(camera) + math.atan2(marker.point[0] - SCREEN_CENTRE_X, focal)
    return (node[0] - marker.distance * math.sin(bearing), node[1] - marker.distance * math.cos(bearing))
