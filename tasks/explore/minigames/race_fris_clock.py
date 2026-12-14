"""Confirm the first running clock on airborne courses that move during the first tick."""
import math
import re

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing

_LAUNCHES = {(1, 16): 20017, (0, 12): 20018, (0, 15): 20040}


def _view_changed(previous, current):
    return np.count_nonzero(cv2.absdiff(previous, current).max(axis=2) > 20) >= 8


def departure_view(ui, course):
    """Keep the running clock's local fix for the first airborne steering decision only."""
    from tasks.explore.minigames.race import Course

    pid = _LAUNCHES.get((course.kind, len(course.seeds)))
    if pid is None or game_lang() != 'cn' or course != Course.from_spec(minigame_spec(pid)):
        return None
    fix = getattr(ui.minimap, 'result', None)
    frame = ui.device.image
    if (not isinstance(fix, MinimapResult) or getattr(frame, 'shape', None) != (720, 1280, 3)
            or not _starting_line(fix, course, short=pid == 20018) or fix.camera is None
            or not abs(angle_diff(fix.camera, bearing(course.start, course.seeds[0]))) <= 15.):
        return None
    return fix, frame[120:540:8, 240:1060:8].copy()


def departure_agrees(reference, frame, fix):
    """A conflicting cone can only veto an input. Never substitute a stale heading."""
    prior, sample = reference
    # PL20017, 01:40:19–22: 26.4° became 259.9° over .02 m, with
    # the rider's arrow still at 17°. The next reading was 29.5°.
    return (getattr(frame, 'shape', None) == (720, 1280, 3)
            and fix.local and fix.plane == prior.plane and fix.position is not None and fix.camera is not None
            and fix.similarity >= .68 and fix.inlier >= .42
            and abs(angle_diff(fix.camera, prior.camera)) <= 15.
            and _view_changed(sample, frame[120:540:8, 240:1060:8]))


def _starting_line(fix, course, *, short=False, river=False):
    """The countdown carries the rider 5–7 m down the first straight."""
    if (fix.plane != (100000 if river else 101000) or not fix.local or fix.position is None or fix.rotation is None
            or not (fix.similarity >= .68 and fix.inlier >= .42)):
        return False
    start, seed = course.start[:2], course.seeds[0][:2]
    x, z = (p - a for p, a in zip(fix.position, start))
    dx, dz = (b - a for a, b in zip(start, seed))
    distance = math.hypot(dx, dz)
    along = (x * dx + z * dz) / distance
    cross = abs(x * dz - z * dx) / distance
    # PL20018 is already 3.7m from the first orb when 01:00 appears.
    # Its automatic launch is slightly south of the line to the orb.
    limit, gap = (1.25, 3.35) if short else (.9, 4.)
    if river:
        # PL10041 reaches the first 01:59 at 7.52–8.12m from the orb.
        # At 01:58 one run had already picked it up. Both cones on this
        # straight were readable and agreed with the direction of travel.
        gap = 7.
        if fix.camera is None or not abs(angle_diff(fix.camera, bearing(start, seed))) <= 15.:
            return False
    return (3.5 <= along <= 8. and cross <= limit and math.dist(fix.position, seed) >= gap
            and abs(angle_diff(fix.rotation, bearing(start, seed))) <= 16.)


def wait_fris_clock(ui, spec, course):
    """Keep the live clock independent of the race budget and the gold target."""
    from tasks.explore.minigames.race import Course, OCR_RACE_CLOCK, _active, _score

    river = spec.id == 10041
    if (game_lang() != 'cn' or spec.id not in (10041, 20017, 20018, 20040, 20042, 20118)
            or spec.plane != (100000 if river else 101000) or spec.type != 2
            or spec != minigame_spec(spec.id) or course != Course.from_spec(spec)):
        return False
    # 20040/20042 omit challengeTime and use the 70 s bronze tier as a
    # conservative budget. 20118 explicitly specifies its two-minute clock.
    short = spec.id == 20018
    if river:
        if course.kind != 2 or len(course.seeds) != 16:
            return False
        expected, seconds = ('120', 120, 60), (119,)
    elif short:
        expected, seconds = (None, 60, 40), (60,)
    elif spec.id == 20118:
        expected, seconds = ('120', 120, 60), (119, 118)
    else:
        expected, seconds = (None, 70, 50), (89, 88)
    if (spec.parsed_params().get('challengeTime'), course.limit, course.gold) != expected:
        return False
    previous = None
    anchored = False
    check_motion = river or spec.id in _LAUNCHES.values()
    for _ in ui.loop(skip_first=True, timeout=Timer(8., count=3)):
        frame = ui.device.image
        if (getattr(frame, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or not _active(ui) or not ui.is_mounted() or not ui.is_flying()
                or not ui.is_fly_up_visible() or ui.is_fly_up_locked()):
            return False
        if not anchored and spec.id in (20018, 20040):
            # The ground label skipped the normal flight prior after the preview.
            ui.minimap.set_plane(spec.plane, position=course.start[:2], radius=40.)
            anchored = True
        fix = ui.minimap.update(frame, rotation=True)
        if not _starting_line(fix, course, short=short, river=river):
            previous = None
            continue
        if _score(ui, len(course.seeds)) != 0:
            return False
        sample = frame[120:540:8, 240:1060:8]
        view = sample.copy() if check_motion else sample.tobytes()
        gap = math.dist(fix.position, course.seeds[0][:2])
        if check_motion and previous is not None:
            # Ignore a re-encoded countdown frame with only JPEG noise.
            if not _view_changed(previous[1], view):
                continue
        if (previous is not None and (check_motion or previous[1] != view)
                and math.dist(previous[0], fix.position) <= (1. if river else .35 if short else 2.1)
                and gap <= previous[2] + .35):
            # PL20042 reached 7.04 m by 01:29. PL20118 moved another
            # 5.99 m between 01:59 and 01:58, outside the starting line.
            text = OCR_RACE_CLOCK.ocr_single_line(frame).replace(' ', '')
            if (re.fullmatch(r'01[:：][0-5]\d', text) and 60 + int(text[3:]) in seconds
                    and fix.camera is not None
                    and abs(angle_diff(fix.camera, bearing(course.start, course.seeds[0]))) <= 15.):
                logger.info(f'T02 pl={spec.id}: verified race start at {text}, position={fix.position}')
                return True
        previous = fix.position, view, gap
    return False
