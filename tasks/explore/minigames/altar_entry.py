"""Use the side of the main pillar where the activation prompt was visible."""
import math
from dataclasses import replace

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.data import minigame_spec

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
