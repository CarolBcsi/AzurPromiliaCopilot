"""PL12061: use the first seed's range to stop climbing through the pickup."""
import math
import re

import cv2
import numpy as np
from alasio.logger import logger

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.map.control.joystick import CONTACT_ACTION, FLY_DOWN_BUTTON, FLY_UP_BUTTON, walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing

OCR_SEED_METRES = Ocr((0, 0, 240, 100), name='OCR_T02_SEED_METRES')


def _range_marker(image):
    """Only the distance under the blue seed icon, never a quest or chest distance elsewhere."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    hits = get_button(MG_RACE_SEED).match_multi(image, search=None)
    if len(hits) != 1:
        return None
    x1, y1, x2, y2 = hits[0].area
    x, y = (x1 + x2) // 2, (y1 + y2) // 2
    if abs(x - 640) > 60:
        return None
    label = image[y+11:y+28, x-20:x+20]
    canvas = np.zeros((100, 240, 3), dtype=np.uint8)
    canvas[8:93, 20:220] = cv2.resize(label, (200, 85), interpolation=cv2.INTER_CUBIC)
    text = OCR_SEED_METRES.ocr_single_line(canvas).replace(' ', '')
    if not re.fullmatch(r'[1-9]\d?m', text):
        return None
    return x, y, int(text[:-1])


def _correction(marker, horizontal):
    """Two low markers with excess range can justify one short descent above the surveyed floor."""
    if marker is None or not .5 <= horizontal <= 11.:
        return None
    x, y, metres = marker
    if abs(x - 640) > 35 or not 1. <= metres - horizontal <= 6.:
        return None
    # Subtract half a metre of range rounding plus a minimap margin
    # before estimating how much vertical separation is certain.
    separation = math.sqrt(max(0., (metres - .5) ** 2 - (horizontal + .35) ** 2))
    if not 2.4 <= separation <= 8.:
        return None
    if y >= 485:
        return FLY_DOWN_BUTTON, min(420, round(1000 * (separation - 1.) / 6.5))
    if y <= 170:
        return FLY_UP_BUTTON, min(420, round(1000 * (separation - 1.) / 4.))
    return None


def _corridor(ui, mesh, point, seed):
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.nav_gate_at(100000, point)
            or not ui.nav_flight_clear_of_gates(100000, point, seed[:2])):
        return False
    for p in (point, *_samples(point, seed[:2], .45)):
        y = _floor(mesh, p)
        if y is None or not 103.5 <= y <= 106.5:
            return False
    return True


def _braking_step(previous, here, seed, dt, earlier, marker):
    """Return a short duration, zero for unsafe fast motion, or None for ordinary steering."""
    if not previous or not .30 <= dt <= 1.:
        return None
    before = math.dist(previous, seed[:2])
    gap = math.dist(here, seed[:2])
    if not (8. <= before <= 14. and 4.5 <= gap <= 8. and 5.5 <= (before - gap) / dt <= 11.):
        return None
    # 02:41:47–48: 10.43 -> 6.45 m in .51 s. The next two fixes
    # straddled the orb, while the gauge was still 0/8. A single blue
    # marker or a distant quest distance cannot select this manoeuvre.
    # At 01:11:33 the previous fix was at 13.03 m. The two labels
    # were 14 and 8 m, with a 6.95 m final horizontal separation.
    if (not earlier or not marker or abs(angle_diff(bearing(previous, here), bearing(previous, seed))) > 12.
            or abs(angle_diff(bearing(here, seed), bearing(previous, seed))) > 12.
            or not all(abs(m[0] - 640) <= 25 and abs(m[2] - d) <= 1.1 for m, d in ((earlier, before), (marker, gap)))
            or not 1 <= earlier[2] - marker[2] <= 6):
        return 0
    speed = math.dist(previous, here) / dt
    # Reserve .25 s of coast and end outside the orb's centre. Only the
    # next minimap fixes can establish where the player actually stopped.
    return max(90, min(420, round(1000 * ((gap - 1.6) / speed - .25))))


def first_ascent(ui, course, timer, stick):
    """None preserves the normal controller. True requires a new 1/8 score at the first seed."""
    from tasks.explore.minigames.race import Course, _score, crossed

    if (course.kind != 1 or len(course.seeds) != 8 or game_lang() != 'cn'
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3)
            or ui.nav_fly_has_stamina is not False):
        return None
    spec = minigame_spec(12061)
    if not spec or spec.plane != 100000 or course != Course.from_spec(spec):
        return None
    seed = course.seeds[0]
    if not 7.4 <= seed[2] - course.start[2] <= 7.7 or not ui._has_nav_context():
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    stick.release()
    stick.fly_vertical_release()
    last = view = hint = distance_hint = None
    started = corrected = contact = False
    brake_gap = None
    adjusted = False
    first_read = None
    begin = stamp = timer.current_time()
    try:
        for _ in ui.loop(skip_first=True, timeout=16.):
            now = timer.current_time()
            if timer.reached() or now - begin > 16. or now - stamp > 2.5 or not _flying(ui):
                return False
            image = ui.device.image
            fresh = image[120:540:8, 240:1060:8]
            if view is not None and np.count_nonzero(cv2.absdiff(view, fresh).max(axis=2) > 15) < 8:
                stick.release()
                stick.fly_vertical_release()
                distance_hint = hint = None
                continue
            view = fresh.copy()
            fix = ui.minimap.update(image, rotation=False)
            if not _valid(fix) or not _corridor(ui, mesh, fix.position, seed):
                return False
            here = fix.position
            gap = math.dist(here, seed[:2])
            if (gap > 27. or abs(angle_diff(fix.camera, bearing(course.start, seed))) > 15.
                    or (last and math.dist(last, here) > max(2.4, min(14., 12. * (now - stamp))))):
                return False
            stick.camera = (fix.camera + GotoController.CONE_OFFSET) % 360.
            if started and gap <= 14.:
                # Reading the counter and range can take another .3 s.
                # Stop the previous horizontal input before either OCR.
                stick.release()
            score = _score(ui, 8)
            if score not in (0, 1):
                return False
            if not started:
                marker = _range_marker(image)
                if (score or not marker or not 23.5 <= gap <= 26.5 or not 110 <= marker[1] <= 170
                        or abs(marker[2] - math.dist((*here, course.start[2]), seed)) > 1.
                        or math.dist(here, (-404.26, 352.23)) > 1.):
                    return False
                if last is None or math.dist(here, last) > .35:
                    last, stamp = here, now
                    continue
                # The tap queues its own release. Wait for the next safe
                # view before putting the horizontal contact down.
                if timer.reached() or timer.current_time() - now > .8 or not _flying(ui):
                    return False
                logger.info(f'T02 pl=12061: short first climb from {here}, marker {marker[2]}m')
                stick.tap(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=1100)
                started = True
                last, stamp = here, now
                continue
            contact |= crossed(last, here, seed, max_span=12.)
            if score:
                stick.release()
                if not contact or gap > 6.:
                    return False
                if first_read is not None:
                    return not timer.reached() and timer.current_time() - begin <= 16.
                first_read = now
            elif first_read is not None:
                return False
            else:
                marker = _range_marker(image) if gap <= 14. else None
                correction = _correction(marker, gap)
                if correction and not corrected and hint == correction[0]:
                    if timer.reached() or timer.current_time() - now > .8 or not _flying(ui):
                        return False
                    logger.info(f'T02 pl=12061: first seed at {gap:.2f}m horizontally, marker {marker[2]}m')
                    stick.tap(correction[0], contact=CONTACT_ACTION, wait_ms=correction[1])
                    corrected = True
                    last, stamp, hint, distance_hint = here, now, None, None
                    continue
                hint = correction[0] if correction else None
                if gap > 1.5 and not contact:
                    if last and gap > math.dist(last, seed[:2]) + .8:
                        return False
                    step = _braking_step(last, here, seed, now - stamp, distance_hint, marker)
                    if step is not None and brake_gap is None:
                        if not step:
                            return False
                        if timer.reached() or timer.current_time() - now > .65 or not _flying(ui):
                            return False
                        angle = angle_diff(bearing(here, seed), stick.camera)
                        logger.info(f'T02 pl=12061: short approach from {gap:.2f}m, {step}ms')
                        walk_pulse(ui.device, angle, step)
                        brake_gap = gap
                    elif brake_gap is not None:
                        # Do not keep nudging a frozen or masked view. Only
                        # resume the measured approach after settling short.
                        if (adjusted or brake_gap - gap < .35 or not marker or abs(marker[0] - 640) > 25
                                or abs(marker[2] - gap) > 1. or not distance_hint or abs(distance_hint[0] - 640) > 25
                                or abs(distance_hint[2] - marker[2]) > 1 or math.dist(last, here) > .3
                                or abs(angle_diff(bearing(here, seed), bearing(course.start, seed))) > 15.):
                            last, stamp, distance_hint = here, now, marker
                            continue
                        if timer.reached() or timer.current_time() - now > .65 or not _flying(ui):
                            return False
                        angle = angle_diff(bearing(here, seed), stick.camera)
                        walk_pulse(ui.device, angle, min(360, round((gap - 1.4) * 1000 / 8.)))
                        adjusted = True
                        distance_hint = None
                        last, stamp = here, now
                        continue
                    else:
                        stick.steer(bearing(here, seed), run=False)
                elif gap > 5.:
                    return False
                distance_hint = marker
            last, stamp = here, now
    finally:
        stick.release()
        stick.fly_vertical_release()
    return False
