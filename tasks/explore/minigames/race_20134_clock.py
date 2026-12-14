"""Verify the live clock on the automatic PL20134 aerial launch."""
import math
import re

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying
from tasks.map.resource.resource import angle_diff


def _launch_view(ui, frame, course):
    """The automatic approach stops facing 342°, about 17° east of the line to the first orb."""
    fix = ui.minimap.update(frame, rotation=False)
    if (fix.plane != 101000 or not fix.local or fix.position is None or fix.camera is None
            or not (fix.similarity >= .90 and fix.inlier >= .60 and 337. <= fix.camera <= 348.)
            or not math.dist(fix.position, (967.15, -10.42)) <= .55
            or not 10.1 <= math.dist(fix.position, course.seeds[0][:2]) <= 11.2):
        return None
    inner, _ = _cones(ui.minimap, frame, fix)
    if inner is None or not abs(angle_diff(inner, fix.camera)) <= 4.:
        return None
    markers = get_button(MG_RACE_SEED).match_multi(frame, search=(255, 80, 975, 619))
    if len(markers) != 1 or math.dist(markers[0].area.center(), (457, 263)) > 18.:
        return None
    return fix


def wait_ridge_clock(ui, spec, course):
    """Do not steer during 3-2-1. Neither the 70s course budget nor the 50s gold tier changes."""
    from tasks.explore.minigames.race import Course, OCR_RACE_CLOCK, _score

    if (game_lang() != 'cn' or spec != minigame_spec(20134) or spec.plane != 101000
            or course != Course.from_spec(spec) or course.kind != 1 or len(course.seeds) != 16
            or (spec.parsed_params().get('challengeTime'), course.limit, course.gold) != (None, 70, 50)
            or course.seeds[0] != (959.99, -2.54, 236.01) or not ui._has_nav_context()):
        return False
    anchored = False
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(8., count=3)):
        frame = ui.device.image
        if (not _flying(ui) or ui.appear(GET_REWARD) or ui.is_field_locked_on()
                or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1.):
            return False
        # 02:08:35: 0/16 and both controls appeared three seconds
        # before 01:39. An early hold left the rider still for 16s.
        text = OCR_RACE_CLOCK.ocr_single_line(frame).replace(' ', '')
        if not re.fullmatch(r'01[:：](?:40|3[789])', text):
            previous = None
            continue
        if not anchored:
            # The preview prior may already span a global search by the
            # first live reading. Start a fresh local search at the course.
            ui.minimap.set_plane(spec.plane, position=course.start[:2], radius=40.)
            anchored = True
        left = int(text[-2:])
        fix = _launch_view(ui, frame, course)
        if (fix is None or ui.nav_gate_at(spec.plane, fix.position)
                or not ui.nav_flight_clear_of_gates(spec.plane, fix.position, course.seeds[0][:2])
                or _score(ui, 16) != 0 or frame is not ui.device.image):
            return False
        view = frame[120:540:8, 240:1060:8]
        if previous is not None:
            last, pose, scene = previous
            if (not 0 <= last-left <= 1 or math.dist(pose.position, fix.position) > .25
                    or abs(angle_diff(pose.camera, fix.camera)) > 3.):
                return False
            if left < last and np.count_nonzero(cv2.absdiff(scene, view).max(axis=2) > 20) >= 30:
                logger.info(f'T02 pl=20134: clock running at {text}, launch at {fix.position}, HUD=0')
                return True
        previous = left, fix, view.copy()
    return False
