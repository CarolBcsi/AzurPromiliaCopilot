"""Recheck the two water-race signs at their observed landings."""
import math

import cv2
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


WEST = (-71.92, 573.22)
NORTH = (-70.90, 577.30, 234.73)
ENCOUNTER = (-74.4, 569.8)


def _surface(mesh, point):
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)]
    return bool(layers) and all(mesh.tags[t] == WATER_TAG and abs(mesh.height(t, point) - NORTH[2]) <= .3
                                for t in layers)


def _north_path(ui, walk, start, sign):
    """Keep the original side of the sign clear. The south approach replans through the encounter."""
    end = NORTH[:2]
    if (math.dist(start, WEST) > .55 or math.dist(start, ENCOUNTER) < 3.8
            or not ui.nav_flight_clear_of_gates(walk.plane, start, end)):
        return False
    line = walk.line(start, end)
    if line.is_blocked or line.steep:
        return False
    last = math.dist(start, ENCOUNTER)
    for point in (start, *_samples(start, end, .25)):
        distance = math.dist(point, ENCOUNTER)
        if distance < last or math.dist(point, sign[:2]) < 1.1 or not _surface(walk.mesh, point):
            return False
        last = distance
    plan = walk.plan(start, end, radius=.55, heights=(NORTH[2], NORTH[2]))
    return plan.status in ('straight', 'mesh') and plan.points == [end]


def _quiet(ui):
    from tasks.explore.minigames.race import _active

    image = ui.device.image
    return (getattr(image, 'shape', ()) == (720, 1280, 3) and ui.is_in_main() and not ui.appear(POPUP_CONFIRM)
            and not _active(ui) and not ui.is_mounted() and not ui.is_flying() and not ui.is_field_combat()
            and not ui.is_combo() and not ui.is_auto_fighting() and not ui.is_field_locked_on()
            and not enemy_bars(image) and not _protected(ui) and not _close_plate(image))


def stalled_water_sign(ui, spec, course):
    """PL20041: look for the ride row after the approach stopped short. Never walk or turn here."""
    from tasks.explore.minigames.race import Course
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    def safe():
        return (_quiet(ui) and not ui.appear(GET_REWARD) and not ui.joystick.is_down
                and ui.is_hp_bar() and .98 <= ui.hp_ratio() <= 1.)

    if (spec.id != 20041 or game_lang() != 'cn' or spec != minigame_spec(20041)
            or course != Course.from_spec(spec) or not ui._has_nav_context() or not safe()):
        return False
    # 17:55:58: the rider faced 19° with no row. The 1.15 m walk
    # stopped at 1.72 m facing 201°, with the same single row as 13:44.
    # The saved failure was a duplicate, so require two new views here.
    previous = None
    sample = ui.device.image[60:600:8, 150:1100:8].copy()
    timer = Timer(5., count=3).start()
    for _ in ui.loop(skip_first=False, timeout=timer):
        now = timer.current_time()
        image = ui.device.image
        if not safe() or now >= 5.:
            return False
        fix = ui.minimap.update(image, rotation=True)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or fix.rotation is None
                or not (fix.similarity >= .93 and fix.inlier >= .54)
                or not math.dist(p, (45.03, 1250.72)) <= .2
                or not 1.5 <= math.dist(p, course.entrance[:2]) <= 1.8
                or not abs(angle_diff(fix.rotation, bearing(p, course.entrance))) <= 18.
                or ui.field_special_kibo() is not None):
            return False
        view = image[60:600:8, 150:1100:8]
        if np.count_nonzero(cv2.absdiff(sample, view).max(axis=2) > 20) < 8:
            continue
        sample = view.copy()
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if not rows:
            previous = None
            continue
        if (len(rows) != 1 or rows[0].ocr_text.strip() != '坐骑挑战' or not rows[0].score >= .95
                or not math.dist(rows[0].center, (825, 364)) <= 8. or image is not ui.device.image):
            return False
        if (previous and 0. < now - previous[0] <= 2. and math.dist(previous[1], p) <= .15
                and abs(angle_diff(fix.rotation, previous[2])) <= 8.
                and math.dist(rows[0].center, previous[3]) <= 4.):
            if not safe() or image is not ui.device.image or timer.current_time() > min(5., now + 1.):
                return False
            logger.info(f'T02 pl=20041: verified the ride row after stopping at {p}')
            return ui.click_interval(rows[0].button, interval=2.)
        previous = now, p, fix.rotation, rows[0].center
    return False


def retry_water_sign(ui, spec, course):
    """One bounded move after the first empty prompt. Never tap a generic challenge or dialogue."""
    from tasks.explore.minigames.race import Course
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if (spec.id != 20117 or game_lang() != 'cn' or spec != minigame_spec(20117)
            or course != Course.from_spec(spec) or not ui._has_nav_context() or not _quiet(ui)):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    # 01:45:55: the previous approach had no prompt at .82m. The HP
    # ratio fell to .892 and the character was displaced to (-71.19,571.72).
    health = ui.hp_ratio()
    if not .95 <= health <= 1.:
        return False
    for moved in (False, True):
        if not _quiet(ui):
            return False
        sample = ui.device.image[60:600:8, 150:1100:8].copy()
        previous = None
        for _ in ui.loop(skip_first=False, timeout=Timer(7., count=3)):
            if not _quiet(ui) or ui.hp_ratio() < health - .025:
                return False
            image = ui.device.image
            fix = ui.minimap.update(image, rotation=False)
            here = fix.position
            if (here is None or not fix.local or fix.plane != spec.plane or fix.similarity < .85 or fix.inlier < .5
                    or math.dist(here, NORTH[:2] if moved else WEST) > (.8 if moved else .55)
                    or ui.nav_gate_at(spec.plane, here) or not _surface(mesh, here)
                    or ui.field_special_kibo() is not None):
                return False
            height = ui.nav_height_here(here)
            if height is not None and abs(height - NORTH[2]) > 1.:
                return False
            view = image[60:600:8, 150:1100:8]
            if np.count_nonzero(cv2.absdiff(sample, view).max(axis=2) > 20) < 8:
                continue
            sample = view.copy()
            rows = OCR_MG_INTERACT.detect_and_ocr(image)
            centre = None
            if rows:
                # The same 6040310 sign on PL20039 and PL20041 showed
                # exactly 坐骑挑战 at (825,364). Reject even a second row.
                if (len(rows) != 1 or rows[0].ocr_text.strip() != '坐骑挑战' or rows[0].score < .9
                        or math.dist(rows[0].center, (825, 364)) > 10.):
                    return False
                centre = rows[0].center
            if previous is not None and math.dist(previous[0], here) <= .3:
                if centre and previous[1] and math.dist(centre, previous[1]) <= 5.:
                    logger.info(f'T02 pl=20117: verified the water race row at {here}')
                    ui.device.click(rows[0].button)
                    return True
                if not moved and not centre and not previous[1]:
                    if not _north_path(ui, walk, here, course.entrance):
                        return False
                    logger.info(f'T02 pl=20117: empty sign at {here}, checking the north side')
                    if not ui._mg_move_to(spec.plane, NORTH, threshold=.55, speed='walk', allow_fly=False, timeout=8.):
                        return False
                    break
            previous = here, centre
        else:
            return False
    return False
