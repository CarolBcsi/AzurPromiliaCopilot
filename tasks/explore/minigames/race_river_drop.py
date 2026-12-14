"""PL10041. Centre the boosted descent into the fourth river orb before slowing down."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.map.resource.resource import angle_diff, bearing


def river_drop_aim(ui, course, previous, fix, dt, height, aim, run):
    """Steer on the inbound leg only. The flight loop owns vertical input, score and timeout."""
    from tasks.explore.minigames.race import Course

    if course.kind != 2 or len(course.seeds) != 16 or game_lang() != 'cn' or not hasattr(fix, 'plane'):
        return aim, run
    spec = minigame_spec(10041)
    if spec is None or spec.plane != 100000 or course != Course.from_spec(spec):
        return aim, run
    third, fourth = course.seeds[2:4]
    if (third != (-47.07, -428.38, 119.473) or fourth != (-55.15, -393.3, 102.946)
            or not {2, 3} <= course.boosts):
        return aim, run
    if (not _valid(fix) or not _flying(ui) or not 0. < dt <= 2.5
            or not math.isfinite(height) or not math.isfinite(aim)):
        return None
    here = fix.position
    if ui.nav_gate_at(100000, here) or not ui.nav_flight_clear_of_gates(100000, here, fourth[:2]):
        return None
    if previous is None or not .25 <= dt <= 1.45 or not all(map(math.isfinite, previous)):
        return aim, run
    dx, dz = here[0] - previous[0], here[1] - previous[1]
    speed = math.hypot(dx, dz) / dt
    remaining = fourth[1] - here[1]
    if (not 2. <= remaining <= 35. or not 101. <= height <= 120. or not 3. <= speed <= 17.
            or not -58. <= here[0] <= -44. or dz < 1.
            or abs(angle_diff(bearing(previous, here), bearing(third, fourth))) > 22.):
        return aim, run
    # 13:31:48: two fixes 0.824 s apart spanned 11.48 m. At z=-402.71
    # the next two frames carried the mount past the orb and into the tree.
    # Start reducing horizontal speed before OCR takes over inside 8 m.
    # Keep a slow approach during the last 12 m. If the boost would
    # outrun a 6.5 m/s descent plus half a frame, brake one frame earlier.
    if (remaining <= 12. and height <= fourth[2] + 5.
            or (12. < remaining <= 20. and speed >= 12. and height >= fourth[2] + 4.
                and (height - fourth[2]) / 6.5 + min(.45, dt / 2.) > remaining / speed)):
        run = False
    # At z=-393.30 the old inbound line projected to x=-57.94, off the
    # western water mesh. The 04:00 pickup instead arrived at x=-55.49.
    # On a late exit east of seed 3, or a confirmed westward drift, use
    # the eastern half of the same orb. Never extrapolate this as a hit.
    if remaining < 12. or not run or speed < 8.5:
        return aim, run
    late = (math.dist(here, third[:2]) <= 3.5 and here[0] >= third[0] + .9
            and here[1] > third[1] + 1. and abs(height - third[2]) <= 1.)
    projected = here[0] + remaining * dx / dz
    if not late and not (remaining <= 26. and fourth[0] - 4. <= projected < fourth[0] - 1.25):
        return aim, run
    direct = bearing(here, fourth)
    if abs(angle_diff(aim, direct)) > 8.:
        return aim, run
    east = (fourth[0] + 1.1, fourth[1])
    revised = (aim + max(0., min(4., angle_diff(bearing(here, east), aim)))) % 360.
    x = here[0] + remaining * math.tan(math.radians(revised))
    if (not fourth[0] <= x <= fourth[0] + 1.15
            or not ui.nav_flight_clear_of_gates(100000, here, (x, fourth[1]))):
        return aim, run
    return revised, run
