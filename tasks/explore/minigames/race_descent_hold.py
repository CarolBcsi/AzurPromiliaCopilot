"""PL12081. Recheck a single interrupted downhill view with both flight controls released."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.kibo.plate import KiboPlate
from tasks.map.resource.resource import angle_diff, bearing

EAST = (291.6, -582.4)


def _safe(ui, fix, *, initial=False):
    return (_valid(fix) and fix.similarity >= .85 and fix.inlier >= .5 and ui.nav_flying
            and _flying(ui, observe_plates=initial) and not ui.appear(GET_REWARD) and not ui.is_field_locked_on()
            and ui.is_hp_bar() and ui.hp_ratio() == 1. and not ui.nav_gate_at(100000, fix.position))


def _lane(ui, walk, start, end, third):
    """Stay on the same east-side strip as the ordinary third descent."""
    line = walk.line(start, end)
    if line.water or line.is_blocked or line.steep or not ui.nav_flight_clear_of_gates(100000, start, end):
        return False
    for dx in (-.4, 0., .4):
        last = None
        for x, z in (start, *_samples(start, end, .25)):
            p = x + dx, z
            y = _floor(walk.mesh, p)
            if (y is None or not third[2] <= y <= third[2] + 7. or ui.nav_gate_at(100000, p)
                    or (last is not None and abs(y - last) > .4)):
                return False
            last = y
    return True


def clear_slope(ui, course, timer, previous, fix, dt, height, now, deadline):
    """Return a fresh slow-turn hint only. The caller has stopped both axes on the first plate."""
    from tasks.explore.minigames.race import Course, _score

    image = ui.device.image
    if (game_lang() != 'cn' or course != Course.from_spec(minigame_spec(12081)) or previous is None
            or not all(map(math.isfinite, previous)) or not .25 <= dt <= 1.2 or not ui._has_nav_context()
            or timer.reached() or not now <= timer.current_time() <= min(deadline, now + .8)
            or getattr(image, 'shape', None) != (720, 1280, 3)):
        return None
    # 01:43:20.239: one plate at (415,522) appeared 12.68m before #3.
    # Never carry a clean view or a count across it. Any further plate stops.
    plates = ui.field_kibo_plates()
    second, third = course.seeds[1:3]
    start = fix.position
    if (len(plates) != 1 or not isinstance(plates[0], KiboPlate) or not _safe(ui, fix, initial=True)
            or image is not ui.device.image
            or not 5. <= fix.camera <= 17. or math.dist(previous, second[:2]) > 2.4
            or not 5. <= math.dist(previous, start) / dt <= 14.
            or abs(angle_diff(bearing(previous, start), bearing(second, third))) > 25.
            or not 289.5 <= start[0] <= 293. or not -592. <= start[1] <= -588.
            or not 11. <= math.dist(start, third[:2]) <= 16.
            or not ui.nav_flight_clear_of_gates(100000, start, third[:2])):
        return None
    walk = ui.nav_walk(100000)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    floor = _floor(mesh, start)
    if (floor is None or not third[2] - 1.5 <= height <= floor + .75
            or not _lane(ui, walk, previous, start, third) or not _lane(ui, walk, start, EAST, third)
            or not _lane(ui, walk, EAST, third[:2], third)):
        return None
    logger.info(f'T02 pl=12081: hold both controls released at {start}, waiting for a clear slope')
    last_view = image[120:540:8, 240:1060:8].copy()
    last_time = now
    limit = min(deadline, now + 3.5)
    settled = None
    for _ in ui.loop(skip_first=False, timeout=3.5):
        stamp = timer.current_time()
        if timer.reached() or not .08 <= stamp - last_time <= 2.5 or stamp > limit:
            return None
        last_time = stamp
        image = ui.device.image
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return None
        current = ui.minimap.update(image, rotation=False)
        if not _safe(ui, current) or image is not ui.device.image:
            return None
        here = current.position
        if (math.dist(here, start) > 3.8 or abs(angle_diff(fix.camera, current.camera)) > 8.
                or not 9. <= math.dist(here, third[:2]) <= 16. or here[1] < start[1] - .35
                or not ui.nav_flight_clear_of_gates(100000, here, third[:2])
                or not _lane(ui, walk, start, here, third)):
            return None
        view = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(last_view, view).max(axis=2) > 20) < 8:
            settled = None
            continue
        last_view = view.copy()
        if _score(ui, 14) != 2 or image is not ui.device.image:
            return None
        if settled and math.dist(here, settled[0]) <= .35 and abs(angle_diff(current.camera, settled[1])) <= 5.:
            # Release can carry the mount several metres. Recompute the east
            # turn from rest, never extrapolate the old westward velocity.
            y = _floor(mesh, here)
            aim = bearing(here, EAST)
            if (y is None or not third[2] <= y <= third[2] + 7. or abs(angle_diff(aim, bearing(here, third))) > 25.
                    or not _lane(ui, walk, here, EAST, third) or not _lane(ui, walk, EAST, third[:2], third)
                    or image is not ui.device.image or timer.reached()
                    or not stamp <= timer.current_time() <= min(stamp + .8, limit)):
                return None
            logger.info(f'T02 pl=12081: two clear 2/14 views at {here}, slow turn east')
            return stamp, current, (max(height, y), True, aim)
        settled = here, current.camera
    return None
