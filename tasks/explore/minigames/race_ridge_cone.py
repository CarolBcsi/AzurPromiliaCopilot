"""Verify the heading at PL10117's airborne start while the large cone points north."""
import math
import time
from copy import copy

import cv2
import numpy as np
from alasio.logger import logger

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, bearing

_START = (177.88, 286.09)


def _arrow(tracker, image, fix):
    if not isinstance(tracker, MinimapTracker) or tracker.result is not fix or tracker.map is None:
        return None
    screen = tracker.update_rotation(image)
    return None if screen is None else tracker.map.screen_to_bearing(screen)


def _centre(image):
    hits = get_button(MG_RACE_SEED).match_multi(image, search=None)
    if len(hits) != 1:
        return None
    x1, y1, x2, y2 = hits[0].area
    return (x1+x2)//2, (y1+y2)//2


def _rim(image):
    """19:48:53: the blue circle lies directly over the dark mount at the start."""
    button = get_button(MG_RACE_SEED)
    hits = button.match_multi(image, search=None, similarity=.83)
    if len(hits) != 1:
        return None
    x, y, u, v = hits[0].area
    tile = button.templates[0].image_luma
    patch = image[y:v, x:u]
    if patch.shape[:2] != tile.shape:
        return None
    mask = cv2.inRange(cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY), 223, 255)
    white = cv2.inRange(tile, 223, 255)
    if cv2.matchTemplate(mask, white, cv2.TM_CCOEFF_NORMED)[0, 0] < .79:
        return None
    r, g, b = cv2.split(patch)
    if np.count_nonzero((cv2.subtract(b, r) > 65) & (g > 85) & (b > 170)) < 94:
        return None
    return (x+u)//2, (y+v)//2


def _launch_bands(tracker, image, fix):
    """Require matching near and middle cones when the map agrees on slightly under 60% of the disc."""
    if (getattr(tracker, 'result', None) is not fix or tracker.map is None or math.dist(fix.position, _START) > .6
            or not fix.similarity >= .9 or not fix.inlier >= .58):
        return None
    crop = np.ascontiguousarray(tracker.get_minimap(image))
    match = tracker._locate(crop, tracker.get_mask(crop), fix.position, 0.)
    if (not match or match.border or not match.similarity >= .9 or not .58 <= match.inlier < .6
            or not math.dist(match.position, fix.position) <= .1):
        return None
    reader = copy(tracker)
    reader.CONE_CONTRAST = 10.
    angles = []
    for band in ((14, 30), (22, 38)):
        reader.CONE_RADIUS = band
        screen = reader.update_camera(match)
        if screen is None:
            return None
        yaw = reader.map.screen_to_bearing(screen)
        if not abs(angle_diff(yaw, 314.)) <= 4.:
            return None
        angles.append(yaw)
    if abs(angle_diff(*angles)) > 2.5:
        return None
    return angles[0]


def _northern_start(tracker, image, fix, marker):
    """Reacquire the cone beside the first orb when the outer band is hidden by the map marker."""
    # 00:04:43: 0.57 inliers, bearing 359.6° on the large ring.
    # The arrow and the orb agree with the two inner fits at 313–315°.
    if (marker is None or math.dist(marker, (654, 416)) > 3. or getattr(tracker, 'result', None) is not fix
            or tracker.map is None or math.dist(fix.position, (177.87, 286.13)) > .18
            or not .565 <= fix.inlier < .58 or not fix.similarity >= .905
            or abs(angle_diff(fix.camera, 0.)) > 2.):
        return None
    arrow = _arrow(tracker, image, fix)
    if arrow is None or not abs(angle_diff(arrow, 314.)) <= 2.:
        return None
    crop = np.ascontiguousarray(tracker.get_minimap(image))
    match = tracker._locate(crop, tracker.get_mask(crop), fix.position, 0.)
    if (not match or match.border or not .565 <= match.inlier < .58 or not match.similarity >= .905
            or not math.dist(match.position, fix.position) <= .045 or abs(match.inlier-fix.inlier) > .005):
        return None
    reader = copy(tracker)
    reader.CONE_CONTRAST = 10.
    angles = []
    for band in ((14, 30), (17, 41)):
        reader.CONE_RADIUS = band
        screen = reader.update_camera(match)
        if screen is None:
            return None
        yaw = reader.map.screen_to_bearing(screen)
        if not abs(angle_diff(yaw, arrow)) <= 2.5:
            return None
        angles.append(yaw)
    return angles[0] if abs(angle_diff(*angles)) <= 1.8 else None


class RidgeLaunch:
    """Correct steering only. Neither a sighting nor a crossing increments the race score."""

    @classmethod
    def for_course(cls, course):
        from tasks.explore.minigames.race import Course

        if game_lang() != 'cn' or course.kind != 1 or len(course.seeds) != 23:
            return None
        spec = minigame_spec(10117)
        if (not spec or spec.plane != 100000 or course != Course.from_spec(spec)
                or course.seeds[0] != (154.52, 306.01, 225.964)):
            return None
        return cls(course.seeds[0][:2])

    def __init__(self, first):
        self.first = first
        self.previous = None
        self.heading = None

    def camera(self, ui, fix):
        raw = fix.camera
        # 01:26 and 18:16: the large annulus gave 358–001°, even
        # though the central marker and player arrow stayed at 314°.
        if (getattr(fix, 'plane', None) != 100000 or raw is None or not math.isfinite(raw)
                or abs(angle_diff(raw, 0.)) > 12.):
            self.previous = None
            return raw
        if (not _valid(fix) or not (fix.similarity >= .88 and fix.inlier >= .55)
                or not isinstance(ui.minimap, MinimapTracker) or not _flying(ui)
                or ui.nav_gate_at(100000, fix.position)
                or not ui.nav_flight_clear_of_gates(100000, fix.position, self.first)):
            self.previous = None
            return None
        here, frame = fix.position, ui.device.image
        now = time.monotonic()
        inner, _ = _cones(ui.minimap, frame, fix)
        marker = _centre(frame)
        if math.dist(here, _START) <= .6 and (inner is None or marker is None):
            if inner is None:
                inner = _launch_bands(ui.minimap, frame, fix)
            if inner is None and marker is not None:
                inner = _northern_start(ui.minimap, frame, fix, marker)
            if inner is not None and marker is None:
                marker = _rim(frame)
        if inner is None or not abs(angle_diff(inner, 314.)) <= 6. or marker is None:
            self.previous = None
            return None
        old = self.previous
        view = frame[120:540:8, 240:1060:8]
        self.previous = now, here, inner, marker, view.copy()
        if self.heading is None:
            arrow = _arrow(ui.minimap, frame, fix)
            if (math.dist(here, _START) > .6 or math.dist(marker, (653, 415)) > 8.
                    or arrow is None or not abs(angle_diff(arrow, inner)) <= 5.
                    or abs(angle_diff(arrow, bearing(here, self.first))) > 8.):
                self.previous = None
                return None
        if (old is None or not 0. < now-old[0] <= 1.5 or abs(angle_diff(old[2], inner)) > 6.
                or np.count_nonzero(cv2.absdiff(view, old[4]).max(axis=2) > 20) < 8):
            return None
        moved = math.dist(here, old[1])
        if self.heading is None:
            if moved > .3 or math.dist(old[3], marker) > 4.:
                return None
            self.heading = (inner + old[2]) / 2.
            logger.info(f'T02 pl=10117: measured opening cone {self.heading:.1f}° instead of {raw:.1f}°')
        # Only the inbound straight may retain the correction. The
        # indicator must still lie on the measured side of the view.
        direction = bearing(here, self.first)
        if (not 6. <= math.dist(here, self.first) <= 31.5 or not 235 <= marker[1] <= 490
                or abs(marker[0] - 640) > 74 or abs(angle_diff(direction, inner)) > 10.
                or abs(angle_diff(inner, self.heading)) > 6. or moved > min(14., 16.*(now-old[0]) + .5)):
            return None
        if moved >= 1. and (math.dist(old[1], self.first) < math.dist(here, self.first) + .5
                            or abs(angle_diff(bearing(old[1], here), direction)) > 28.):
            return None
        # Return the cone itself. The caller applies CONE_OFFSET once.
        return inner
