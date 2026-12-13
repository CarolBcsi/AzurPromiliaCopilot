"""Verify the start of the two airborne Fris races whose data omits challengeTime."""
import math
import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


def _starting_line(fix, course):
    """The countdown carries the rider 5–7 m down the first straight."""
    if (fix.plane != 101000 or not fix.local or fix.position is None or fix.rotation is None
            or not (fix.similarity >= .68 and fix.inlier >= .42)):
        return False
    start, seed = course.start[:2], course.seeds[0][:2]
    x, z = (p - a for p, a in zip(fix.position, start))
    dx, dz = (b - a for a, b in zip(start, seed))
    distance = math.hypot(dx, dz)
    along = (x * dx + z * dz) / distance
    cross = abs(x * dz - z * dx) / distance
    return (3.5 <= along <= 8. and cross <= .9 and math.dist(fix.position, seed) >= 4.
            and abs(angle_diff(fix.rotation, bearing(start, seed))) <= 16.)


def wait_fris_clock(ui, spec, course):
    """Use 90 s solely to recognise the live clock. Keep the 70 s budget and the 50 s gold target."""
    from tasks.explore.minigames.race import Course, OCR_RACE_CLOCK, _active, _score

    if (game_lang() != 'cn' or spec.id not in (20040, 20042) or spec.plane != 101000 or spec.type != 2
            or 'challengeTime' in spec.parsed_params() or (course.limit, course.gold) != (70, 50)
            or spec != minigame_spec(spec.id) or course != Course.from_spec(spec)):
        return False
    previous = None
    anchored = False
    for _ in ui.loop(skip_first=True, timeout=Timer(8., count=3)):
        frame = ui.device.image
        if (getattr(frame, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or not _active(ui) or not ui.is_mounted() or not ui.is_flying()
                or not ui.is_fly_up_visible() or ui.is_fly_up_locked()):
            return False
        if not anchored and spec.id == 20040:
            # The ground label skipped the normal flight prior after the preview.
            ui.minimap.set_plane(spec.plane, position=course.start[:2], radius=40.)
            anchored = True
        fix = ui.minimap.update(frame, rotation=True)
        if not _starting_line(fix, course):
            previous = None
            continue
        if _score(ui, len(course.seeds)) != 0:
            return False
        view = frame[120:540:8, 240:1060:8].tobytes()
        gap = math.dist(fix.position, course.seeds[0][:2])
        if (previous is not None and previous[1] != view and math.dist(previous[0], fix.position) <= 2.1
                and gap <= previous[2] + .35):
            # PL20042: 01:29 at 7.04 m. Waiting for the next decreasing
            # pair would pass 15 m, already at the first descent.
            text = OCR_RACE_CLOCK.ocr_single_line(frame).replace(' ', '')
            if (re.fullmatch(r'01[:：]2[89]', text) and fix.camera is not None
                    and abs(angle_diff(fix.camera, bearing(course.start, course.seeds[0]))) <= 15.):
                logger.info(f'T02 pl={spec.id}: verified Fris start at {text}, position={fix.position}')
                return True
        previous = fix.position, view, gap
    return False
