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
