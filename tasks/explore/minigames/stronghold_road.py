"""Recheck PL11017 from the road without walking through a guard or up to the cave wall."""
import math
import time

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets
from tasks.map.world.world import FAILED, SKIP

# The 04:56:00 pair showed three distant bars along the road, then all
# three vanished. The west and south spawns have no single dry floor.
# Neither the bars nor a 2/4 or 3/4 counter identifies a surviving group.
ROAD = ((-729.75, 12.), (-727., 19.))


def _shoulder(here, first, state):
    # 04:56:14 and 18:38:53 landed on opposite sides of the first spawn.
    if here[0] < first[0]:
        return -737.5, 10.
    # 17:23:53–17:24:03: (-733.04,6.16) settled at (-733.14,6.53).
    # From the southeast the former diagonal initially heads *into* the
    # spawn. Leave east first, then turn north on the same dry road.
    if (state == (3, 0) and math.dist(here, first) < 2.
            and here[0] - first[0] >= .35 and first[1] - here[1] >= .65):
        return -730.5, 6.5
    return -730., 9.


def _leg(ui, spec, walk, start, end, guards, hazards):
    if (math.dist(start, end) > 8.5 or ui.nav_gate_at(spec.plane, end)
            or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    # A previous walk can have ended inside the first spawn. Only allow
    # leaving on its own side, never cutting across it to the next stop.
    first = guards[0][:2]
    gap = math.dist(start, first)
    if gap < .35 or (gap < 2. and sum((x - c) * (y - x) for x, y, c in zip(start, end, first)) < 0):
        return False
    levels = []
    for p in (start, *_samples(start, end, .3)):
        y = stronghold._dry_height(walk.mesh, p)
        if (y is None or not 116. <= y <= 118.5 or (levels and abs(y - levels[-1]) > .35)
                or math.dist(p, first) < min(gap, 2.) or any(math.dist(p, g[:2]) < 8. for g in guards[1:])
                or any(math.dist(p, o.position) < (12. if o.kind in ('boss', 'kibo') else 7.) for o in hazards)):
            return False
        levels.append(y)
    path = walk.mesh.route(start, end, heights=(levels[0], levels[-1]), radius=.55)
    return (path.status == 'mesh' and path.points and math.dist(path.points[-1], end) <= .1
            and not any(hasattr(q, 'kind') for q in path.points)
            and walk.length(start, path.points) <= line.length + 1.)


def _read(ui, spec, walk, expected, deadline):
    previous = None
    stop = False
    for _ in ui.loop(skip_first=False, timeout=5.):
        image = ui.device.image
        if (time.monotonic() >= deadline or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_mounted()
                or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
            return FAILED
        if _protected(ui) or _close_plate(image):
            return SKIP
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or fix.camera is None
                or fix.similarity < .68 or fix.inlier < .42 or ui.nav_gate_at(spec.plane, here)
                or math.dist(here, spec.pos[:2]) > spec.range):
            return FAILED
        y, tracked = stronghold._dry_height(walk.mesh, here), ui.nav_height_here(here)
        state = stronghold.progress(ui, 4)
        if (y is None or tracked is None or abs(y - tracked) > 1.25 or not 116. <= y <= 118.5
                or state is None or state[1] or state[0] < expected[0]):
            return FAILED
        # Hand an encounter or a new count back to the normal loop for
        # independent verification. Never move on an interrupted frame.
        stop = stop or state != expected or stronghold._combat(ui) or ui.is_auto_fighting()
        sample = image[120:540:8, 240:1060:8].tobytes()
        if (previous and previous[0] == state and math.dist(previous[1], here) <= .35
                and abs(angle_diff(previous[2], fix.camera)) < 8. and previous[3] != sample):
            return here, fix.camera, stop
        previous = state, here, fix.camera, sample
    return FAILED


def observe_road_guard(ui, spec, here, state, deadline):
    """After watching the first spawn, stop on the road 9.7m short of the second."""
    if (game_lang() != 'cn' or spec.id != 11017 or spec.plane != 100000 or spec.type != 29
            or spec != minigame_spec(11017) or state not in ((2, 0), (3, 0))
            or not ui._has_nav_context() or deadline - time.monotonic() < 15.):
        return FAILED
    groups = spec.objects_by_tag('monster')
    if [g.expand_id for g in groups] != [24000, 24001, 24001, 24001]:
        return FAILED
    guards = [spec.object_world_pos(g) for g in groups]
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or here is None
            or math.dist(here, guards[0][:2]) > 4.5 or math.dist(here, guards[1][:2]) > 32.):
        return FAILED
    shoulder = _shoulder(here, guards[0][:2], state)
    route = (shoulder, *ROAD)
    hazards = [o for o in select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
               if math.dist(o.position, guards[0][:2]) < 30.]
    for a, b in zip((here, *route), route):
        if not _leg(ui, spec, walk, a, b, guards, hazards):
            logger.info(f'T29 pl=11017: road check stopped before {a} -> {b}, HUD={state}')
            return FAILED
    logger.info(f'T29 pl=11017: check the road from {here} via {shoulder}, HUD={state}')
    last, gap = here, None
    for _ in range(24):
        reading = _read(ui, spec, walk, state, deadline)
        if isinstance(reading, str):
            return reading
        pos, camera, stop = reading
        if (math.dist(last, pos) > (.5 if gap is None else 1.9) or time.monotonic() >= deadline
                or not ui.nav_flight_clear_of_gates(spec.plane, last, pos)):
            return FAILED
        if stop:
            return 'watch'
        if gap is None and _shoulder(pos, guards[0][:2], state) != shoulder:
            return FAILED
        if gap is not None and math.dist(pos, route[0]) > gap - .1:
            return FAILED
        ui.nav_height_track(pos)
        if math.dist(pos, route[0]) <= .85:
            route = route[1:]
        if not route:
            view = bearing(pos, guards[1])
            if abs(angle_diff(view, camera)) > 18. and not ui.camera_set(view, threshold=15, trials=2):
                return FAILED
            return 'watch'
        if deadline - time.monotonic() < 3. or not _leg(ui, spec, walk, pos, route[0], guards, hazards):
            return FAILED
        last, gap = pos, math.dist(pos, route[0])
        duration = min(900, max(180, round((gap - .4) * 1000 / MotionModel.WALK_SPEED)))
        walk_pulse(ui.device, bearing(pos, route[0]) - camera - GotoController.CONE_OFFSET, duration)
        ui._mg_settle(.45)
    return FAILED
