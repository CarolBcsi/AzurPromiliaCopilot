"""Return from the west hollow of PL11015 using the mesh's east-side jump."""
import math
import time

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import Waypoint
from tasks.map.world.world import FAILED, SKIP

HOLLOW = (-283.12, -119.99)
NORTH = (-278.5, -111.)
EAST = (-266.1, -113.5)
BEND = (-267.51, -116.39)
SHELF = (-273.5, -115.2)
_RETURN = (NORTH, EAST, BEND, SHELF)
_NEST = (-275.505, -116.794, 151.915)
_EGG = (-274.3, -117.2)


def _route(ui, walk, start, end):
    """Verify every dry leg, allowing only the recorded uphill jump and its two endpoints."""
    mesh = walk.mesh
    a, b = _floor(mesh, start), _floor(mesh, end)
    if a is None or b is None or not all(map(math.isfinite, (a, b))):
        return False
    plan = walk.plan(start, end, radius=.55, heights=(a, b))
    if plan.status == 'straight' and end in (NORTH, EAST, BEND) and plan.points == [end]:
        plan = mesh.route(start, end, heights=(a, b), radius=.1)
    if plan.status != 'mesh' or not plan.points or plan.points[-1] != end:
        return False
    links = 0
    for src, dst in zip((start, *plan.points), plan.points):
        line = walk.line(src, dst)
        if line.steep or line.water or line.is_blocked or not ui.nav_flight_clear_of_gates(100000, src, dst):
            return False
        if hasattr(src, 'kind'):
            if (end != SHELF or src.kind != 'jump' or not 1.25 <= src.height <= 1.35
                    or math.dist(src, (-269.76, -119.68)) > .08 or math.dist(dst, (-271.42, -118.42)) > .08):
                return False
            links += 1
        previous = None
        for p in (src, *_samples(src, dst, .15)):
            if math.dist(p, _EGG) <= 1.3 or ui.nav_gate_at(100000, p):
                return False
            if hasattr(src, 'kind') and p != src and p != dst:
                continue
            y = _floor(mesh, p)
            if (y is None or not 148.9 <= y <= 153.2
                    or (previous is not None and abs(y - previous) > .4 and not hasattr(src, 'kind'))):
                return False
            previous = y
    if end in (NORTH, EAST, BEND):
        # A long run to BEND pruned two corners and cut a metre of
        # missing floor. Require both the full path and its direct chord.
        line = walk.line(start, end)
        if (links or line.steep or line.water or line.is_blocked or line.length > 14.
                or not ui.nav_flight_clear_of_gates(100000, start, end)
                or walk.length(start, plan.points) > line.length + .3):
            return False
        return all(_floor(mesh, p) is not None for p in _samples(start, end, .15))
    if end == SHELF:
        return links == 1 and 8. <= walk.length(start, plan.points) <= 12. and 152.2 <= b <= 152.9
    return not links and plan.points == [end] and math.dist(start, end) <= 4.5


def _stop(ui, deadline):
    if (time.monotonic() >= deadline or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.is_flying() or ui.is_mounted() or ui.is_auto_fighting() or stronghold._combat(ui)):
        return FAILED
    if _protected(ui) or _close_plate(ui.device.image):
        return SKIP
    return None


def _verify(ui, spec, mesh, point, deadline):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=5.):
        state = _stop(ui, deadline)
        if state:
            return state
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (p is None or fix.plane != spec.plane or not fix.local or not all(map(math.isfinite, p))
                or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(p, point) > .85
                or ui.nav_gate_at(spec.plane, p)):
            return FAILED
        floor = _floor(mesh, p)
        expected = _floor(mesh, point)
        if floor is None or expected is None or not abs(floor - expected) <= .45:
            return FAILED
        if stronghold._objectives(ui, spec, 1) != (1, 0) or ui.device.image is not image:
            previous = None
            continue
        view = image[120:540:8, 240:1060:8]
        if (previous and math.dist(p, previous[0]) <= .3
                and np.count_nonzero(cv2.absdiff(view, previous[1]).max(axis=2) > 20) >= 8):
            if time.monotonic() >= deadline:
                return FAILED
            # Only a single dry floor is present under each observed
            # endpoint. The old combat height can be several metres off.
            ui.nav_height_set(floor, p)
            return fix
        previous = p, view.copy()
    return FAILED


def west_nest_return(ui, spec, fix, target, point, obstacles, groups):
    """Return a fresh fix for the original claim. Never interact with either object here."""
    if (spec.id != 11015 or game_lang() != 'cn' or spec.plane != 100000 or groups != 1
            or spec != minigame_spec(11015) or target != _NEST or obstacles != [(_EGG, 1.3)]
            or point != stronghold.approach_point(target, obstacles) or math.dist(fix.position, HOLLOW) > .85):
        return None
    # 15:41:28: only 7.49 m in XY, but the west lip drops 3.33 m
    # in the opposite direction. A direct precision nudge cannot climb it.
    if not ui._has_nav_context() or ui.nav_flying or ui.nav_riding:
        return FAILED
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    deadline = time.monotonic() + 65.
    current = _verify(ui, spec, mesh, HOLLOW, deadline)
    if isinstance(current, str):
        return current
    if not all(_route(ui, walk, start, end)
               for start, end in zip((current.position, *_RETURN), (*_RETURN, point[:2]))):
        return FAILED
    stopped = None

    def interrupted():
        nonlocal stopped
        stopped = _stop(ui, deadline)
        return bool(stopped)

    logger.info(f'T29 pl=11015: return from the west hollow via the east jump at {BEND}')
    mount = ui.map_mount
    try:
        ui.map_mount = False
        for dest in _RETURN:
            if interrupted():
                return stopped
            if not _route(ui, walk, current.position, dest):
                return FAILED
            wp = Waypoint(dest, height=_floor(mesh, dest), threshold=.55, precise=True,
                          timeout=24., expected_end=[interrupted])
            if ui.goto_no_chest_detour(wp) != ['arrive'] or stopped:
                return stopped or FAILED
            current = _verify(ui, spec, mesh, dest, deadline)
            if isinstance(current, str):
                return current
    finally:
        ui.map_mount = mount
    return current if _route(ui, walk, current.position, point[:2]) else FAILED
