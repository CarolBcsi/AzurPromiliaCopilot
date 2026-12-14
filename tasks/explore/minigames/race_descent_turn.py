"""PL12081: slow the first approach to the fifth orb before crossing the uphill turn."""
import math

from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.map.control.waypoint import FlyMotion
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets


def _strip(ui, mesh, start, end, low, high):
    """Keep the original descent on the dry ramp. The orb is about one metre above the surface."""
    yaw = math.radians(bearing(start, end))
    for offset in (-.45, 0., .45):
        x, z = offset * math.cos(yaw), -offset * math.sin(yaw)
        a = start[0]+x, start[1]+z
        b = end[0]+x, end[1]+z
        if not ui.nav_flight_clear_of_gates(100000, a, b):
            return False
        last = None
        for point in (a, *_samples(a, b, .25)):
            height = _floor(mesh, point)
            if (height is None or not low <= height <= high or ui.nav_gate_at(100000, point)
                    or (last is not None and abs(height-last) > .25)):
                return False
            last = height
    return True


def _ramp(ui, previous, here, fifth):
    walk = ui.nav_walk(100000)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    floor = _floor(mesh, fifth[:2])
    if floor is None or not .75 <= fifth[2]-floor <= 1.35:
        return False
    for a, b in ((previous, here), (here, fifth[:2])):
        line = walk.line(a, b)
        if (line.water or line.steep or line.is_blocked
                or not _strip(ui, mesh, a, b, fifth[2]-4.9, fifth[2]-.5)):
            return False
    # West of the orb the rising slope reaches 197.6m. The two 5051
    # patrols are 9.06 and 12.99m from the orb. Never guide beyond it.
    near = [o for o in select_targets(100000, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
            if math.dist(o.position, fifth[:2]) <= 22.]
    return (len(near) == 2 and all(o.kind == 'enemy_fixed' and o.ref == 5051
                                  and math.dist(o.position, fifth[:2]) >= 9.
                                  and math.dist(o.position, here) >= 13. for o in near))


def brake_fifth(ui, course, previous, fix, dt, height, score, run, *, retried=False, vertical=False):
    """Never infer altitude or a pickup. False selects the shorter stick radius, None stops."""
    from tasks.explore.minigames.race import Course

    if (game_lang() != 'cn' or course.kind != 0 or len(course.seeds) != 14
            or course != Course.from_spec(minigame_spec(12081))):
        return run
    if not callable(getattr(ui, '_has_nav_context', None)):
        return run
    image = ui.device.image
    if (not ui._has_nav_context() or not _valid(fix) or not _flying(ui) or ui.appear(GET_REWARD)
            or ui.is_field_locked_on() or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1.):
        return None
    fifth = course.seeds[4]
    here = fix.position
    if (ui.nav_gate_at(100000, here) or ui.nav_gate_at(100000, fifth[:2])
            or not ui.nav_flight_clear_of_gates(100000, here, fifth[:2])
            or (previous is not None and (not all(map(math.isfinite, previous))
                                          or ui.nav_gate_at(100000, previous)
                                          or not ui.nav_flight_clear_of_gates(100000, previous, here)))
            or image is not ui.device.image):
        return None
    if (not run or retried or vertical or previous is None or score != 4 or not .3 <= dt <= 1.
            or not (fix.similarity >= .85 and fix.inlier >= .72)
            or not 5. <= fix.camera <= 17. or not abs(height-fifth[2]) <= .8):
        return run
    gap = math.dist(here, fifth[:2])
    span = math.dist(previous, here)
    old_gap = math.dist(previous, fifth[:2])
    speed = span/dt
    direct = bearing(here, fifth)
    # 23:49:54: 5.90m remaining at 8.31m/s. Waiting one more
    # observation before braking carried the mount 10.57m past the orb.
    if (not 5. <= gap <= 7.5 or not 8. <= old_gap <= 14. or old_gap-gap < 2.5
            or not 6. <= speed <= 13. or not 282. <= direct <= 309.
            or abs(angle_diff(bearing(previous, here), direct)) > 23.
            or gap > speed*(dt+FlyMotion.INPUT_LAG)+FlyMotion.COAST_RUN):
        return run
    inner, _ = _cones(ui.minimap, image, fix)
    if inner is None or not abs(angle_diff(inner, fix.camera)) <= 4.:
        return run
    if not _ramp(ui, previous, here, fifth) or ui.device.image is not image:
        return None
    logger.info(f'T02 pl=12081: slow before seed 5 at {here}, gap={gap:.2f}m, speed={speed:.1f}m/s')
    return False
