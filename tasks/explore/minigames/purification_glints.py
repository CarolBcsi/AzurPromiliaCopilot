"""PL20126 opening. Distinguish two dim specks only to wait for an unobstructed view."""
import math

import numpy as np

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def opening_view(ui, spec):
    """Keep waiting only on the same upright field HUD at the original core."""
    image = ui.device.image
    if (game_lang() != 'cn' or not spec or spec.id != 20126 or spec.type != 3 or spec.plane != 101000
            or spec != minigame_spec(20126) or spec.pos != (424.5, 95.8, 231.734)
            or getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.is_mounted() or ui.is_flying() or not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return False
    fix = ui.minimap.update(image, rotation=False)
    return (fix.local and fix.plane == spec.plane and fix.position is not None and fix.camera is not None
            and fix.similarity >= .68 and fix.inlier >= .42 and math.dist(fix.position, (424., 95.6)) <= 1.
            and abs(angle_diff(fix.camera, 270.)) <= 12. and not ui.nav_gate_at(spec.plane, fix.position))


def _speck(image, plate, centre, red_range, bright_limit):
    icon = plate.icon
    score = getattr(plate, 'similarity', None)
    if not isinstance(score, (float, np.floating)) or not .70 <= score <= .72 or math.dist(icon, centre) > 8.:
        return False
    x, y = map(int, icon)
    # Include the level and name background to the left of the icon.
    # At 23:27:00 the entire strip was violet, with no cyan or neutral
    # pixels. The three highlights near (501,478) were blue as well.
    strip = image[y-14:y+15, x-75:x+15].astype(np.int16)
    red, green, blue = np.moveaxis(strip, 2, 0)
    if (np.any(blue - green < 24) or np.any(blue - green > 64)
            or np.any(green - red < 3) or np.any(green - red > 21)
            or blue.min() < 125 or red.max() > 185):
        return False
    tile = red[2:27, 63:88]
    median = np.median(tile)
    bright = tile > median + 25
    core = np.count_nonzero(bright[11:18, 8:15])
    return (red_range[0] <= median <= red_range[1] and tile.std() <= 11.
            and np.count_nonzero(tile >= 175) <= bright_limit and 7 <= core <= 18
            and np.count_nonzero(bright) - core <= 2)


def wait_for_pair(ui, spec, plates):
    """Called after the original special and close-plate checks. True can only suppress input."""
    from tasks.explore.minigames.camps import OCR_WAVE_CURRENT, OCR_WAVE_TOTAL

    image = ui.device.image
    if (len(plates) != 2 or not opening_view(ui, spec) or ui.is_field_combat() or ui.is_auto_fighting()
            or ui.is_combo() or ui.is_field_locked_on(image) or enemy_bars(image)):
        return False
    if not all(isinstance(getattr(p, 'icon', None), tuple) and len(p.icon) == 2
               and all(isinstance(v, (int, np.integer)) for v in p.icon) for p in plates):
        return False
    upper, lower = sorted(plates, key=lambda p: p.icon[1])
    return (_speck(image, upper, (405, 161), (90, 105), 0)
            and _speck(image, lower, (501, 478), (128, 144), 3)
            and OCR_WAVE_CURRENT.ocr_single_line(image).strip() == '0'
            and OCR_WAVE_TOTAL.ocr_single_line(image).strip() == '3')
