"""PL10077: release the stick after crossing the third orb with a late counter."""
import math

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_fris_first import _marker
from tasks.explore.minigames.race_river import _valid
from tasks.map.resource.resource import angle_diff, bearing


def fourth_bend(ui, course, previous, fix, dt, height, score):
    """Veto one reversal. Only the normal race loop can advance the score or steer to #4."""
    from tasks.explore.minigames.race import Course, crossed

    if (course.kind != 1 or len(course.seeds) != 13 or score not in (2, 3) or previous is None
            or game_lang() != 'cn' or course != Course.from_spec(minigame_spec(10077))
            or not .2 <= dt <= 1.4 or not all(map(math.isfinite, previous))
            or getattr(fix, 'plane', None) != 100000 or not _valid(fix)
            or not (fix.similarity >= .9 and fix.inlier >= .6 and abs(angle_diff(fix.camera, 165.)) <= 9.)):
        return False
    here = fix.position
    second, third, fourth = course.seeds[1:4]
    gap = math.dist(here, third[:2])
    # 23:57:38: the third orb lay between (197.46,-257.30) and
    # (198.81,-263.46). At 2/13 chasing it turned the rider back 176°
    # and started a dive. The next 3/13 was still awaiting confirmation.
    if (not 2.4 < gap < 8. or not 1.8 <= math.dist(here, fourth[:2]) <= 7.
            or not third[2] - 1. <= height <= fourth[2] + .5
            or abs(angle_diff(bearing(third, here), bearing(second, third))) > 16.):
        return False
    if score == 2:
        if (math.dist(previous, second[:2]) > 3. or not 5. <= math.dist(previous, here)/dt <= 14.
                or not crossed(previous, here, third, radius=1.35, max_span=10.)
                or abs(angle_diff(bearing(previous, here), bearing(here, third))) < 150.):
            return False
    else:
        # A first 3/13 after release may arrive on a coasting or a stopped
        # frame. A second 3/13 is consumed by the ordinary pickup branch.
        if (not 2.4 < math.dist(previous, third[:2]) <= 5.5 or math.dist(previous, here) > min(5., dt*12.)
                or abs(angle_diff(bearing(third, previous), bearing(second, third))) > 16.
                or math.dist(previous, fourth[:2]) + .25 < math.dist(here, fourth[:2])):
            return False
    image = ui.device.image
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    marker = _marker(image)
    if (not marker or not 540 <= marker[0] <= 700 or not 585 <= marker[1] <= 605
            or image is not ui.device.image):
        return False
    logger.info(f'T02 pl=10077: release after third crossing at {here}, awaiting counter at {score}/13')
    return True
