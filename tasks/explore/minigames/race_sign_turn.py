"""PL10077: restore the rider's facing after a close landing behind the flight sign."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_water_sign import _quiet
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.objects import load_objects

LANDING = (187.02, -244.08)


def _at_landing(here, sign):
    # 01:09: the normal .47 m correction worked. 02:40: the sign was
    # already visible at .92 m. Keep both on the normal route.
    return here is not None and math.dist(here, LANDING) <= .08 and .28 <= math.dist(here, sign[:2]) <= .41


def _isolated(spec, sign):
    nearby = []
    for kind, objects in load_objects(spec.plane).objects.items():
        for x, z, y, ident, spawner, *_ in objects:
            if math.dist((x, z), sign[:2]) <= 4. and abs(y - sign[2]) <= 3.:
                nearby.append((kind, ident, spawner, (x, z, y)))
    return (len(nearby) == 1 and nearby[0][:3] == ('challenge', spec.wm_id, 6040000)
            and math.dist(nearby[0][3], sign) < .1)


def _safe_turn(ui, spec, walk, here, sign):
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.nav_gate_at(spec.plane, here)
            or not ui.nav_flight_clear_of_gates(spec.plane, here, sign[:2])):
        return False
    line = walk.line(here, sign[:2])
    if line.water or line.steep or line.is_blocked:
        return False
    y = _floor(mesh, here)
    tracked = ui.nav_height_here(here)
    if y is None or abs(y - sign[2]) > .5 or (tracked is not None and abs(y - tracked) > .75):
        return False
    for p in _samples(here, sign[:2], .1):
        floor = _floor(mesh, p)
        if floor is None or abs(floor - y) > .2:
            return False
    path = mesh.route(here, sign[:2], heights=(y, sign[2]), radius=.3)
    return path.status == 'mesh' and path.points == [sign[:2]]


def retry_flight_sign(ui, spec, course):
    """None leaves unrelated approaches alone. Never repeat a turn or tap a generic challenge."""
    from tasks.explore.minigames.race import Course
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if (spec.id != 10077 or spec.plane != 100000 or game_lang() != 'cn' or spec != minigame_spec(10077)
            or course != Course.from_spec(spec) or not ui._has_nav_context()
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3)):
        return None
    sign = course.entrance
    first = ui.minimap.update(ui.device.image, rotation=True)
    if not _at_landing(first.position, sign):
        return None
    if (not first.local or first.plane != spec.plane or first.similarity < .85 or first.inlier < .5
            or not _quiet(ui) or not _isolated(spec, sign)):
        return False
    if first.rotation is None or abs(angle_diff(first.rotation, 327.)) > 12.:
        return None
    walk = ui.nav_walk(spec.plane)
    hp = ui.hp_ratio()
    if not .95 <= hp <= 1. or OCR_MG_INTERACT.detect_and_ocr(ui.device.image):
        return False
    for turned in (False, True):
        previous = None
        sample = ui.device.image[60:600:8, 150:1100:8].copy()
        for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
            image = ui.device.image
            if not _quiet(ui) or ui.hp_ratio() < hp - .025:
                return False
            fix = ui.minimap.update(image, rotation=True)
            here = fix.position
            if (here is None or not fix.local or fix.plane != spec.plane or fix.similarity < .85 or fix.inlier < .5
                    or fix.camera is None or abs(angle_diff(fix.camera, 325.)) > 12.
                    or math.dist(here, first.position) > .3 or not _safe_turn(ui, spec, walk, here, sign)
                    or ui.field_special_kibo() is not None):
                return False
            view = image[60:600:8, 150:1100:8]
            if np.count_nonzero(cv2.absdiff(sample, view).max(axis=2) > 20) < 8:
                continue
            sample = view.copy()
            rows = OCR_MG_INTERACT.detect_and_ocr(image)
            aim = bearing(here, sign)
            if turned:
                if not rows:
                    previous = None
                    continue
                if (len(rows) != 1 or rows[0].ocr_text.strip() != '坐骑挑战' or rows[0].score < .95
                        or math.dist(rows[0].center, (825, 364)) > 8. or fix.rotation is None
                        or abs(angle_diff(fix.rotation, aim)) > 22. or math.dist(here, sign[:2]) > .65):
                    return False
                centre = rows[0].center
            else:
                if (rows or not _at_landing(here, sign) or fix.rotation is None
                        or abs(angle_diff(fix.rotation, 327.)) > 12. or abs(angle_diff(fix.rotation, aim)) < 130.):
                    return False
                centre = None
            if (previous and math.dist(here, previous[0]) <= .1
                    and abs(angle_diff(fix.camera, previous[1])) <= 6.
                    and abs(angle_diff(fix.rotation, previous[2])) <= 8.):
                if turned:
                    if math.dist(centre, previous[3]) > 5.:
                        return False
                    logger.info(f'T02 pl=10077: confirmed flight challenge at {here} after the turn')
                    ui.device.click(rows[0].button)
                    return True
                logger.info(f'T02 pl=10077: face the sign from {here}, camera unchanged')
                walk_pulse(ui.device, aim - fix.camera - GotoController.CONE_OFFSET, 110)
                ui._mg_settle(.55)
                break
            previous = here, fix.camera, fix.rotation, centre
        else:
            return False
    return False
