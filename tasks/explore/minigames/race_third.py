"""PL10053: slow the west-side turn into the third orb."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


def third_aim(ui, course, previous, fix, dt, height, aim, run):
    """Keep the intercept bearing. Only reduce the stick radius on a fast oblique approach."""
    from tasks.explore.minigames.race import Course, _active

    if (not run or previous is None or course.kind != 0 or len(course.seeds) != 13 or game_lang() != 'cn'
            or course != Course.from_spec(minigame_spec(10053))
            or getattr(fix, 'plane', None) != 100000 or not fix.local or fix.position is None
            or not (fix.similarity >= .85 and fix.inlier >= .5) or not .22 <= dt <= .85
            or fix.camera is None or not 195. <= fix.camera <= 230.):
        return aim, run
    here, third = fix.position, course.seeds[2]
    gap = math.dist(here, third[:2])
    if (not 6. <= gap <= 14.5 or not abs(height - third[2]) <= 1.15
            or not math.dist(previous, third[:2]) > gap + 1.5
            or not 6. <= math.dist(previous, here) / dt <= 16.):
        return aim, run
    # 18:07:53: heading 164° then 145° at 13.73m and 7.95m out.
    # The bearing to the orb was already 123° then 105°. Running
    # through the turn carried the mount 2.19m south of the orb.
    direct = bearing(here, third)
    turn = angle_diff(bearing(previous, here), direct)
    if (not 92. <= direct <= 140. or not 25. <= turn <= 62.
            or gap * math.sin(math.radians(turn)) <= 3.5
            or not 0. <= angle_diff(direct, aim) <= 20.1):
        return aim, run
    if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or not _active(ui)
            or not ui.nav_flying or not ui.is_mounted() or not ui.is_flying()
            or not ui.is_fly_up_visible() or ui.is_fly_up_locked()
            or not ui.nav_flight_clear_of_gates(fix.plane, here, third[:2])):
        return aim, run
    logger.info(f'T02 pl=10053: slow for seed 3 at {here}, gap={gap:.2f}m turn={turn:.0f}°')
    return aim, False
