"""Recheck a momentary empty flight gauge inside PL10053's first pickup effect."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.state import STAMINA_ICON_AREA


def _flash(image):
    # The green edge of the cyan pickup effect crossed only the upper
    # half of the lightning icon. Never reinterpret an orange warning.
    x, y, x2, y2 = STAMINA_ICON_AREA
    r, g, b = np.moveaxis(image[y:y2, x:x2].astype(np.int16), 2, 0)
    if np.any((r >= 200) & (r - b >= 100) & (g <= 170)):
        return False
    green = (g >= 185) & (g - r >= 60) & (g - b >= 20)
    if green[10:].any() or green.sum() < 10:
        return False
    r, g, b = np.moveaxis(image[548:602, 515:651].astype(np.int16), 2, 0)
    return bool(np.count_nonzero((g - r > 50) & (b - r > 45) & (g >= 195) & (b >= 160)) >= 900)


def long_first_pass(course, previous, fix, dt, height):
    """PL10053: 18.96m in 1.31s. Only request a counter check, never infer a pickup."""
    from tasks.explore.minigames.race import Course, _air_crossing

    if (game_lang() != 'cn' or course != Course.from_spec(minigame_spec(10053))
            or not 1.1 <= dt <= 1.65 or getattr(fix, 'plane', None) != 100000
            or not fix.local or not (fix.similarity >= .8 and fix.inlier >= .5)
            or previous is None or fix.position is None):
        return False
    first, second = course.seeds[:2]
    here = fix.position
    length = math.dist(here, previous)
    return (18. < length <= 20. and 12. <= length / dt <= 16.
            and 5. <= math.dist(previous, first[:2]) <= 8.
            and 8. < math.dist(here, first[:2]) <= 14. and 6. <= math.dist(here, second[:2]) <= 12.
            and previous[1] > first[1] > here[1] > second[1]
            and abs(height - first[2]) <= .7
            and _air_crossing(previous, here, height, height, first, 20.))


def verify_first_orb(ui, course, timer, previous):
    """With both contacts released, confirm a pickup and two fresh views with no stamina bar."""
    from tasks.explore.minigames.race import Course, _active, _score, crossed

    if (game_lang() != 'cn' or course != Course.from_spec(minigame_spec(10053))
            or ui.nav_fly_has_stamina is not False or previous is None
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3) or not _flash(ui.device.image)):
        return False
    first = course.seeds[0]
    last_view = None
    anchor = None
    for _ in ui.loop(skip_first=True, timeout=Timer(2.5)):
        image = ui.device.image
        if (timer.reached() or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat()
                or not _active(ui) or not ui.is_mounted() or not ui.is_flying()
                or not ui.is_fly_up_visible() or ui.is_fly_up_locked()):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (fix.plane != 100000 or not fix.local or p is None or fix.camera is None
                or not (fix.similarity >= .75 and fix.inlier >= .5 and math.isfinite(fix.camera))
                or _score(ui, len(course.seeds)) != 1):
            return False
        if anchor is None:
            if (math.dist(p, first[:2]) > 2.4 or math.dist(previous, first[:2]) <= 2.4 or math.dist(previous, p) > 14.
                    or not crossed(previous, p, first, radius=2., max_span=14.)):
                return False
            anchor = p
            continue
        if (ui.flight_stamina() is not None or math.dist(p, anchor) > 8.
                or math.dist(p, first[:2]) > 9. or math.dist(p, course.seeds[1][:2]) < 8.):
            return False
        view = image[120:540:8, 240:1060:8]
        if last_view is not None and np.count_nonzero(cv2.absdiff(view, last_view).max(axis=2) > 20) >= 8:
            return True
        last_view = view.copy()
    return False


def _narrow_arc(image):
    """02:05:49: the cyan rim crossed the lower icon before the first pickup, with no coloured bar."""
    from tasks.explore.minigames.race_third_flash import _colours
    from tasks.map.control.state import STAMINA_BAR_AREA

    green, warning = _colours(image, STAMINA_ICON_AREA)
    bar, orange = _colours(image, STAMINA_BAR_AREA)
    if warning.any() or orange.any() or bar.any() or not 6 <= green.sum() <= 32:
        return False
    y, x = np.nonzero(green)
    if y.min() < 10 or x.min() < 6 or x.max() > 15 or np.ptp(x) > 4:
        return False
    # A thin, inclined highlight continues well above the icon, unlike
    # a lightning bolt or the filled left edge of an actual gauge.
    r, g, b = cv2.split(image[578:605, 513:533].astype(np.int16))
    line = (g >= 164) & (b >= 145) & (g-r > 24) & (b-r > 14)
    rows, cols = np.nonzero(line)
    if not (54 <= len(rows) <= 144 and len(np.unique(rows)) >= 24
            and line[:6].sum() >= 12 and line[-6:].sum() >= 8):
        return False
    slope = np.median(cols[rows < 6]) - np.median(cols[rows >= 21])
    return bool(2. <= slope <= 7. and np.std(cols + rows*.19) <= 1.9)


def _side_metres(image):
    from assets.explore.race.asset import MG_RACE_SEED
    from module.base.button import get_button
    from tasks.explore.minigames.race_ascent import OCR_SEED_METRES

    hits = get_button(MG_RACE_SEED).match_multi(image, search=(302, 253, 986, 620))
    if len(hits) != 1:
        return False
    x, y = hits[0].area.center()
    if math.dist((x, y), (958, 517)) > 12.:
        return False
    canvas = np.zeros((100, 240, 3), dtype=np.uint8)
    canvas[8:93, 20:220] = cv2.resize(image[y+11:y+28, x-20:x+20], (200, 85), interpolation=cv2.INTER_CUBIC)
    return OCR_SEED_METRES.ocr_single_line(canvas).replace(' ', '') == '6m'


def review_first_arc(ui, course, timer, previous, deadline):
    """A read-only check at 0/13. Return None outside this approach, leaving the pickup check intact."""
    from assets.base.popup.asset import GET_REWARD
    from tasks.combat.enemy import enemy_bars
    from tasks.explore.minigames.camps import _close_plate, _protected
    from tasks.explore.minigames.race import Course, _active, _score
    from tasks.explore.minigames.race_river import _valid
    from tasks.explore.minigames.race_third_flash import _clear
    from tasks.map.resource.resource import angle_diff

    if (game_lang() != 'cn' or previous is None or not math.dist(previous, (228.8, -416.62)) <= .55
            or course != Course.from_spec(minigame_spec(10053))):
        return None
    if (ui.nav_fly_has_stamina is not False or not ui._has_nav_context()
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3)):
        return False
    if _flash(ui.device.image):
        return None
    first = course.seeds[0][:2]
    until = min(deadline, timer.current_time() + 2.5)
    original = prior = count = None
    for _ in ui.loop(skip_first=True, timeout=Timer(2.5, count=3)):
        now = timer.current_time()
        image = ui.device.image
        if (timer.reached() or now >= until or getattr(image, 'shape', None) != (720, 1280, 3)
                or image.dtype != np.uint8 or ui.nav_fly_has_stamina is not False
                or not ui.is_in_main() or not _active(ui) or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD)
                or not ui.is_mounted() or not ui.is_flying() or not ui.is_fly_up_visible() or ui.is_fly_up_locked()
                or ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting() or ui.is_field_locked_on()
                or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1. or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        if (not _valid(fix) or not (fix.similarity >= .85 and fix.inlier >= .5)
                or _protected(ui) or _close_plate(image)
                or ui.nav_gate_at(fix.plane, fix.position)
                or not ui.nav_flight_clear_of_gates(fix.plane, previous, fix.position)):
            return False
        here = fix.position
        gap = math.dist(here, first)
        view = image[120:540:8, 240:1060:8]
        if original is None:
            if (ui.flight_stamina() != 0. or not _narrow_arc(image) or not 5.65 <= gap <= 6.85
                    or not math.dist(here, (229.45, -413.41)) <= .6
                    or abs(angle_diff(fix.camera, 217.5)) > 6.
                    or not _side_metres(image) or _score(ui, 13) != 0
                    or image is not ui.device.image or timer.current_time() >= until):
                return False
            original = view.copy()
            continue
        if (ui.flight_stamina() is not None or not _clear(image) or gap > 7.
                or math.dist(here, previous) > 11. or math.dist(here, course.seeds[1][:2]) <= 8.):
            return False
        if any(np.count_nonzero(cv2.absdiff(view, old).max(axis=2) > 20) < 8
               for old in (original, prior) if old is not None):
            continue
        score = _score(ui, 13)
        if (score not in (0, 1) or (score == 1 and gap > 2.4) or (count == 1 and score == 0)
                or image is not ui.device.image or timer.reached() or timer.current_time() >= until):
            return False
        if score == count:
            return True
        prior, count = view.copy(), score
    return False
