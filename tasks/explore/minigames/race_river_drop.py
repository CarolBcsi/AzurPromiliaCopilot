"""PL10041. Centre the boosted descent into the fourth river orb before slowing down."""
import math
import time
from copy import copy
from types import SimpleNamespace

from alasio.logger import logger

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _clear, _flying, _valid
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.const import MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import angle_diff, bearing


def _river_cone(tracker, image, fix):
    """Recheck the view on two disjoint rings without updating the live tracker."""
    if (not isinstance(tracker, MinimapTracker) or tracker.result is not fix
            or tracker.map is None or tracker.plane != 100000):
        return None
    reader = copy(tracker)
    u, v = reader.map.world_to_image(*fix.position)
    dx, dy = MINIMAP_CENTER_OFFSET
    x, y = round(u-dx-.5), round(v-dy-.5)
    radius = reader.RADIUS
    chart = reader.map.image
    if not (radius <= x < chart.shape[1]-radius and radius <= y < chart.shape[0]-radius):
        return None
    patch = chart[y-radius:y+radius+1, x-radius:x+radius+1]
    match = SimpleNamespace(crop=reader.get_minimap(image), patch=patch)
    angles = []
    for band in ((14, 30), (31, 45)):
        reader.CONE_RADIUS = band
        screen = reader.update_camera(match)
        if screen is None:
            return None
        yaw = reader.map.screen_to_bearing(screen)
        if not 4. <= yaw <= 12.:
            return None
        angles.append(yaw)
    if abs(angle_diff(*angles)) > 2.5:
        return None
    screen = reader.update_rotation(image)
    if screen is None:
        return None
    return sum(angles) / 2., reader.map.screen_to_bearing(screen)


def _drop_turn(ui, previous, fix, dt, height, aim, fourth):
    """00:00:45: 7.4° -> 43.9° -> 9.4° while flying north over the lower channel."""
    here = fix.position
    if (not 37. <= fix.camera <= 50. or not (fix.similarity >= .94 and fix.inlier >= .72)
            or not .3 <= dt <= .75 or not 102. <= height <= 109.
            or math.dist(here, (-53.38, -405.)) > 1. or math.dist(previous, (-52.05, -408.93)) > 1.5
            or not 6. <= math.dist(previous, here)/dt <= 14.):
        return None
    image = ui.device.image
    reading = _river_cone(getattr(ui, 'minimap', None), image, fix)
    if reading is None:
        return None
    yaw, arrow = reading
    if (not abs(angle_diff(arrow, bearing(previous, here))) <= 12.
            or not abs(angle_diff(arrow, bearing(here, fourth))) <= 10.
            or not abs(angle_diff(aim, bearing(here, fourth))) <= 5.):
        return None
    markers = get_button(MG_RACE_SEED).match_multi(image, search=(255, 80, 975, 619))
    if len(markers) != 1 or math.dist(markers[0].area.center(), (558, 519)) > 18.:
        return None
    # The centre line crosses a gap at (-53.8,-402.2). The eastern
    # part of the same pickup has a continuous, checked water corridor.
    east = fourth[0] + 1.1, fourth[1]
    mesh = getattr(ui.nav_walk(100000), 'mesh', None)
    if (mesh is None or mesh.vertex_y is None or mesh.tags is None or ui.nav_gate_at(100000, east)
            or not _clear(ui, mesh, here, east) or ui.device.image is not image):
        return None
    # Joystick.screen_angle subtracts fix.camera + CONE_OFFSET. Cancel
    # only the observed cone error, without changing the map estimate.
    return (bearing(here, east) + angle_diff(fix.camera, yaw)) % 360.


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
    stamp = time.monotonic()
    image = ui.device.image
    if not _valid(fix):
        logger.info('T02 pl=10041: stop before seed 4, invalid local fix')
        return None
    if not _flying(ui, reason=lambda name: logger.info(f'T02 pl=10041: stop before seed 4, {name}')):
        return None
    if not 0. < dt <= 2.5 or not math.isfinite(height) or not math.isfinite(aim):
        logger.info('T02 pl=10041: stop before seed 4, invalid flight sample')
        return None
    here = fix.position
    if ui.nav_gate_at(100000, here) or not ui.nav_flight_clear_of_gates(100000, here, fourth[:2]):
        logger.info('T02 pl=10041: stop before seed 4, blocked route')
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
    correction = _drop_turn(ui, previous, fix, dt, height, aim, fourth)
    if correction is not None:
        if ui.device.image is not image or time.monotonic() - stamp > .65:
            logger.info('T02 pl=10041: stop before seed 4, stale river cone')
            return None
        logger.info(f'T02 pl=10041: verified river cone at {here}, correcting the slow approach to seed 4')
        return correction, False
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
