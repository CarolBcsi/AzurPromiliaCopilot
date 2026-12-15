"""Approach PL10222 along the long axis of its upper deck from the western field."""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _level_passage_pad, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.purification_entry import _quiet
from tasks.explore.minigames.stronghold_arrival import brake_touchup
from tasks.explore.minigames.totem_entry import _pedestal_floor, _upper_floor, totem_route_target
from tasks.map.control.waypoint import Waypoint
from tasks.map.keywords import Teleport
from tasks.map.resource.resource import bearing
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import select_targets

WEST = (600., -260.)
DECK = (647.2, -257.9)
# 12-15 08:23 (wave cl): the precise flight from WEST reached (646.0,-258.7), then the drop-landing carried
# the hero 9.7 m on east, off the 255.8 m deck (x 642-652) to 232 m. 12-14 17:02 carried 3.6 m. Aim 4.5 m
# short of DECK on the same line so a carry of 3.6-9.7 m lands at x 646-652.
AIM = (DECK[0] - 4.5 * (DECK[0] - WEST[0]) / math.dist(WEST, DECK),
       DECK[1] - 4.5 * (DECK[1] - WEST[1]) / math.dist(WEST, DECK))
_BASE = (647.989, -259.218, 256.35)


def _allowed(ui):
    return (ui.nav_fly_has_stamina is False and not ui.nav_flying and ui.minimap.plane == 100000
            and ui._has_nav_context() and 100000 in ui._fly_plane_confirmed_set()
            and ui.collectible_flight_enabled(100000) and ui.nav_fly_allowed(100000))


def _stationary(ui):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        if not _quiet(ui) or ui.is_mounted():
            return None
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        if fix.plane != 100000:
            return None
        here = fix.position
        if (not fix.local or here is None or not all(map(math.isfinite, here))
                or not (fix.similarity >= .8 and fix.inlier >= .5)):
            previous = None
            continue
        if ui.nav_gate_at(100000, here):
            return None
        view = image[120:540:8, 240:1060:8].tobytes()
        if previous and previous[1] != view and math.dist(previous[0], here) <= .3:
            return here
        previous = here, view
    return None


def _ground(ui, mesh, point, *, origin=False):
    height = _floor(mesh, point)
    tracked = ui.nav_height_here(point)
    if height is None and origin:
        # Node 1000004 has a dry 104.78 m landing above 101.46 m water.
        # Only the tracked node height can distinguish the two layers.
        node = Teleport.instances[1000004]
        if tracked is None or math.dist(node.landing, point) > 2.:
            return None
        height = _upper_floor(mesh, point, node.landing_height)
    if (height is None or not math.isfinite(height)
            or (tracked is not None and not abs(height - tracked) <= 1.)
            or ui._nav_target_has_roof(100000, point, height=height)):
        return None
    return height


def _deck_height(ui, mesh):
    y = _upper_floor(mesh, DECK, _BASE[2])
    if (y is None or not abs(y - 255.759) <= .15 or ui._nav_target_has_roof(100000, DECK, height=y)
            or ui.nav_gate_at(100000, DECK) or ui.nav_gate_at(100000, _BASE[:2])):
        return None
    # 12:29 and 12:30: two southeast approaches carried 2.84 and
    # 2.11 m east and 2.82 m south, past the southern edge. Require
    # room to coast east and a continuous walk back to the pedestal.
    for dx in (-.5, 0., 2., 4.):
        for dz in (-1., 0., 1.):
            p = DECK[0] + dx, DECK[1] + dz
            if (not ui.nav_flight_clear_of_gates(100000, p, _BASE[:2])
                    or any(_upper_floor(mesh, q, y) is None for q in (p, *_samples(p, _BASE[:2], .25)))):
                return None
    path = mesh.route(DECK, _BASE[:2], heights=(y, _BASE[2]), radius=.2)
    return y if path.status == 'mesh' and path.points == [_BASE[:2]] else None


def _eastward(ui, walk, point, y):
    return (math.dist(point, WEST) <= 4.2 and 82. <= bearing(point, DECK) <= 92.
            and _clear_flight(ui, 100000, walk.mesh, point, DECK, y)
            and ui._should_fly_shortcut(point, DECK, [DECK], walk=walk, height=y))


def _skip(gate):
    """Wave 9 12:53: the staged approach was skipped twice with no trace. Say which gate declined it."""
    logger.info(f'T16 pl=10222: staged deck approach declined at gate {gate}')
    return None


def staged_totem_flight(ui, stop, route_walk):
    """Return None outside the verified route. After leaving it, never retry by walking below the deck."""
    target = getattr(stop, 'target', None)
    if (game_lang() != 'cn' or getattr(target, 'ref', None) != 10222 or target.spawner != 16
            or target.plane != 100000 or stop.kind != 'minigame'):
        return None
    if math.dist(stop.position, target.position) > 3. or getattr(ui, '_last_fly_lip_target', None):
        return _skip(f'1 position {stop.position} vs {target.position}')
    if not _allowed(ui):
        return _skip(f'1 flight: stamina={ui.nav_fly_has_stamina} flying={ui.nav_flying} '
                     f'plane={ui.minimap.plane} context={ui._has_nav_context()}')
    spec = minigame_spec(10222)
    # 10:55 (wave 7b): with flight stamina known the route kept the plain challenge target (648.0,-257.2),
    # this staged approach declined it, and the direct flight dropped onto the 204-211 m floor below the deck.
    # Take either the plain target or the adjusted ledge target.
    if (not spec or spec.type != 16 or spec.target_3star_score != 17 or spec.forbid_fly or spec.forbid_mount
            or target not in (spec.to_route_target(), totem_route_target(ui, spec.to_route_target()))
            or len(spec.objects_by_tag('base')) != 1 or spec.object_world_pos(spec.objects_by_tag('base')[0]) != _BASE):
        return _skip(2)
    start = ui.minimap.position
    if (start is None or not all(map(math.isfinite, start)) or math.dist(start, WEST) < 55.
            or start[0] >= WEST[0] or ui.nav_gate_at(100000, WEST)):
        return _skip(3)
    walk = ui.nav_walk(100000)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return _skip(4)
    field = _floor(mesh, WEST)
    y = _deck_height(ui, mesh)
    if (field is None or not abs(field - 208.417) <= .2 or y is None
            or not _clear_pad(walk, WEST, field) or not _level_passage_pad(mesh, WEST, field)
            or ui._nav_target_has_roof(100000, WEST, height=field) or not _eastward(ui, walk, WEST, y)):
        return _skip(5)
    hazards = select_targets(100000, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(WEST, obj.position) < 24.5 for obj in hazards):
        return _skip(6)
    here = _stationary(ui)
    if here is None or not _allowed(ui):
        return 'stuck'
    if math.dist(start, here) > 2.:
        return _skip('7 moved')
    if _ground(ui, mesh, here, origin=True) is None:
        return _skip('7 ground')
    if not _clear_flight(ui, 100000, mesh, here, WEST, field):
        return _skip('7 flight path')
    # 14:44 (wave 11): declined here from the node landing, after which the ordinary route flew anyway and
    # landed off the deck. The route's own choice to fly stands in for the shortcut estimate.
    logger.info(f'T16 pl=10222: approach the upper deck from the western field at {WEST}')
    with ui._brake_before_landing(64.), brake_touchup(ui):
        result = route_walk([], RouteStop(WEST, 'via'), threshold=2., height=field)
        if result != 'arrive':
            return result
        here = _stationary(ui)
        if here is None or not _allowed(ui):
            return 'stuck'
        actual = _ground(ui, mesh, here)
        if (actual is None or abs(actual - field) > 1.25 or not _eastward(ui, walk, here, y)
                or ui.nav_gate_at(100000, WEST) or ui.nav_gate_at(100000, stop.position)
                or _deck_height(ui, mesh) != y):
            return 'stuck'
        # A normal route retry walked from 213.4 m to the same XY and
        # reported arrival. Make one precise flight, with no such fallback.
        waypoint = Waypoint(AIM, threshold=1.5, height=y, precise=True,
                            expected_end=[check for check, _ in ui.world_interrupts()])
        result = ui._goto_fly(waypoint, end=True)
        if result != ['arrive']:
            return result[-1] if result and result[-1] in ('lost', 'timeout', 'combat') else 'stuck'
    here = _stationary(ui)
    tracked = ui.nav_height_here(here) if here is not None else None
    if (here is None or math.dist(here, DECK) > 5.5 or not _allowed(ui)
            or tracked is None or not math.isfinite(tracked) or ui.nav_gate_at(100000, _BASE[:2])
            or not _pedestal_floor(ui, spec, here, _BASE)):
        logger.warning('T16 pl=10222: could not confirm the pedestal layer after flight')
        return 'stuck'
    return 'arrive'
