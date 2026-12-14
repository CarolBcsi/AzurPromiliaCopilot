"""PL10077: inspect the third orb crossing the stamina icon with both contacts released."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_ascent import _range_marker
from tasks.explore.minigames.race_river import _valid
from tasks.map.control.state import STAMINA_BAR_AREA, STAMINA_ICON_AREA
from tasks.map.resource.resource import angle_diff

_RETRY = (198.15, -263.47)


def _colours(image, area):
    x, y, x2, y2 = area
    r, g, b = cv2.split(image[y:y2, x:x2].astype(np.int16))
    return (g >= 185) & (g-r >= 60) & (g-b >= 20), (r >= 200) & (r-b >= 100) & (g <= 170)


def _orb(image):
    """01:46:38: a lime centre and two separate cyan arcs above and below the gauge."""
    green, warning = _colours(image, STAMINA_ICON_AREA)
    bar, orange = _colours(image, STAMINA_BAR_AREA)
    if (warning.any() or orange.any() or green[8:].any() or not 3 <= green.sum() <= 65
            or bar.sum() > 2 or bar.sum(axis=0).max() >= 2):
        return False
    r, g, b = cv2.split(image[530:623, 496:577].astype(np.int16))
    cyan = (r < 190) & (g >= 144) & (b >= 172) & (b-r >= 51) & (g-r >= 28)
    lime = (r > 169) & (g > 203) & (b < 190) & (g-b >= 48) & (g-r > 5)
    return bool(190 <= lime[40:72, 14:58].sum() <= 440 and lime[56:76, 17:37].sum() >= 55
                and cyan[:21, :54].sum() >= 42 and cyan[55:, 46:].sum() >= 70)


def _clear(image):
    # A missing lightning glyph alone cannot clear a visible gauge.
    for area in (STAMINA_ICON_AREA, STAMINA_BAR_AREA):
        green, orange = _colours(image, area)
        if orange.any() or green.any():
            return False
    return True


def verify_retry(ui, course, timer, previous, deadline):
    """No inputs, inferred pickups or deadline changes. Any further gauge reading aborts."""
    from tasks.explore.minigames.race import Course, _active, _score

    if (game_lang() != 'cn' or course != Course.from_spec(minigame_spec(10077))
            or ui.nav_fly_has_stamina is not False or previous is None
            or not math.dist(previous, _RETRY) <= .55 or not ui._has_nav_context()):
        return False
    until = min(deadline, timer.current_time() + 2.5)
    first = prior = None
    count = None
    for _ in ui.loop(skip_first=True, timeout=Timer(2.5, count=3)):
        now = timer.current_time()
        image = ui.device.image
        if (timer.reached() or now >= until or getattr(image, 'shape', None) != (720, 1280, 3)
                or image.dtype != np.uint8 or ui.nav_fly_has_stamina is not False
                or not ui.is_in_main() or not _active(ui) or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD)
                or not ui.is_mounted() or not ui.is_flying() or not ui.is_fly_up_visible() or ui.is_fly_up_locked()
                or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1. or ui.is_field_combat() or ui.is_combo()
                or ui.is_auto_fighting() or ui.is_field_locked_on() or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        if (not _valid(fix) or not (fix.similarity >= .9 and fix.inlier >= .6)
                or _protected(ui) or _close_plate(image) or ui.nav_gate_at(fix.plane, fix.position)
                or not ui.nav_flight_clear_of_gates(fix.plane, previous, fix.position)):
            return False
        view = image[120:540:8, 240:1060:8]
        if first is None:
            if (ui.flight_stamina() != 0. or not _orb(image) or math.dist(previous, fix.position) > .65
                    or abs(angle_diff(fix.camera, 165.)) > 8. or _score(ui, 13) != 2):
                return False
            marker = _range_marker(image)
            if (not marker or marker[2] != 6 or math.dist(marker[:2], (632, 600)) > 14.
                    or image is not ui.device.image or timer.current_time() >= until):
                return False
            first = view.copy()
            logger.info('T02 pl=10077: third orb over stamina icon, holding both contacts released')
            continue
        if (ui.flight_stamina() is not None or not _clear(image)
                or math.dist(previous, fix.position) > 7. or math.dist(fix.position, course.seeds[2][:2]) > 5.):
            return False
        if any(np.count_nonzero(cv2.absdiff(view, old).max(axis=2) > 20) < 8
               for old in (first, prior) if old is not None):
            continue
        score = _score(ui, 13)
        if (score not in (2, 3) or image is not ui.device.image or timer.reached() or timer.current_time() >= until
                or (score == 3 and math.dist(fix.position, course.seeds[2][:2]) > 2.4)):
            return False
        if score == count:
            return True
        prior, count = view.copy(), score
    return False
