"""Approach the PL10107 ledge and PL20116 riverbank signs on foot from a dry landing."""
import math
from dataclasses import replace

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets
from tasks.map.control.waypoint import Waypoint
from tasks.map.route.walk import load_walk

_ENTRANCES = {10107: (100000, 6040100), 20116: (101000, 6040210)}
WEST_BANK = (329., -282.)
# Open ground to take off from, straight up, when the route walks in to a ledge pad. PL10107 12-19: from
# the route's last ground points (-121.5, 663.6) and (-119.5, 664.1) the flight to the pad drifted under
# the 130 m overhang to the north-east and stalled 11-24 m out three times (08:57, 10:32); from
# (-122.9, 662.1) it went up and landed on the pad in 2.6 s (07:20). A route that flies in from afar
# lands on the pad by itself and keeps doing so (05:43, 11:44 landed on the ledge roof).
TAKEOFF = {10107: (-122.9, 662.1)}
# The middle of the ledge the pad is on: walk mesh layer over 140 m at x -135..-126.4, z 653.5..660
LEDGE = {10107: (-131., 657.)}


def _applies(spec):
    if (not spec or spec.id not in _ENTRANCES or game_lang() != 'cn' or spec.type != 2
            or spec.forbid_fly or spec.forbid_mount or spec.parsed_params().get('MountType') != '1'):
        return False
    plane, spawner = _ENTRANCES[spec.id]
    signs = spec.objects_by_tag('entrance')
    return (spec.plane == plane and len(signs) == 1 and signs[0].spawner == spawner
            and spec.object_world_pos(signs[0]) == spec.pos)


def _upper(mesh, point, height):
    """Keep dry ground at the expected height, with nothing above it."""
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)]
    if not layers:
        return False
    top = max(layers, key=lambda t: mesh.height(t, point))
    return mesh.tags[top] != WATER_TAG and abs(mesh.height(top, point) - height) <= 2.


def _walk_in(walk, here, height, sign):
    """Require a short directed route and dry ground under the actual walk."""
    line = walk.line(here, sign[:2])
    if line.is_blocked or line.water or line.steep:
        return False
    mesh = walk.mesh
    route = mesh.route(here, sign[:2], heights=(height, sign[2]), radius=.6)
    if (route.status != 'mesh' or not route.points or any(hasattr(q, 'kind') for q in route.points)
            or math.dist(route.points[-1], sign[:2]) > .6):
        return False
    if walk.length(here, route.points) > math.dist(here, sign[:2]) + .8:
        return False
    return all(_upper(mesh, p, sign[2]) for p in _samples(here, sign[:2], .4))


def _west_bank(walk, target, sign):
    """PL20116: verify the dry bank and the walk from the full 2.6m arrival circle."""
    # 01:42:24 landed in water at (336.65,-274.21). The sign has
    # missing ground 2.6m east of it. One metre farther west than this
    # pad the southern end of the arrival circle is too low to walk in.
    height = _floor(walk.mesh, WEST_BANK)
    if (height is None or abs(height - sign[2]) > 1.5 or not 3.5 <= math.dist(WEST_BANK, sign[:2]) <= 4.
            or not _walk_in(walk, WEST_BANK, height, sign)):
        return target
    hazards = select_targets(target.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(h.position, WEST_BANK) < 16. for h in hazards):
        return target
    for i in range(24):
        theta = math.tau * i / 24
        dx, dz = math.sin(theta), math.cos(theta)
        edge = WEST_BANK[0] + 4. * dx, WEST_BANK[1] + 4. * dz
        line = walk.line(WEST_BANK, edge)
        if line.water or line.steep or line.is_blocked:
            return target
        for sample in _samples(WEST_BANK, edge, .5):
            floor = _floor(walk.mesh, sample)
            if floor is None or abs(floor - height) > 1.25:
                return target
        arrival = WEST_BANK[0] + 2.6 * dx, WEST_BANK[1] + 2.6 * dz
        floor = _floor(walk.mesh, arrival)
        if floor is None or not _walk_in(walk, arrival, floor, sign):
            return target
    return replace(target, position=WEST_BANK, height=height)


def race_route_target(target):
    """Use a dry approach with room for dismount drift. Retain the sign's route key."""
    spec = minigame_spec(target.ref)
    if not _applies(spec) or target != spec.to_route_target():
        return target
    walk = load_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return target
    if spec.id == 20116:
        return _west_bank(walk, target, spec.pos)
    x, z, y = spec.pos
    # 16:15:46: the inbound fix (-123.5,655.8) had only the 107.76m
    # valley. At the 145m sign the two layers overlap. A 2.2m overshoot
    # left the reported landing just 0.1m from another ambiguous patch.
    if (not _upper(mesh, target.position, y)
            or not any(mesh.contains(t, target.position) and mesh.height(t, target.position) < y - 20.
                       for t in mesh.candidates(target.position))):
        return target
    # The north-west shoulder has a single walkable floor for the last
    # 1.5m of landing error and upper ground over the larger flight circle.
    for angle in (140, 135, 130):
        a = math.radians(angle)
        p = x + 4. * math.cos(a), z + 4. * math.sin(a)
        height = _floor(mesh, p)
        if height is None or abs(height - y) > 1.5:
            continue
        if not _walk_in(walk, p, height, spec.pos):
            continue
        for i in range(16):
            theta = math.tau * i / 16
            edge = p[0] + 3. * math.cos(theta), p[1] + 3. * math.sin(theta)
            if not all(_upper(mesh, q, y) and (math.dist(q, p) > 1.51 or _floor(mesh, q) is not None)
                       for q in _samples(p, edge, .51)):
                break
        else:
            return replace(target, position=p, height=height)
    return target


def brake_at_race_pad(ui, stop):
    """Keep the final approach to a verified race landing free of mount dashes."""
    target = getattr(stop, 'target', None)
    if (getattr(target, 'ref', None) not in _ENTRANCES or target.plane != _ENTRANCES[target.ref][0]
            or target.position != stop.position
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return False
    spec = minigame_spec(target.ref)
    if not _applies(spec):
        return False
    original = spec.to_route_target()
    return (target != original and target == race_route_target(original)
            and not ui.nav_gate_at(spec.plane, target.position)
            and not ui.nav_gate_at(spec.plane, original.position)
            and ui.nav_flight_clear_of_gates(spec.plane, target.position, original.position))


def approach_race_sign(ui, spec):
    """True also means a normal ground arrival. Only stage a verified free flyer."""
    if (not _applies(spec) or ui.nav_fly_has_stamina is not False
            or not ui.nav_fly_plane_allowed(plane=spec.plane)):
        return True
    original = spec.to_route_target()
    pad = race_route_target(original)
    here = ui.minimap.position
    radius = 2.6 if spec.id == 20116 else 2.5
    if pad == original or here is None or math.dist(here, pad.position) > radius:
        return True
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return False
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui._mg_is_challenge_hud():
        return False
    ui._mg_dismount()
    last = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        if (not ui.is_in_main() or ui.is_mounted() or ui.is_flying() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui._mg_is_challenge_hud()):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or fix.similarity < .68 or fix.inlier < .42):
            last = None
            continue
        # A cached landing height may be the planned endpoint. Require
        # an unambiguous mesh floor at the observed position as well.
        height = _floor(mesh, here)
        if height is None or abs(height - pad.height) > 1. or math.dist(here, pad.position) > radius:
            return False
        if last is None or math.dist(last, here) > .35:
            last = here
            continue
        if (not ui.nav_flight_clear_of_gates(spec.plane, here, original.position)
                or not _walk_in(walk, here, height, spec.pos)):
            return False
        # Stop just inside the ordinary 1.8m interaction check. A run
        # through the marker can go over the south-east edge of the ledge.
        logger.info(f'T02 pl={spec.id}: walk from the landing at {here}, floor={height:.1f}m')
        return ui._mg_move_to(spec.plane, spec.pos, threshold=1.5, speed='walk', allow_fly=False, timeout=8.)
    return False


def climb_onto_pad(ui, stop, via, route_walk):
    """
    Walk the ground way to the TAKEOFF point instead of taking off from its last point, climb straight
    up past the ledge, stop over the pad and come down onto it circling.

    Args:
        route_walk: The route's own walk, (via, stop, height=) -> result

    Returns:
        str: The route result, 'arrive' only when on the pad
    """
    from tasks.map.route.planner import RouteStop

    target = stop.target
    spec = minigame_spec(target.ref)
    point = TAKEOFF[spec.id]
    walk = load_walk(spec.plane)
    floor = _floor(walk.mesh, point)
    if floor is None or target.height is None or floor > target.height - 20.:
        return route_walk(via, stop)
    logger.info(f'T02 pl={spec.id}: walking in to the take-off {point}, then straight up onto the pad {stop.position}')
    # On foot all the way: flown in to the ground point, the route dropped onto the ledge roof instead and
    # walked off from there (12-19 11:44)
    flying = getattr(ui, 'NAV_FLY', True)
    ui.NAV_FLY = False
    try:
        result = route_walk(via, RouteStop(position=point, kind='goto'), height=floor)
    finally:
        ui.NAV_FLY = flying
    if result != 'arrive':
        return result
    # The flight drop-lands within about 5 m of where it aims (16:56 4.8 m, 19:16 5.2 m east, off the
    # ledge's edge at x -126.4). Aim at the middle of the ledge, the race walks from there to the sign.
    aim = LEDGE[spec.id]
    climb = target.height - floor + 6.
    # The buttons climb at about 4.5 m/s in flight (race_pilot.CLIMB)
    if not ui.fly_takeoff(climb_s=climb / 4.5):
        return 'stuck'
    # The pad's own height: 3 m over it read the 143.1 m landing as below the target layer (00:32:21)
    ui._goto_fly(Waypoint(aim, threshold=2., height=target.height, precise=True), end=True)
    ui._mg_dismount()
    # 16:56:16 the flight drop-landed 4.8 m from the pad, on the ledge roof that reaches (-134.2, 659.4)
    # (11:44, y 142.8). Near enough: the race walks to the sign, and climbs to it if it is a layer up.
    here = ui.minimap.position
    if here is None or math.dist(here, aim) > 6.:
        return 'stuck'
    # 18:03:48 down on the ledge at (-126.33, 657.18), 144.9 m, yet the walk still held the floor's height,
    # and the race's move to the sign took off again and dropped off the ledge edge to 107.7 m
    layers = [float(walk.mesh.height(t, here)) for t in walk.mesh.candidates(here, radius=1.)
              if walk.mesh.contains(t, here)]
    if layers and max(layers) > target.height - 5.:
        ui.nav_height_set(max(layers), here)
        # 06:14:46 down on the ledge 2.4 m from the pad, and the stop failed its arrival check: walk
        # the last metres across the ledge
        ui._mg_move_to(spec.plane, (stop.position[0], stop.position[1], target.height), threshold=1.,
                       speed='walk', allow_fly=False, timeout=6.)
    return 'arrive'
