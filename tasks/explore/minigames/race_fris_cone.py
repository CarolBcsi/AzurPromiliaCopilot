"""Verify the minimap view cone on PL20041's short opening straight."""
import math
from copy import copy
from types import SimpleNamespace

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.const import MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import angle_diff, bearing


def _inner_cone(tracker, image, fix, *, narrow=False):
    """Measure two disjoint rings on one local map alignment. Leave the live tracker untouched."""
    if (not isinstance(tracker, MinimapTracker) or tracker.plane != 101000 or tracker.map is None
            or tracker.result is not fix):
        return None
    reader = copy(tracker)
    # Undo the tracker's pixel-centre offset to reuse its confirmed local fix.
    # A second position search cost up to .25s on the moving first leg.
    u, v = reader.map.world_to_image(*fix.position)
    dx, dy = MINIMAP_CENTER_OFFSET
    x, y = round(u - dx - .5), round(v - dy - .5)
    radius = reader.RADIUS
    chart = reader.map.image
    if not (radius <= x < chart.shape[1] - radius and radius <= y < chart.shape[0] - radius):
        return None
    patch = chart[y-radius:y+radius+1, x-radius:x+radius+1]
    match = SimpleNamespace(crop=reader.get_minimap(image), patch=patch)
    readings = []
    bands = ((14, 24), (25, 33)) if narrow else ((14, 30), (31, 45))
    for band in bands:
        reader.CONE_RADIUS = band
        angle = reader.update_camera(match)
        if angle is None or not math.isfinite(angle):
            return None
        readings.append(reader.map.screen_to_bearing(angle))
    diff = angle_diff(readings[1], readings[0])
    return (readings[0] + diff / 2.) % 360. if abs(diff) <= (1.5 if narrow else 3.) else None


class FrisLaunch:
    """Adjust the first steering input only. Score and pickup evidence stay in the race loop."""

    @classmethod
    def for_course(cls, course, *, took_off):
        from tasks.explore.minigames.race import Course

        if took_off or course.kind != 2 or len(course.seeds) != 14 or game_lang() != 'cn':
            return None
        spec = minigame_spec(20041)
        if not spec or spec.plane != 101000 or course != Course.from_spec(spec):
            return None
        return cls(course.start[:2], course.seeds[0][:2])

    def __init__(self, start, first):
        self.start = start
        self.yaw = bearing(start, first) - GotoController.CONE_OFFSET
        self.direction = tuple((b - a) / math.dist(start, first) for a, b in zip(start, first))

    def camera(self, ui, fix):
        from tasks.explore.minigames.race import _active

        camera = fix.camera
        if (getattr(fix, 'plane', None) != 101000 or not fix.local or fix.position is None
                or not (fix.similarity >= .88 and fix.inlier >= .5) or camera is None
                or not 35. <= angle_diff(camera, self.yaw) <= 55.):
            return camera
        x, z = (p - a for p, a in zip(fix.position, self.start))
        dx, dz = self.direction
        if not (4. <= x * dx + z * dz <= 8. and abs(x * dz - z * dx) <= .9):
            return camera
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or not _active(ui) or not ui.is_mounted() or not ui.is_flying()
                or not ui.is_fly_up_visible() or ui.is_fly_up_locked()):
            return camera
        # PL20041 frames 19/22/24: the outer ring put the cone at 138–141°.
        # Both inner rings gave 93.7–95.0°, even after the rider turned to 61°.
        inner = _inner_cone(ui.minimap, image, fix)
        return inner if inner is not None and abs(angle_diff(inner, self.yaw)) <= 6. else camera
