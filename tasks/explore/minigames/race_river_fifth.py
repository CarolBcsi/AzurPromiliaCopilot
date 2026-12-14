"""Use the existing PL10041 fifth-orb retry to return from a verified high crossing."""
import math
import re

import cv2
import numpy as np
from alasio.logger import logger

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_ascent import OCR_SEED_METRES
from tasks.explore.minigames.race_river import _clear, _flying, _valid
from tasks.map.control.joystick import CONTACT_ACTION, FLY_DOWN_BUTTON, walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing

_ORB = (-60.73, -380.07, 101.735)
_STOP = (-65.99, -381.33)


def _marker(image):
    """The marker moves outside the normal centre strip as the mount coasts west."""
    hits = get_button(MG_RACE_SEED).match_multi(image, search=(302, 253, 986, 620))
    if len(hits) != 1:
        return None
    x1, y1, x2, y2 = hits[0].area
    x, y = (x1+x2)//2, (y1+y2)//2
    if not 513 <= y <= 604:
        return None
    canvas = np.zeros((100, 240, 3), np.uint8)
    canvas[8:93, 20:220] = cv2.resize(image[y+11:y+28, x-20:x+20], (200, 85), interpolation=cv2.INTER_CUBIC)
    label = OCR_SEED_METRES.ocr_single_line(canvas).replace(' ', '')
    if not re.fullmatch(r'[1-7]m', label):
        return None
    return x, y, int(label[0])


def _western_stop(here, marker):
    return (math.dist(here, _STOP) <= .55 and marker and marker[2] == 6
            and math.dist(marker[:2], (874, 560)) <= 12. and 4.9 <= math.dist(here, _ORB[:2]) <= 5.85)


def retry_fifth(ui, course, timer, stick, fix, height, now, deadline):
    """Called after releasing at 4/16. None leaves other approaches to the ordinary retry."""
    from tasks.explore.minigames.race import Course, _score, crossed

    if (game_lang() != 'cn' or course.kind != 2 or len(course.seeds) != 16
            or course.seeds[4] != _ORB or course != Course.from_spec(minigame_spec(10041))
            or ui.nav_fly_has_stamina is not False or not getattr(fix, 'plane', None)
            or not _valid(fix) or not abs(height - _ORB[2]) <= 1.15
            or not math.dist(fix.position, _ORB[:2]) <= .65
            or not abs(angle_diff(fix.camera, 6.)) <= 7.):
        return None
    if not ui._has_nav_context() or not _flying(ui) or timer.reached() or timer.current_time() >= deadline:
        return False
    image = ui.device.image
    # 18:05:09.074: planar distance .39 m but the icon still read 3 m
    # below the rider. Do not descend on visual proximity alone.
    above = _marker(image)
    if not above or above[2] != 3 or math.dist(above[:2], (584, 598)) > 14.:
        return None
    walk = ui.nav_walk(100000)
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None
            or ui.nav_gate_at(100000, _ORB[:2]) or ui.nav_gate_at(100000, fix.position)
            or not _clear(ui, mesh, fix.position, _ORB[:2])):
        return False
    previous = fix.position
    scene = image[120:540:8, 240:1060:8].copy()
    stamp = now
    resting = pulse = None
    lowered = first_read = contact = False
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=max(.1, deadline-now)):
        t = timer.current_time()
        if (timer.reached() or t >= deadline or not 0. < t-stamp <= 2.5
                or (not lowered and t-now > 3.5) or not _flying(ui)):
            return False
        image = ui.device.image
        fresh = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(scene, fresh).max(axis=2) > 20) < 8:
            continue
        current = ui.minimap.update(image, rotation=False)
        if (not _valid(current) or not abs(angle_diff(current.camera, 6.)) <= 8.
                or ui.nav_gate_at(100000, current.position)):
            return False
        p = current.position
        gap = math.dist(p, _ORB[:2])
        if (gap > 6. or math.dist(p, previous) > min(5.5, (t-stamp) * 13. + .3)
                or not _clear(ui, mesh, previous, p) or not _clear(ui, mesh, p, _ORB[:2])):
            return False
        count = _score(ui, 16)
        if count not in (4, 5) or image is not ui.device.image or timer.reached() or timer.current_time() >= deadline:
            return False
        if steps and crossed(previous, p, _ORB, max_span=5.5):
            contact = True
        previous, stamp, scene = p, t, fresh.copy()
        if count == 5:
            if not contact or gap > (4. if first_read else 2.4):
                return False
            if first_read:
                logger.info(f'T02 pl=10041: confirmed 5/16 over the fifth river orb at {p}')
                return True
            first_read = True
            continue
        if first_read:
            return False
        if not lowered:
            marker = _marker(image)
            if not _western_stop(p, marker):
                resting = None
                continue
            prior, resting = resting, (p, marker)
            if (prior is None or t-now < 1.3 or math.dist(prior[0], p) > .3
                    or math.dist(prior[1][:2], marker[:2]) > 6.):
                continue
            if (not _flying(ui) or timer.reached() or timer.current_time() >= deadline
                    or timer.current_time()-now > 3.5 or timer.current_time()-t > .75):
                return False
            # At the first marker even .5 m rounding and .35 m map
            # error leave >2.29 m vertically. Descend at most 1.56 m
            # at the controller's 6.5 m/s, with an atomic release.
            stick.tap(FLY_DOWN_BUTTON, contact=CONTACT_ACTION, wait_ms=240)
            logger.info(f'T02 pl=10041: short descent from the west stop at {p}')
            lowered = True
            continue
        if contact or gap <= 1.3:
            continue
        if pulse is not None and gap > pulse - .3:
            if gap > pulse + .35:
                return False
            continue
        if (steps >= 3 or not 54. <= bearing(p, _ORB) <= 100.
                or not _flying(ui) or timer.reached() or timer.current_time() >= deadline
                or timer.current_time()-t > .65):
            return False
        angle = angle_diff(bearing(p, _ORB), current.camera + GotoController.CONE_OFFSET)
        duration = min(460, max(90, round(1000 * (gap - .9) / 8.)))
        walk_pulse(ui.device, angle, duration)
        pulse, steps = gap, steps + 1
    return False
