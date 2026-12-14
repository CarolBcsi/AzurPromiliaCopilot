"""Avoid a late flight dash and a second dash on landing at the measured nests."""
import math
import time
from contextlib import contextmanager

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.stronghold import stronghold_route_target
from tasks.map.keywords import Teleport

# Known approaches only. The last two columns are the stop and its
# ground elevation, not a replacement for the route's target height.
_FRIS = {
    20091: (1010010, (651.65, 1082.33), 273.07),
    20094: (1010010, (677.39, 1317.91), 268.35),
    20322: (1010005, (678.12, -62.37), 236.01),
}


def brake_fris(ui, stop, via):
    """Suppress terminal boosts on an existing flight. Never choose a different path or layer."""
    target = getattr(stop, 'target', None)
    if (getattr(target, 'ref', None) not in _FRIS or target.plane != 101000 or target.spawner != 29
            or target.kind != 'minigame' or target.position != stop.position or game_lang() != 'cn'
            or not isinstance(via, (tuple, list))
            or ui.nav_fly_has_stamina is not False or ui.minimap.plane != target.plane
            or ui.minimap.position is None or getattr(ui, '_last_fly_lip_target', None)
            or not ui._has_nav_context() or not ui.collectible_flight_enabled(target.plane)
            or not ui.nav_fly_allowed(target.plane)):
        return False
    spec = minigame_spec(target.ref)
    if (not spec or spec.forbid_fly or spec.forbid_mount or spec.is_three_star
            or target != stronghold_route_target(spec.to_route_target())):
        return False
    ident, point, elevation = _FRIS[target.ref]
    here = ui.minimap.position
    node = Teleport.instances.get(ident)
    if (not node or node.arrival_plane_id != spec.plane or not node.landing or target.position != point
            or not all(map(math.isfinite, here)) or math.dist(here, node.landing) > 9.5
            or any(ui.nav_gate_at(spec.plane, p) for p in (here, point, spec.pos[:2]))
            or not ui.nav_flight_clear_of_gates(spec.plane, here, point)
            or ui._nav_target_has_roof(spec.plane, point, height=target.height, start=here)):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    floor, start = _floor(mesh, point), _floor(mesh, here)
    if floor is None or not abs(floor - elevation) <= .15 or start is None or not math.isfinite(start):
        return False
    # PL20091 has two drop links. The 47.5 m ground path qualified for
    # flight even when the 28.8 m straight segment alone did not.
    return ui._should_fly_shortcut(here, point, [*via, point], walk=walk, height=target.height)


@contextmanager
def brake_touchup(ui):
    """PL11017: the flight ended 10.77m past the pad. Two ground dashes crossed it again."""
    inherited = 'DASH_REMAIN' not in vars(ui)
    previous = ui.DASH_REMAIN
    try:
        ui.DASH_REMAIN = max(previous, 15.)
        yield
    finally:
        if inherited:
            del ui.DASH_REMAIN
        else:
            ui.DASH_REMAIN = previous


def arrival_height(ui, stop):
    """Return a verified pad height for these direct approaches, None to preserve the original route."""
    target = getattr(stop, 'target', None)
    if (getattr(target, 'ref', None) not in (11017, 11021) or target.spawner != 29 or target.kind != 'minigame'
            or target.plane != 100000 or target.position != stop.position or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or ui.minimap.plane != target.plane
            or ui.minimap.position is None or getattr(ui, '_last_fly_lip_target', None)
            or not ui._has_nav_context() or not ui.collectible_flight_enabled(target.plane)
            or not ui.nav_fly_allowed(target.plane)):
        return None
    spec = minigame_spec(target.ref)
    if (not spec or spec.forbid_fly or spec.forbid_mount or spec.is_three_star
            or target != stronghold_route_target(spec.to_route_target())):
        return None
    here, point = ui.minimap.position, target.position
    if (not all(map(math.isfinite, here)) or math.dist(here, point) < 20.
            or any(ui.nav_gate_at(spec.plane, p) for p in (here, point, spec.pos[:2]))
            or not ui.nav_flight_clear_of_gates(spec.plane, here, point)):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    y = _floor(mesh, point)
    if (y is None or not math.isfinite(y) or not _clear_pad(walk, point, y)
            or ui._nav_target_has_roof(spec.plane, point, height=y)):
        return None
    if spec.id == 11017:
        # This nest already has an adjusted ground approach. Only delay
        # the two types of dash. Keep its assigned height and route.
        if math.dist(point, (-732.29, .27)) > .1 or abs(y - target.height) > .5:
            return None
        return target.height
    # PL11021's pin floats 13.47m above the only dry surface. The second
    # flight ended over the 139.44m valley 4m from the nest. Never reduce
    # the height of another pin or use the nest's overlapping two floors.
    guards = spec.objects_by_tag('monster')
    if (target != spec.to_route_target() or len(guards) != 1 or guards[0].expand_id != 5359
            or not 13. <= target.height - y <= 14. or abs(y - 159.19) > .3):
        return None
    guard = spec.object_world_pos(guards[0])
    guard_floor = _floor(mesh, guard[:2])
    if (guard_floor is None or not math.isfinite(guard_floor) or abs(guard_floor - y) > .5
            or abs(guard[2] - guard_floor) > .6
            or not _clear_flight(ui, spec.plane, mesh, here, point, y)):
        return None
    for i in range(24):
        angle = math.tau * i / 24
        rim = point[0] + 3. * math.sin(angle), point[1] + 3. * math.cos(angle)
        if not ui.nav_flight_clear_of_gates(spec.plane, point, rim):
            return None
        for sample in _samples(point, rim, .5):
            floor = _floor(mesh, sample)
            if floor is None or not math.isfinite(floor) or abs(floor - y) > .5:
                return None
    logger.info(f'T29 pl=11021: landing height {y:.2f}m, pin height {target.height:.2f}m')
    return y


def ridge_nest_landing(ui, stop, landing, walker):
    """Observe PL11021 from the verified pad. The encounter still needs its own HUD and counters."""
    from assets.base.popup.asset import GET_REWARD
    from tasks.combat.field import FIELD_RETREAT_HP
    from tasks.explore.minigames.camp_boundary import PursuitStopped
    from tasks.explore.minigames.stronghold_edge import RIDGE, _check, _clear, _walk

    spec = minigame_spec(11021)
    if (game_lang() != 'cn' or not spec or stop.target != spec.to_route_target()
            or stop.position != spec.pos[:2] or landing is None or not abs(landing - 159.19) <= .3):
        return 'stuck'
    # arrival_height verified all 24 spokes out to 3 m. At 17:20:37
    # the 2.90 m landing was on that floor, but chasing the pin around
    # the tree led to a second flight onto the cliff edge.
    result = walker([], stop, threshold=3., height=landing)
    if result != 'arrive':
        return result
    walk = _walk(ui, spec)
    if walk is None:
        return 'stuck'
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        stamp = time.monotonic()
        image = ui.device.image
        try:
            fix = _check(ui, walk, spec.id)
        except PursuitStopped as exc:
            logger.info(f'T29 pl=11021: landing not confirmed, {exc}')
            return 'stuck'
        here = fix.position
        # A blocked waypoint may also report arrival. At (-492.11,125.95)
        # the pin was within 3 m but the guard was 6.2 m away, outside
        # the 5.5 m shelf. Require the actual layer and both direct paths.
        if (math.dist(here, stop.position) > 3. or ui.appear(GET_REWARD) or ui.is_world_dead()
                or not ui.is_hp_bar() or not FIELD_RETREAT_HP < ui.hp_ratio() <= 1.
                or not _clear(ui, walk, here, stop.position, spec.id)
                or not _clear(ui, walk, here, RIDGE, spec.id) or image is not ui.device.image):
            return 'stuck'
        sample = image[60:600:8, 150:1100:8]
        if (previous and 0. < stamp - previous[0] <= 2. and math.dist(previous[1], here) <= .35
                and np.count_nonzero(cv2.absdiff(previous[2], sample).max(axis=2) > 20) >= 8):
            logger.info(f'T29 pl=11021: upper landing verified at {here}, recheck the objectives')
            return 'arrive'
        previous = stamp, here, sample.copy()
    return 'stuck'
