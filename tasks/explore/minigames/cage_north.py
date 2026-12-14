"""Approach the PL20398 rescue from the dry bank north of the cage."""
import math
import time
from dataclasses import replace

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames.cage_pursuit import _guard_view, engaged_after_walk
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets

PLANE = 101000
PAD = (1101.3, 1383.)
STAND = (1100.9, 1378.2)
CAGE = (1103.565, 1374.405, 184.946)
TRIGGER = (1099.881, 1377.393, 184.628)
GROUP = (1097.76, 1377.73, 184.347)


def _layout(spec):
    if (game_lang() != 'cn' or not spec or spec.id != 20398 or spec.plane != PLANE or spec.type != 28
            or spec != minigame_spec(20398) or spec.pos != CAGE or spec.forbid_mount or spec.forbid_fly
            or spec.is_three_star):
        return False
    for tag, spawner, point in (('cage', 6021880, CAGE), ('trigger02', 6040030, TRIGGER), ('group01', 99010, GROUP)):
        rows = spec.objects_by_tag(tag)
        if (len(rows) != 1 or rows[0].spawner != spawner or spec.object_world_pos(rows[0]) != point
                or tag == 'group01' and rows[0].expand_id != 9511):
            return False
    return True


def _obstacles():
    return [h.position for h in select_targets(PLANE, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
            if math.dist(h.position, PAD) <= 35.]


def _lane(ui, walk, start, end, obstacles):
    if (not obstacles or math.dist(start, end) > 8.6 or not ui.nav_flight_clear_of_gates(PLANE, start, end)):
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    last = _floor(walk.mesh, start)
    if last is None:
        return False
    for p in (start, *_samples(start, end, .25)):
        y = _floor(walk.mesh, p)
        if (y is None or not 184.6 <= y <= 187.4 or abs(y - last) > .4 or ui.nav_gate_at(PLANE, p)
                or math.dist(p, CAGE[:2]) < 4. or any(math.dist(p, h) < 10. for h in obstacles)):
            return False
        last = y
    plan = walk.plan(start, end, radius=.25, heights=(_floor(walk.mesh, start), last))
    return plan.status in ('straight', 'mesh') and plan.points == [end] and not hasattr(plan.points[0], 'kind')


def north_target(ui, target):
    """Keep the original key, flight eligibility and all ordinary route checks."""
    spec = minigame_spec(20398)
    if (not _layout(spec) or target != spec.to_route_target() or ui.nav_fly_has_stamina is not False
            or not ui._has_nav_context() or not ui.collectible_flight_enabled(PLANE) or not ui.nav_fly_allowed(PLANE)
            or PLANE not in ui._fly_plane_confirmed_set()):
        return target
    walk = ui.nav_walk(PLANE)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    height = _floor(mesh, PAD)
    hazards = _obstacles()
    if (height is None or not abs(height - 186.09) <= .3 or not _clear_pad(walk, PAD, height)
            or ui._nav_target_has_roof(PLANE, PAD, height=height) or not hazards
            or any(math.dist(PAD, h) < 13.6 for h in hazards)
            or any(ui.nav_gate_at(PLANE, p) for p in (PAD, STAND, TRIGGER[:2], GROUP[:2], CAGE[:2]))
            or not ui.nav_flight_clear_of_gates(PLANE, PAD, CAGE[:2])
            or not _lane(ui, walk, PAD, STAND, hazards)):
        return target
    # 16:17:23 stopped 2.95 m beyond the cage. Survey the wider
    # arrival disc as well as the actual landing after dismount.
    for i in range(24):
        angle = math.tau * i / 24
        edge = PAD[0] + 3.6 * math.sin(angle), PAD[1] + 3.6 * math.cos(angle)
        y = _floor(mesh, edge)
        if (y is None or abs(y - height) > 1.25 or not _lane(ui, walk, PAD, edge, hazards)
                or ui._nav_target_has_roof(PLANE, edge, height=y) or not _lane(ui, walk, edge, STAND, hazards)):
            return target
    return replace(target, position=PAD, height=height)


def approach_north(ui, spec):
    """Only take measured steps. A first contact still needs the ordinary independent encounter review."""
    from tasks.explore.minigames.escort import _rescue_frame

    start = ui.minimap.position
    if (not _layout(spec) or not ui._has_nav_context() or start is None or not math.dist(start, PAD) <= 3.6):
        return None
    walk = ui.nav_walk(PLANE)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    hazards = _obstacles()
    deadline = time.monotonic() + 15.
    previous = view = origin = None
    peak_hp = 0.
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(15., count=3)):
        now = time.monotonic()
        image = ui.device.image
        if (now >= deadline or getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main()
                or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or not _rescue_frame(image)
                or ui.is_mounted() or ui.is_flying() or ui.is_fly_up_visible() or ui.joystick.is_down
                or ui.is_world_dead() or ui.nav_interrupted() or _saddle_colour(image) != 'white'
                or not ui.is_hp_bar() or boss_hp_ratio(image) is not None
                or boss_active_layer_ratio(image) is not None):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        hp = ui.hp_ratio()
        if (not fix.local or fix.plane != PLANE or p is None or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.camera))) or not (fix.similarity >= .85 and fix.inlier >= .5)
                or not .45 < hp <= 1. or hp < peak_hp or _protected(ui) or _close_plate(image)
                or not hazards or any(math.dist(p, other) < 10. for other in hazards) or ui.nav_gate_at(PLANE, p)):
            return False
        peak_hp = hp
        y, tracked = _floor(mesh, p), ui.nav_height_here(p)
        if (y is None or tracked is None or not abs(y - tracked) <= 1.25
                or ui._nav_target_has_roof(PLANE, p, height=y)):
            return False
        gap = math.dist(p, STAND)
        if origin is None:
            if math.dist(p, PAD) > 3.6 or not abs(y - 186.09) <= 1.25:
                return False
        else:
            if (math.dist(origin, p) > 1.75 or gap > math.dist(origin, STAND) + .1):
                return False
            if gap > math.dist(origin, STAND) - .08:
                previous = None
                continue
            if not _lane(ui, walk, origin, p, hazards):
                return False
        active = engaged_after_walk(ui) or ui.is_field_locked_on()
        in_range = _guard_view(ui, spec, walk, fix, TRIGGER, GROUP, CAGE)
        if active and not in_range:
            return False
        sample = image[120:540:8, 240:1060:8]
        if view is not None and np.count_nonzero(cv2.absdiff(view, sample).max(axis=2) > 20) < 8:
            continue
        view = sample.copy()
        if (not previous or math.dist(previous[0], p) > .2 or abs(angle_diff(previous[1], fix.camera)) > 6.
                or previous[2:] != (active, in_range)):
            previous = p, fix.camera, active, in_range
            continue
        if in_range:
            logger.info(f'T28 pl=20398: recheck the first guards from the northern bank at {p}')
            return True
        if steps >= 9 or gap < .25 or not _lane(ui, walk, p, STAND, hazards):
            return False
        travel = min(1.05, gap - .08)
        coast = min(1.75, travel + .3)
        beyond = tuple(a + (b - a) * coast / gap for a, b in zip(p, STAND))
        if not _lane(ui, walk, p, beyond, hazards) or time.monotonic() - now > .8 or time.monotonic() >= deadline:
            return False
        heading = angle_diff(bearing(p, STAND), fix.camera + GotoController.CONE_OFFSET)
        walk_pulse(ui.device, heading, round(1000 * travel / MotionModel.WALK_SPEED))
        previous, origin = None, p
        steps += 1
    return False
