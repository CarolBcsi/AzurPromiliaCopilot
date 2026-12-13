"""Approach the first bowl of the close-set PL10270 altar without selecting a row."""

import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing


def _clear_approach(ui, spec, walk, start, target, others):
    """Stay on the dry altar and never cut through the bowl we are leaving."""
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    tracked = ui.nav_height_here(start)
    if tracked is not None and abs(tracked - target[2]) > 1.:
        return False
    if not ui.nav_flight_clear_of_gates(spec.plane, start, target[:2]):
        return False
    line = walk.line(start, target[:2])
    if line.water or line.steep or line.is_blocked:
        return False
    for point in (start, *_samples(start, target[:2], .2)):
        floor = _floor(mesh, point)
        if floor is None or abs(floor - target[2]) > .6:
            return False
    # At (76.98, 282.45) bowl 3 is just .93m away. The path must move
    # away from it immediately, even though its centre is behind us.
    dx, dz = target[0] - start[0], target[1] - start[1]
    for other in others:
        along = (other[0] - start[0]) * dx + (other[1] - start[1]) * dz
        if along > 0:
            t = min(1., along / (dx * dx + dz * dz))
            if math.dist((start[0] + dx * t, start[1] + dz * t), other) < 1.25:
                return False
    return True


def approach_first_fire(ui, spec, here, pos, walk):
    """None keeps ordinary navigation. True permits only the runner's independent row checks."""
    if (walk is None or game_lang() != 'cn' or spec.id != 10270 or spec.type != 9 or spec.plane != 100000
            or not 1.3 < math.dist(here, pos[:2]) <= 2.6):
        return None
    bowls = spec.objects_by_spawner(6021521, 6021522, 6021523)
    if len(bowls) != 7 or not any(o.idx == 1 and spec.object_world_pos(o) == pos for o in bowls):
        return None
    others = [spec.object_world_pos(o)[:2] for o in bowls if o.idx != 1]
    previous = last_view = origin = None
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=16.):
        image = ui.device.image
        if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui._mg_is_challenge_hud() or ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.78)
                or ui.appear(MG_SUBMAP_RESTART, similarity=.78) or ui.is_field_combat() or ui.is_combo()
                or ui.is_auto_fighting() or ui.is_mounted() or ui.is_flying()
                or enemy_bars(image) or _protected(ui) or _close_plate(image)):
            return False
        fix = ui.minimap.update(image, rotation=True)
        point = fix.position
        if (not fix.local or fix.plane != spec.plane or point is None or fix.camera is None
                or fix.similarity < .68 or fix.inlier < .42):
            return False
        gap = math.dist(point, pos[:2])
        if not .25 <= gap <= 2.6 or (not steps and math.dist(point, here) > .4):
            return False
        view = image[120:540:8, 240:1060:8].tobytes()
        if view == last_view:
            continue
        last_view = view
        if (previous is None or math.dist(previous[0], point) > .2
                or abs(angle_diff(previous[1], fix.camera)) > 8.):
            previous = point, fix.camera
            continue
        if not _clear_approach(ui, spec, walk, point, pos, others):
            return False
        if origin is not None and (math.dist(point, origin) > 1.35 or gap >= math.dist(origin, pos[:2]) - .08):
            return False
        direction = bearing(point, pos)
        nearest = all(math.dist(point, other) > gap + .25 for other in others)
        facing = fix.rotation is None or abs(angle_diff(direction, fix.rotation)) < 90.
        if gap <= 1.3 and nearest and facing:
            return True
        if steps >= 4 or gap <= .6:
            return False
        # A continuous walk crossed the bowl, coasting from .73m to 2.24m
        # after release. Queue the release before the next cloud screenshot.
        duration = min(350, max(95, round(1000 * (gap - .95) / MotionModel.WALK_SPEED)))
        logger.info(f'T09 pl={spec.id}: step from {point} towards first bowl, {gap:.2f}m, {duration}ms')
        walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, duration)
        ui._mg_settle(.55)
        origin = point
        previous = None
        steps += 1
    return False
