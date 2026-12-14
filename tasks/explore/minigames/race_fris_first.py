"""Approach the first orb on the short PL20116 and PL20118 opening straights."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_fris_cone import _inner_cone
from tasks.explore.minigames.race_river import _flying
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON, walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing

# Running clock, not the fly-through. Coordinates and blue indicator
# centres agree in the 01:44/13:37 and 01:48/13:42 recordings.
_STARTS = {
    20116: ((331.08, -275.79), (565, 158), 19.),
    20118: ((-310.83, 107.19), (626, 185), 88.),
}


def _marker(image):
    hits = get_button(MG_RACE_SEED).match_multi(image, search=None)
    if len(hits) != 1:
        return None
    x1, y1, x2, y2 = hits[0].area
    return (x1+x2)//2, (y1+y2)//2


def _fris_start_marker(image, pid):
    """Recheck only the stationary opening icon against its own measured blue disc."""
    # 17:57:24–40: the background pulsed behind the translucent disc.
    # A weaker luma peak can locate the patch but cannot verify it.
    button = get_button(MG_RACE_SEED)
    hits = button.match_multi(image, search=None, similarity=.69)
    if len(hits) != 1:
        return None
    x1, y1, x2, y2 = hits[0].area
    centre = (x1+x2)//2, (y1+y2)//2
    if pid not in _STARTS or math.dist(centre, _STARTS[pid][1]) > 3.:
        return None
    patch = image[y1:y2, x1:x2]
    template = button.templates[0].image
    if patch.shape != (20, 24, 3) or template.shape != patch.shape:
        return None

    def colours(im):
        red, green, blue = cv2.split(im.astype(np.int16))
        white = (blue >= 215) & (green >= 171) & (red > 145) & (blue-red < 80)
        cyan = (blue-red >= 38) & (green-red > 19) & (blue > 152) & (blue-green > 8)
        return white, cyan

    white, cyan = colours(patch)
    glyph, ring = colours(template)
    if (not 104 <= white.sum() <= 135 or not 348 <= cyan.sum() <= 406
            or np.count_nonzero(cyan & ring) < .87 * ring.sum()
            or np.count_nonzero(white & glyph) < .69 * np.count_nonzero(white | glyph)):
        return None
    # Both sides of the 22x15 arch and the short central stroke are
    # distinct. An unrelated blue HUD button or a flash lacks this gap.
    _, _, stats, _ = cv2.connectedComponentsWithStats(white.astype(np.uint8))
    parts = sorted((n, x, y, w, h) for x, y, w, h, n in stats[1:].tolist() if n > 8)
    if len(parts) != 2:
        return None
    (n, x, y, w, h), (area, u, v, width, height) = parts
    if (17 <= n <= 27 and 8 <= x <= 10 and y == 0 and 4 <= w <= 6 and 6 <= h <= 8
            and 85 <= area <= 110 and u == 1 and v == 0 and 21 <= width <= 22 and 14 <= height <= 16):
        return centre
    return None


def _course(course):
    from tasks.explore.minigames.race import Course

    if course.kind != 1 or len(course.seeds) != 13 or game_lang() != 'cn':
        return None
    for pid in _STARTS:
        spec = minigame_spec(pid)
        if (spec and spec.type == 2 and spec.plane == 101000 and course == Course.from_spec(spec)
                and 2.5 <= course.seeds[0][2] - course.start[2] <= 2.7):
            return pid
    return None


def _launch_camera(pid, previous, fix, marker):
    if previous is None or marker is None:
        return None
    origin, centre, expected = _STARTS[pid]
    prior, last = previous
    if (last is None or math.dist(prior.position, fix.position) > .35 or math.dist(last, marker) > 5.
            or any(math.dist(view, centre) > 9. for view in (last, marker))):
        return None
    # 20118: 87.8° -> 73.1° with an unchanged x626 indicator and 89°
    # player arrow. Repeating the false turn missed the orb by 2.39 m.
    cameras = []
    for sample in (prior, fix):
        if (math.dist(sample.position, origin) > .55 or sample.rotation is None
                or not abs(angle_diff(sample.rotation, 8. if pid == 20116 else 89.)) <= 6.):
            return None
        if abs(angle_diff(sample.camera, expected)) <= 5.:
            cameras.append(sample.camera)
        elif pid != 20118 or not 71. <= sample.camera <= 78.:
            return None
    return sum(cameras) / len(cameras) if cameras else None


def _corridor(ui, fix, origin, seed):
    if (fix.plane != 101000 or not fix.local or fix.position is None or fix.camera is None
            or not all(map(math.isfinite, (*fix.position, fix.camera)))
            or not (fix.similarity >= .88 and fix.inlier >= .5)
            or ui.nav_gate_at(101000, fix.position) or ui.nav_gate_at(101000, seed)
            or not ui.nav_flight_clear_of_gates(101000, fix.position, seed)):
        return False
    x, z = (p-a for p, a in zip(fix.position, origin))
    dx, dz = (b-a for b, a in zip(seed, origin))
    distance = math.hypot(dx, dz)
    return (-.8 <= (x*dx + z*dz) / distance <= distance + 5.5
            and abs(x*dz - z*dx) / distance <= 2.4)


def _lift_heading(ui, frame, previous, fix, camera, marker):
    """Recheck only the first horizontal input after the measured PL20118 lift."""
    origin, _, _ = _STARTS[20118]
    if (previous is None or marker is None or not 71. <= fix.camera <= 81.
            or not 86. <= camera <= 91. or abs(marker[0] - 627) > 5 or not 240 <= marker[1] <= 276
            or math.dist(previous.position, fix.position) > .15
            or abs(angle_diff(previous.camera, camera)) > 3.):
        return False
    for sample in (previous, fix):
        if (not (sample.similarity >= .96 and sample.inlier >= .54) or math.dist(sample.position, origin) > .18
                or sample.rotation is None or not abs(angle_diff(sample.rotation, 89.)) <= 2.):
            return False
    # 02:02:28: x=626 -> 627 as the marker dropped 67px. The
    # outer ring shifted west while both inner bands stayed at 89°.
    inner = _inner_cone(ui.minimap, frame, fix, narrow=True)
    return (inner is not None and abs(angle_diff(inner, camera)) <= 2.
            and abs(angle_diff(inner, fix.rotation)) <= 2. and not ui.appear(GET_REWARD)
            and not ui.is_field_locked_on() and ui.is_hp_bar() and ui.hp_ratio() == 1.
            and frame is ui.device.image)


def fris_first(ui, course, timer, stick):
    """Run after the verified clock. Only two new 1/13 readings near the first orb can return True."""
    from tasks.explore.minigames.race import _score, crossed

    pid = _course(course)
    if pid is None or ui.nav_fly_has_stamina is not False:
        return None
    if not ui._has_nav_context():
        return False
    origin, centre, _ = _STARTS[pid]
    seed = course.seeds[0][:2]
    begin = stamp = timer.current_time()
    previous = camera = view = last_step = None
    steps = 0
    contact = first_read = False
    stick.release()
    stick.fly_vertical_release()
    for _ in ui.loop(skip_first=True, timeout=16.):
        now = timer.current_time()
        frame = ui.device.image
        if (timer.reached() or now - begin > 16. or now - stamp > 2.5
                or getattr(frame, 'shape', None) != (720, 1280, 3)):
            return False
        fix = ui.minimap.update(frame, rotation=camera is None or (pid == 20118 and not steps))
        if not _corridor(ui, fix, origin, seed) or not _flying(ui):
            return False
        fresh = frame[120:540:8, 240:1060:8]
        if view is not None and np.count_nonzero(cv2.absdiff(view, fresh).max(axis=2) > 20) < 8:
            continue
        view = fresh.copy()
        here = fix.position
        gap = math.dist(here, seed)
        prior = previous[0].position if previous else None
        if prior and math.dist(prior, here) > min(14., max(1., (now-stamp) * 16.)):
            return False
        stamp = now
        score = _score(ui, 13)
        if score not in (0, 1) or timer.reached() or timer.current_time() - begin > 16.:
            return False
        if steps and crossed(prior, here, seed, max_span=12.):
            contact = True
        if score == 1:
            if not contact or gap > 5.5:
                return False
            if first_read:
                return True
            first_read = True
            previous = fix, None
            continue
        if first_read:
            return False
        marker = _marker(frame)
        if camera is None:
            if marker is None and math.dist(here, origin) <= .55:
                marker = _fris_start_marker(frame, pid)
            camera = _launch_camera(pid, previous, fix, marker)
            previous = fix, marker
            if camera is None:
                continue
            # At 13:37:37 horizontal separation was only 1.49 m but the
            # first orb was still 4 m away below the rider. Queue release
            # before the next screenshot, then wait for a measured shift.
            if (not _flying(ui) or timer.reached() or timer.current_time() - now > .8
                    or timer.current_time() - begin > 16.):
                return False
            logger.info(f'T02 pl={pid}: short lift below first orb from {here}, camera={camera:.1f}°')
            stick.tap(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=380)
            continue
        last_fix = previous[0]
        previous = fix, marker
        if contact or gap <= 1.4:
            continue
        if steps >= 5 or (last_step and gap > last_step + .8):
            return False
        if abs(angle_diff(fix.camera, camera)) > 8.:
            if pid == 20118 and not steps:
                if not _lift_heading(ui, frame, last_fix, fix, camera, marker):
                    logger.info(f'T02 pl=20118: unverified lift heading {fix.camera:.1f}° at {here}, marker={marker}')
                    return False
                logger.info(f'T02 pl=20118: verified lift heading {camera:.1f}° despite outer cone {fix.camera:.1f}°')
            elif pid != 20118 or not 71. <= fix.camera <= 78.:
                return False
        # Do not keep nudging on a frozen position, a hidden marker or
        # a light pinned to the bottom after overshooting vertically.
        if (not marker or not centre[1] + 30 <= marker[1] <= 480 or abs(marker[0] - 640) > 110
                or (last_step and gap > last_step - .5)):
            continue
        if not _flying(ui) or timer.reached() or timer.current_time() - begin > 16.:
            return False
        # 18:01:41: the first 680 ms step on 20118 ended 10.81 m
        # short. A delayed OCR must not send this input, but the
        # previous pulse is already up. Recheck a fresh frame instead.
        if timer.current_time() - now > .65:
            if pid != 20118 or not steps:
                return False
            continue
        # The mount covered 13.96 m between two frames with the stick
        # held. Use only a bounded walk pulse, remeasuring on each step.
        heading = angle_diff(bearing(here, seed), camera + GotoController.CONE_OFFSET)
        ms = min(680, max(90, round(1000 * (gap-1.) / 8.)))
        walk_pulse(ui.device, heading, ms)
        last_step = gap
        steps += 1
    return False
