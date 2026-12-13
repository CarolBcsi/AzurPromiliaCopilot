"""PL10053: keep the approach to the fourth orb east of the break in the descending road."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing

# The dry eastern lane at z=-459.2 starts at x=233.2. At x=224.01
# the last local fix was 10.4m west of the fourth orb, off the mesh.
LANE_Z = -459.2
EAST = (235.8, -462.96)


def fourth_aim(ui, course, previous, fix, dt, height, aim):
    """Steer only from the third pickup. The ordinary 3D crossing and score checks remain authoritative."""
    from tasks.explore.minigames.race import Course, _intercept

    if (previous is None or course.kind != 0 or len(course.seeds) != 13 or game_lang() != 'cn'
            or course != Course.from_spec(minigame_spec(10053))
            or getattr(fix, 'plane', None) != 100000 or not fix.local or fix.position is None
            or fix.camera is None or not math.isfinite(fix.camera)
            or not (fix.similarity >= .85 and fix.inlier >= .5) or not .2 <= dt <= .95
            or not 130. <= aim <= 185. or not 129.5 <= height <= 136.):
        return aim
    here = fix.position
    third, fourth = course.seeds[2:4]
    if (not -454.8 <= here[1] <= -442. or not 224. <= here[0] <= 234.
            or not 4. <= math.dist(previous, here) / dt <= 20.
            or math.dist(here, fourth[:2]) <= 8.
            or abs(angle_diff(aim, bearing(here, fourth))) > 12.
            or abs(angle_diff(bearing(previous, here), bearing(third, fourth))) > 32.):
        return aim
    # No correction for a line already passing through the east side.
    projected = here[0] + (LANE_Z - here[1]) * math.tan(math.radians(aim))
    if projected >= 233.55:
        return aim
    if (not ui.nav_flying or not ui.is_mounted() or not ui.is_flying() or not ui.is_fly_up_visible()
            or ui.is_fly_up_locked() or not ui.nav_flight_clear_of_gates(fix.plane, here, EAST)):
        return aim
    # Aiming 1.4m east still intersects the 2.4m pickup circle from
    # (227.33,-443.33). Recompute from the next frame and return to the
    # original aim inside the counter window, well before the fourth turn.
    side = max(aim - 8., min(aim, _intercept(previous, here, EAST, dt)))
    lane = here[0] + (LANE_Z - here[1]) * math.tan(math.radians(side))
    offset = math.radians(angle_diff(side, bearing(here, fourth)))
    if not 233.35 <= lane <= 236.4 or abs(math.sin(offset) * math.dist(here, fourth[:2])) > 1.8:
        return aim
    return side
