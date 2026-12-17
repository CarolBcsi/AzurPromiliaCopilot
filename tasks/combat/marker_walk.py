"""
The blue marker a dungeon puts on the place to go next (the icon of QuestType 2, a blue trefoil, with the distance
under it: 使用传送阵，继续前进 in 入门训练, live 12-17 "19m" at (224, 367)). Held on the ellipse round the view with
a chevron when the place is out of view, as the gold star of 星之旅谣 (tasks/story/marker.py).

    marker = dungeon_marker(self.device.image)      # QuestMarker((773, 361), 10m) or None
    self.marker_walk_step()                         # one look of the walk: steer at it

The walk is closed-loop like StoryQuest's story_walk_marker: a look, a steer at the marker's bearing, the joystick
kept down between looks; the steps of a fight by hand call it once per look.
"""
import math

import cv2
import numpy as np
from alasio.logger import logger

from tasks.story.marker import MARKER_EXCLUDE, MarkerIcon, QuestMarker, marker_distance

# The marker's icon: QuestType 2 (长路余音), the blue trefoil
DUNGEON_MARKER_TYPE = 2
# Blue of its glow; blobs (dilated 5 px) of this many pixels at least and no larger than this
BLUE_AREA = 40
BLUE_SIZE = 90
# 0.60-0.78 on the captures of 12-17, the scene below 0.5
DUNGEON_MARKER_SIMILARITY = 0.55
# Arrived: the place's own effect hides the marker within ~2 m (a 传送阵 at 1 m)
MARKER_ARRIVE = 2


def blue_blobs(image):
    """
    Returns:
        list[tuple[float, float]]: Centres of the blue glows on the view, the HUD left out
    """
    r, g, b = (image[..., k].astype(np.int16) for k in range(3))
    mask = ((b > 200) & (g > 150) & (r < 190) & (b - r > 50)).astype(np.uint8)
    for x1, y1, x2, y2 in MARKER_EXCLUDE:
        mask[y1:y2, x1:x2] = 0
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    count, _, stats, centres = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for k in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[k])
        if area >= BLUE_AREA and w <= BLUE_SIZE and h <= BLUE_SIZE:
            out.append((float(centres[k][0]), float(centres[k][1])))
    return out


def dungeon_markers(image):
    """
    Returns:
        list[QuestMarker]: The blue markers on this frame
    """
    icon = MarkerIcon.of(DUNGEON_MARKER_TYPE)
    out = []
    for blob in blue_blobs(image):
        similarity, point = icon.match(image, blob)
        if similarity < DUNGEON_MARKER_SIMILARITY:
            continue
        if any(math.dist(point, m.point) < 20 for m in out):
            continue
        out.append(QuestMarker(point=point, distance=0, similarity=similarity))
    for marker in out:
        marker.distance = marker_distance(image, marker.point)
    return out


def dungeon_marker(image):
    """
    Returns:
        QuestMarker | None: The nearest blue marker on this frame
    """
    markers = dungeon_markers(image)
    if not markers:
        return None
    return min(markers, key=lambda m: (m.distance <= 0, m.distance, -m.similarity))


class MarkerWalk:
    """Mixin of a fight (CombatState: self.joystick)"""
    _marker_last = None

    def marker_walk_reset(self):
        self._marker_last = None

    def marker_walk_step(self, arrive=MARKER_ARRIVE):
        """
        One look of the walk to the blue marker: steer at it, run while it is far.

        Returns:
            str: 'walk' if steering at a marker, 'arrive' if it is within `arrive` (the joystick released), 'lost' if
                none is on screen (a step ahead where it was last)
        """
        joystick = self.joystick
        marker = dungeon_marker(self.device.image)
        if marker is None:
            joystick.camera = 0.
            last = self._marker_last
            joystick.hold(last.bearing if last is not None else 0., 0.6, run=False)
            return 'lost'
        self._marker_last = marker
        logger.attr('DungeonMarker', marker)
        if marker.distance and marker.distance <= arrive:
            joystick.release()
            return 'arrive'
        joystick.camera = 0.
        joystick.steer(marker.bearing, run=marker.distance > 8 or not marker.distance)
        return 'walk'

    def marker_walk_release(self):
        self.joystick.release()
