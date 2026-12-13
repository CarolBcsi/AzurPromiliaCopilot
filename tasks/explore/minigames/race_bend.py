"""PL20039, bound the turn into the second water boost without advancing the course."""
import math

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


def water_bend_aim(ui, course, previous, fix, interval, aim):
    """Called only while pursuing seed two with a confirmed 1/11. Leave all pickup checks to the race."""
    from tasks.explore.minigames.race import Course

    if (previous is None or not .35 <= interval <= 1.15 or course.kind != 2 or 1 not in course.boosts
            or game_lang() != 'cn' or course != Course.from_spec(minigame_spec(20039))
            or not fix.local or getattr(fix, 'plane', None) != 101000 or fix.position is None or fix.camera is None
            or not (fix.similarity >= .85 and fix.inlier >= .5) or not math.isfinite(fix.camera)):
        return aim
    here = fix.position
    seed, following = course.seeds[1:3]
    distance = math.dist(here, seed[:2])
    speed = math.dist(previous, here) / interval
    if (not 2.4 < distance <= 3.25 or not 6. <= speed <= 14.
            or math.dist(here, (636.4, 545.12)) > .65):
        return aim
    travel = bearing(previous, here)
    direct = bearing(here, seed)
    outgoing = bearing(here, following)
    # At (636.4,545.12) the approach was 222°, almost directly towards
    # seed three. Chasing the centre of seed two at 164° turned the mount
    # towards the bank. Only soften a tangent already inside its 2.4m disc.
    error = angle_diff(travel, direct)
    if (not 42. <= error <= 70. or abs(angle_diff(outgoing, travel)) > 8.
            or distance * math.sin(math.radians(error)) > 2.4):
        return aim
    # The new ray passes at most 1.8m from the CURRENT seed. Check the
    # surveyed 14m glide and its exit to seed three, not a path over land.
    heading = (direct + math.degrees(math.asin(1.8 / distance))) % 360.
    if (abs(angle_diff(heading, 204.44)) > 4. or not 6. <= angle_diff(travel, heading) <= 23.
            or not ui.nav_flying or not ui.is_flying() or not ui.is_fly_up_visible() or ui.is_fly_up_locked()):
        return aim
    rad = math.radians(heading)
    exit_point = here[0] + 14. * math.sin(rad), here[1] + 14. * math.cos(rad)
    if (not ui.nav_flight_clear_of_gates(fix.plane, here, exit_point)
            or not ui.nav_flight_clear_of_gates(fix.plane, exit_point, following[:2])):
        return aim
    logger.info(f'T02 pl=20039: water approach at {here}, steer {heading:.1f}° into seed two')
    return heading
