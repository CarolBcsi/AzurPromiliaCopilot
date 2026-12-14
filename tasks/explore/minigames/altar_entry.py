"""Use the side of the main pillar where the activation prompt was visible."""
import math
import time
from dataclasses import replace

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

_STAIRS = (-461.71, 411.484)
_ENTRIES = {
    12062: ((-465.56, 414.179, 120.043), (-464.39, 413.36)),
    10200: ((-532.06, -28.14, 161.496), (-531.05, -26.74)),
}


def _lane(ui, plane, walk, start, end, pillar):
    line = walk.line(start, end)
    if (line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(plane, start, end)
            or ui.nav_gate_at(plane, start) or ui.nav_gate_at(plane, end)):
        return None
    for point in (start, *_samples(start, end, .2)):
        y = _floor(walk.mesh, point)
        if y is None or not abs(y - pillar[2]) <= .55 or math.dist(point, pillar[:2]) < 1.3:
            return None
    route = walk.mesh.route(start, end, heights=(_floor(walk.mesh, start), y), radius=.15)
    return y if route.status == 'mesh' and route.points == [end] else None


def stair_target(ui, target):
    """PL12062: the flight from the northwest landed on the pillar itself. Stop on the southeast lawn."""
    if (target.ref != 12062 or target.plane != 100000 or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return target
    spec = minigame_spec(12062)
    pillar, end = _ENTRIES[12062]
    objects = spec.objects_by_tag('main')
    if (spec.forbid_fly or spec.forbid_mount or target != spec.to_route_target()
            or len(objects) != 1 or spec.object_world_pos(objects[0]) != pillar):
        return target
    walk = ui.nav_walk(target.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    y = _floor(mesh, _STAIRS)
    if (y is None or not _clear_pad(walk, _STAIRS, y) or ui._nav_target_has_roof(target.plane, _STAIRS, height=y)
            or ui.nav_gate_at(target.plane, target.position)
            or _lane(ui, target.plane, walk, _STAIRS, end, pillar) is None):
        return target
    return replace(target, position=_STAIRS, height=y)


def _stair_view(image):
    return cv2.resize(cv2.cvtColor(image[108:552, 250:1020], cv2.COLOR_RGB2GRAY),
                      (96, 56), interpolation=cv2.INTER_AREA)


def _settled(previous, current):
    # 11:45:31: the white saddle and two fixes agreed while still falling.
    # Over 4400 of 5376 cells changed, including 1856 in the upper scenery.
    # At the verified 22:16 stance those numbers were 59-339 and 0-23.
    change = cv2.absdiff(previous, current) > 14
    return bool(8 <= np.count_nonzero(change) <= 460 and np.count_nonzero(change[:20]) <= 90)


def _walk_stairs(ui, spec, walk, initial):
    """Wait for a stable view of the actual terrace, then stop short of the pillar."""
    from tasks.explore.minigames.altar import _active, _quiet_entrance

    pillar, end = _ENTRIES[12062]
    deadline = time.monotonic() + 30.
    peak = 0.
    origin = initial
    limit = 1.1
    for step in range(9):
        previous = None
        stable = 0
        for _ in ui.loop(skip_first=False, timeout=Timer(7., count=4)):
            image = ui.device.image
            if (time.monotonic() >= deadline or getattr(image, 'shape', ()) != (720, 1280, 3)
                    or _active(ui) or not _quiet_entrance(ui) or ui.is_field_locked_on() or ui.is_world_dead()
                    or ui.is_fly_up_visible() or ui.joystick.is_down or _saddle_colour(image) != 'white'
                    or not ui.is_hp_bar()):
                return False
            hp = ui.hp_ratio()
            if not .45 < hp <= 1. or hp < peak:
                return False
            peak = hp
            fix = ui.minimap.update(image, rotation=False)
            p = fix.position
            if (p is None or not fix.local or fix.plane != spec.plane or not all(map(math.isfinite, p))
                    or not (fix.similarity >= .8 and fix.inlier >= .5) or fix.camera is None
                    or not math.isfinite(fix.camera) or math.dist(p, origin) > limit
                    or ui.nav_gate_at(spec.plane, p)):
                return False
            y = _floor(walk.mesh, p)
            tracked = ui.nav_height_here(p)
            if (y is None or not abs(y - pillar[2]) <= .55 or tracked is None or not abs(tracked - y) <= .55
                    or math.dist(p, pillar[:2]) < 1.3):
                return False
            gap = math.dist(p, end)
            if step:
                dx, dz = end[0] - origin[0], end[1] - origin[1]
                lateral = abs(dx * (p[1] - origin[1]) - dz * (p[0] - origin[0])) / math.hypot(dx, dz)
                if lateral > .42 or gap > math.dist(origin, end) + .12:
                    return False
                if gap > math.dist(origin, end) - .08:
                    previous = None
                    stable = 0
                    continue
            view = _stair_view(image)
            if (previous and math.dist(previous[0], p) <= .2
                    and abs(angle_diff(previous[1], fix.camera)) <= 7. and _settled(previous[2], view)):
                stable += 1
                if stable >= 2:
                    break
            else:
                stable = 0
            previous = p, fix.camera, view
        else:
            return False
        if step and _lane(ui, spec.plane, walk, origin, p, pillar) is None:
            return False
        if gap <= .45 and math.dist(p, pillar[:2]) <= 2.2:
            logger.info(f'T14 pl=12062: confirmed activation side at {p}')
            return True
        if (step == 8 or gap > 5.5 or _lane(ui, spec.plane, walk, p, end, pillar) is None
                or time.monotonic() >= deadline):
            return False
        # A long walk started during descent remained 1.93 m short even
        # though 开启 briefly appeared. Only an observed step permits another.
        travel = min(.72, gap - .25)
        limit = min(gap + .08, travel * 1.4 + .20)
        heading = angle_diff(bearing(p, end), fix.camera + GotoController.CONE_OFFSET)
        logger.info(f'T14 pl=12062: measured step from {p} towards {end}, gap={gap:.2f}m')
        walk_pulse(ui.device, heading, round(1000 * travel / MotionModel.WALK_SPEED))
        origin = p
    return False


def approach_main(ui, spec, pillar):
    """Walk only from a confirmed dry approach. The caller must still check the activation row."""
    from tasks.explore.minigames.altar import _active, _quiet_entrance

    if (game_lang() != 'cn' or spec.id not in _ENTRIES or spec != minigame_spec(spec.id)
            or _ENTRIES[spec.id][0] != pillar or not ui._has_nav_context()):
        return None
    end = _ENTRIES[spec.id][1]
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    initial = ui.minimap.position
    # Keep other approaches and a live, partially solved round unchanged.
    if initial is None or math.dist(initial, end) > 5.5 or _active(ui):
        return None
    if spec.id == 10200 and (initial[0] < -531.75 or initial[1] < -27.1):
        return None
    ui._mg_dismount()
    if (spec.id == 12062 and math.dist(initial, _STAIRS) <= 2.25
            and getattr(ui.device.image, 'shape', ()) == (720, 1280, 3)):
        return _walk_stairs(ui, spec, walk, initial)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        if _active(ui) or not _quiet_entrance(ui):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        p = fix.position
        if (p is None or not fix.local or fix.plane != spec.plane or not (fix.similarity >= .8 and fix.inlier >= .5)
                or math.dist(p, initial) > 1.1 or math.dist(p, end) > 6.):
            return False
        if previous is None or math.dist(p, previous) > .25:
            previous = p
            continue
        if math.dist(p, end) <= .35:
            return None
        y = _lane(ui, spec.plane, walk, p, end, pillar)
        if y is None:
            return False
        logger.info(f'T14 pl={spec.id}: approach the activation side from {p} to {end}')
        if not ui._mg_move_to(spec.plane, (*end, y), threshold=.38, allow_fly=False, speed='walk', timeout=9.):
            return False
        if _active(ui) or not _quiet_entrance(ui):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        p = fix.position
        if (p is None or not fix.local or fix.plane != spec.plane or not (fix.similarity >= .8 and fix.inlier >= .5)
                or math.dist(p, end) > .65 or not 1.1 <= math.dist(p, pillar[:2]) <= 2.2):
            return False
        height = _floor(mesh, p)
        return height is not None and abs(height - y) <= .5 and not ui.nav_gate_at(spec.plane, p)
    return False
