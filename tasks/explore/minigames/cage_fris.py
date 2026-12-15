"""Approach the two Fris rescues without boosting past the original contact checks."""
import math
from dataclasses import replace

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames import cage_entrance, cage_north
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _level_passage_pad, _stable_position
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu import _flank_clearance
from tasks.explore.minigames.stronghold_arrival import brake_touchup
from tasks.map.resource.resource import bearing
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import select_targets

PLANE = 101000
ALTAR = (676.564, 1096.729)
WEST = (903.8, 1081.8)
BANK = (1071., 1383.)


def _permitted(ui):
    return (ui.minimap.plane == PLANE and ui.nav_fly_has_stamina is False and not ui.nav_flying
            and ui._has_nav_context() and not getattr(ui, '_last_fly_lip_target', None)
            and PLANE in ui._fly_plane_confirmed_set() and ui.collectible_flight_enabled(PLANE)
            and ui.nav_fly_allowed(PLANE))


def _departure(ui, walk, expected, radius):
    p = _stable_position(ui, PLANE)
    if (p is None or not all(map(math.isfinite, p)) or math.dist(p, expected) > radius
            or not _permitted(ui) or ui.is_mounted() or ui.is_field_locked_on()
            or ui.nav_gate_at(PLANE, p)):
        return None
    y = _floor(walk.mesh, p)
    tracked = ui.nav_height_here(p)
    if (y is None or not math.isfinite(y) or (tracked is not None and not abs(y-tracked) <= 1.25)
            or ui._nav_target_has_roof(PLANE, p, height=y)):
        return None
    return p


def _flight(ui, walk, start, end, obstacles):
    """Recheck the actual line before each departure, including the terminal patrol envelopes."""
    y = _floor(walk.mesh, end)
    if (y is None or not math.isfinite(y) or not obstacles
            or _flank_clearance(start, end, obstacles) < 10.
            or ui._nav_target_has_roof(PLANE, end, height=y, start=start)
            or not _clear_flight(ui, PLANE, walk.mesh, start, end, y)
            or not ui._should_fly_shortcut(start, end, [end], walk=walk, height=y)):
        return None
    return y


def _west_stop(ui, spec, stop, walk, start, hazards):
    # 20:31:47: boosting from 33m out swept past (895,1071.1).
    # The final fix was 5.79m from group 9510. A westbound
    # approach can coast the other way and keeps its original pad.
    if not 89. <= bearing(start, WEST) <= 99.:
        return None
    y = _flight(ui, walk, start, WEST, hazards)
    if (y is None or not abs(y-225.807) <= .15 or not _clear_pad(walk, WEST, y)
            or not _level_passage_pad(walk.mesh, WEST, y)
            or any(math.dist(WEST, p) < 12.25 for p in hazards)):
        return None
    points = [spec.object_world_pos(spec.objects_by_tag(tag)[0])
              for tag in ('group01', 'trigger02', 'outCagePoint', 'cage')]
    if any(not cage_entrance._lane(ui, walk, (*WEST, y), p, hazards) for p in points):
        return None
    group, trigger, _, cage = points
    # The entire proposed stopping circle must fit all three original
    # distances. The actual live HUD and contacts are checked separately.
    if (math.dist(WEST, group[:2]) + 1.65 > 3.5 or math.dist(WEST, trigger[:2]) + 1.65 > 3.6
            or math.dist(WEST, cage[:2]) + 1.65 > 8.5 or math.dist(WEST, cage[:2]) - 1.65 < 2.25):
        return None
    for i in range(16):
        angle = math.tau*i/16
        edge = WEST[0] + 1.65*math.sin(angle), WEST[1] + 1.65*math.cos(angle)
        floor = _floor(walk.mesh, edge)
        if floor is None or not cage_entrance._lane(ui, walk, (*WEST, y), (*edge, floor), hazards):
            return None
    return replace(stop, position=WEST, target=replace(stop.target, position=WEST, height=y))


def _precision_leg(ui, route_walk, start, stop, **kwargs):
    """Keep the checked takeoff and landing in the same whole-route flight decision."""
    # 00:48:08: a 1.5 m arrival becomes a run and a walk at the same
    # destination. With only those two waypoints there is no route tail
    # and the first, non-terminal run followed 105 ground via points.
    # Preserve the measured departure as the first point on that line.
    # goto() rechecks flight eligibility, gates, roof and travel time.
    here = ui.minimap.position
    if (here is None or not math.dist(here, start) <= .02 or not _permitted(ui)
            or ui.is_mounted() or ui.is_field_locked_on() or ui.nav_gate_at(PLANE, here)
            or not ui.nav_flight_clear_of_gates(PLANE, here, stop.position)):
        return 'stuck'
    return route_walk([start], stop, threshold=1.5, **kwargs)


def approach_fris(ui, stop, route_walk):
    """Return None outside these two measured approaches. Never start, fight or award a rescue here."""
    target = getattr(stop, 'target', None)
    if (game_lang() != 'cn' or getattr(target, 'ref', None) not in (20398, 20399)
            or target.kind != 'minigame' or target.spawner != 28 or target.plane != PLANE
            or stop.kind != 'minigame' or stop.position != target.position or not _permitted(ui)):
        return None
    eastbound = target.ref == 20399
    origin, radius, pad = ((ALTAR, 10., cage_entrance.PAD) if eastbound
                           else (cage_entrance.PAD, 8., cage_north.PAD))
    # 21:47:39: the planner teleported back to the altar instead of
    # starting this leg at the previous cage. Its direct line passes
    # 7.23m from group 6245, inside the existing patrol clearance.
    from_altar = (not eastbound and ui.minimap.position is not None
                  and math.dist(ui.minimap.position, ALTAR) <= 2.25)
    if from_altar:
        origin, radius = ALTAR, 2.25
    spec = minigame_spec(target.ref)
    if (target.position != pad or ui.minimap.position is None or not math.dist(ui.minimap.position, origin) <= radius
            or not spec):
        return None
    if target != cage_entrance.entrance_target(ui, spec.to_route_target()):
        # A newly closed route to the northern pad must not silently
        # hand the known hazardous altar diagonal to the default flyer.
        return 'stuck' if from_altar else None
    walk = ui.nav_walk(PLANE)
    start = None
    if getattr(walk, 'mesh', None) is not None and walk.mesh.tags is not None and walk.mesh.vertex_y is not None:
        start = _departure(ui, walk, origin, radius)
    if start is None:
        # 12:03:06: right after the 20398 fight the checked departure from the altar refused in 1.1 s and
        # the stop failed without moving. Nothing has moved yet: hand the leg to the ordinary route.
        logger.info(f'T28 pl={target.ref}: no checked departure at {ui.minimap.position}, ordinary route')
        return None
    objects = select_targets(PLANE, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    near = [o.position for o in objects if math.dist(pad, o.position) <= 40.]
    with ui._brake_before_landing(80.), brake_touchup(ui):
        if eastbound:
            final = _west_stop(ui, spec, stop, walk, start, near)
            if not final:
                # Retain the checked original pad when the alternate
                # flight lacks clearance, still braking before the bend.
                return route_walk([], stop)
            logger.info(f'T28 pl=20399: brake before the western entrance at {WEST}')
            result = _precision_leg(ui, route_walk, start, final)
            if result == 'arrive' and (ui.minimap.position is None or not math.dist(ui.minimap.position, WEST) <= 1.65):
                return 'stuck'
            return result
        # 20:33:10: the direct flight crossed group 6245, with two bars
        # already visible 7.85m from the first guard. Stay west until
        # the bank, then make an independent eastbound approach.
        around = [o.position for o in objects if math.dist(BANK, o.position) <= 40.]
        y = _flight(ui, walk, start, BANK, around)
        if from_altar and (not 51. <= bearing(start, BANK) <= 57.
                           or _flank_clearance(start, BANK, near + around) < 14.):
            return 'stuck'
        if (y is None or not abs(y-177.27) <= .2 or not _clear_pad(walk, BANK, y)
                or not _level_passage_pad(walk.mesh, BANK, y)
                or any(math.dist(BANK, p) < 14. for p in around)
                or _flank_clearance(BANK, pad, near) < 12.
                or not _clear_flight(ui, PLANE, walk.mesh, BANK, pad, target.height)):
            return 'stuck'
        logger.info(f'T28 pl=20398: recheck the western bank at {BANK} before the northern approach')
        result = _precision_leg(ui, route_walk, start, RouteStop(BANK, 'via'), height=y)
        if result != 'arrive':
            return result
        ui._mg_dismount()
        here = _departure(ui, walk, BANK, 2.)
        if (not here or not abs(_floor(walk.mesh, here)-y) <= 1.
                or not 85. <= bearing(here, pad) <= 95.
                or _flight(ui, walk, here, pad, near) is None):
            return 'stuck'
        return route_walk([], stop, threshold=2.)
