"""PL10101: verify the chick's camera before trusting a turn in the market."""
import math
import time
from copy import copy
from dataclasses import dataclass

import cv2
import numpy as np
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, bearing


@dataclass
class _View:
    stamp: float
    position: tuple
    camera: float
    inner: float
    outer: float | None
    scene: np.ndarray


def market_camera(ui, spec, total):
    """Only during one confirmed CN seed course with the world minimap available."""
    if (spec.id == 10101 and spec.plane == 100000 and spec.type == 5 and total == 18
            and game_lang() == 'cn' and spec == minigame_spec(10101)
            and isinstance(ui.minimap, MinimapTracker)):
        return MarketCamera()
    return None


def _cones(tracker, image, fix):
    # Refit the patch within the existing local fix. Never advance the
    # minimap a second time or change the shared navigation controller.
    crop = np.ascontiguousarray(tracker.get_minimap(image))
    match = tracker._locate(crop, tracker.get_mask(crop), fix.position, 0.)
    if (not match or match.border or match.similarity < .86 or match.inlier < .6
            or math.dist(match.position, fix.position) > .15):
        return None, None
    local = copy(tracker)
    local.CONE_RADIUS = (14, 30)
    local.CONE_CONTRAST = 10.
    inner = local.update_camera(match)
    if inner is None:
        return None, None
    inner = local.map.screen_to_bearing(inner)
    if abs(angle_diff(inner, fix.camera)) < 70.:
        return inner, None
    # At 09:11:01 the larger annulus gave 356°, the outer band
    # 352°, the inner one 197°. The following 6.4 m implied 197°
    # including the controller's -3° cone offset.
    local.CONE_RADIUS = (31, 56)
    local.CONE_CONTRAST = tracker.CONE_CONTRAST
    outer = local.update_camera(match)
    return inner, local.map.screen_to_bearing(outer) if outer is not None else None


class MarketCamera:
    def __init__(self):
        self.reference = None
        self.pulse = None

    def observe(self, ui, fix):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3)
                or not fix.local or fix.plane != 100000 or fix.position is None or fix.camera is None
                or not all(map(math.isfinite, (*fix.position, fix.camera)))
                or not (fix.similarity >= .86 and fix.inlier >= .6)
                or math.dist(fix.position, (-363.848, -351.702)) > 18.):
            return None
        inner, outer = _cones(ui.minimap, image, fix)
        if inner is None or not math.isfinite(inner):
            return None
        return _View(time.monotonic(), fix.position, fix.camera, inner, outer,
                     image[120:540:8, 240:1060:8].copy())

    def _travel(self, current):
        # A previous pulse can corroborate an inner reading only after
        # substantial progress towards its own waypoint. Exclude collisions.
        if self.pulse is None:
            return False
        stamp, origin, aim, stick, duration = self.pulse
        moved = math.dist(origin, current.position)
        if (not duration <= current.stamp - stamp <= 5.
                or not 1.6 <= moved <= 7.5 * duration + .6
                or math.dist(origin, aim) - math.dist(current.position, aim) < .75):
            return False
        observed = bearing(origin, current.position) - stick - GotoController.CONE_OFFSET
        return abs(angle_diff(observed, current.inner)) <= 15.

    def resolve(self, previous, current, raw):
        """Keep ordinary readings. A conflicting pair needs independent recent evidence."""
        if raw is None or not math.isfinite(raw):
            return None
        if current is None:
            if previous and abs(angle_diff(previous.inner, previous.camera)) >= 70.:
                return None
            return raw
        suspect = abs(angle_diff(current.inner, raw)) >= 70.
        if (not previous or not 0. < current.stamp - previous.stamp <= 2.
                or math.dist(previous.position, current.position) > .5
                or abs(angle_diff(previous.camera, raw)) > 15.
                or abs(angle_diff(previous.inner, current.inner)) > 10.
                or np.count_nonzero(cv2.absdiff(previous.scene, current.scene).max(axis=2) > 20) < 8):
            return None if suspect else raw
        if not suspect:
            if all(abs(angle_diff(v.inner, v.camera)) <= 15. for v in (previous, current)):
                self.reference = current.stamp, raw
            return raw
        if any(v.outer is None or not math.isfinite(v.outer) or abs(angle_diff(v.outer, v.camera)) > 12.
               or abs(angle_diff(v.inner, v.camera)) < 70. for v in (previous, current)):
            return None
        if self._travel(current):
            self.reference = current.stamp, current.inner
            self.pulse = None
        if (not self.reference or not 0. <= current.stamp - self.reference[0] <= 8.
                or abs(angle_diff(self.reference[1], current.inner)) > 15.):
            return None
        camera = (previous.inner + .5 * angle_diff(current.inner, previous.inner)) % 360.
        logger.info(f'T05 pl=10101: full cone {raw:.1f}°, outer {current.outer:.1f}°, verified inner {camera:.1f}°')
        return camera

    def sent(self, position, aim, stick, duration):
        self.pulse = time.monotonic(), position, aim, stick, duration
