"""Two measured flashes at the start of CN purification. A match can only request a pause."""
import math
import time

import cv2
import numpy as np

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff
from tasks.map.world.world import SKIP

_LANDINGS = {
    20126: ((423.94, 95.70), 290., ((774, 196),)),
    20128: ((-356.35, 713.40), 283., ((342, 120), (510, 122), (767, 219))),
}


def _at_landing(ui, spec):
    image = ui.device.image
    if (game_lang() != 'cn' or spec.id not in _LANDINGS or spec.type != 3 or spec.plane != 101000
            or spec != minigame_spec(spec.id) or getattr(image, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_mounted()
            or ui.is_flying() or ui.is_field_locked_on(image) or boss_hp_ratio(image) is not None
            or boss_active_layer_ratio(image) is not None):
        return False
    position, angle, _ = _LANDINGS[spec.id]
    fix = ui.minimap.update(image, rotation=False)
    return (fix.local and fix.plane == spec.plane and fix.position is not None and fix.camera is not None
            and fix.similarity >= .86 and fix.inlier >= .60 and math.dist(fix.position, position) <= .35
            and abs(angle_diff(fix.camera, angle)) <= 6. and not ui.nav_gate_at(spec.plane, fix.position)
            and ui.field_special_kibo() is None)


def _violet(image, centre):
    x, y = centre
    # Include the level strip. A white letter, a dark label or the cyan
    # outline of a normal plate breaks the violet tint across this area.
    strip = image[y-14:y+15, x-75:x+15].astype(np.int16)
    r, g, b = cv2.split(strip)
    if (np.any(b - g < 23) or np.any(b - g > 68) or np.any(g - r < -6) or np.any(g - r > 36)
            or r.min() < 60 or r.max() > 218 or np.any(r[:, :55] >= 175)):
        return False
    tile = strip[2:27, 63:88]
    red, green, blue = cv2.split(tile)
    bright = red > np.median(red) + 25
    core = bright[7:19, 7:18].sum()
    white = tile.min(axis=2) >= 175
    cyan = (blue - red > 40) & (green - red > 24)
    if cyan[7:19, 7:18].any():
        return False
    if centre == (774, 196):
        # 11:59:58. The two pale pixels belong to a second speck at
        # bottom right, outside the dark centre of the candidate.
        return (70 <= np.median(red) <= 82 and 12 <= core <= 20 and 19 <= bright.sum() <= 32
                and 1 <= white.sum() <= 3 and white[19:, 20:].sum() == white.sum() and cyan.sum() <= 9)
    if r[:, :55].std() > 7. or not 68 <= np.median(red) <= 98:
        return False
    if centre == (510, 122):
        return (30 <= core <= 46 and bright.sum() - core <= 3 and 6 <= white.sum() <= 13
                and white[7:19, 7:18].sum() == white.sum() and cyan.sum() <= 35)
    if white.any() or cyan.any():
        return False
    if centre == (342, 120):
        return 12 <= core <= 22 and bright.sum() == core
    return core == 0 and 4 <= bright.sum() <= 10 and bright[:, :5].sum() == bright.sum()


def landing_flash(ui, spec, plates):
    """Only after the ordinary special, close plate and dialog checks, following a quiet frame."""
    image = ui.device.image
    if (not plates or not _at_landing(ui, spec) or ui.is_field_combat() or ui.is_combo()
            or ui.is_auto_fighting() or enemy_bars(image)
            or enemy_bars(cv2.addWeighted(image, 1.5, image, 0., -85.))):
        return False
    centres = _LANDINGS[spec.id][2]
    seen = set()
    for plate in plates:
        icon = getattr(plate, 'icon', None)
        score = getattr(plate, 'similarity', None)
        if (not isinstance(icon, tuple) or len(icon) != 2 or not all(isinstance(v, (int, np.integer)) for v in icon)
                or not isinstance(score, (float, np.floating)) or not .70 <= score <= .72):
            return False
        hit = next((p for p in centres if math.dist(p, icon) <= 3.), None)
        if hit is None or hit in seen:
            return False
        seen.add(hit)
    # A marginal icon can flicker over the .70 threshold. Verify the
    # whole pattern, even the specks the plate detector did not report.
    if not all(_violet(image, p) for p in centres):
        return False
    if spec.id == 20128:
        return not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
    return ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75) and _zero(image)


def _zero(image):
    from tasks.explore.minigames.camps import OCR_WAVE_CURRENT, OCR_WAVE_TOTAL

    return (OCR_WAVE_CURRENT.ocr_single_line(image).strip() == '0'
            and OCR_WAVE_TOTAL.ocr_single_line(image).strip() == '3')


def _core_pose(ui, spec, *, entering=False):
    """The objective was already active in the first frame after both 14:50 landings."""
    image = ui.device.image
    if (game_lang() != 'cn' or spec.id not in _LANDINGS or spec != minigame_spec(spec.id)
            or spec.type != 3 or spec.plane != 101000 or getattr(image, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_mounted()
            or ui.is_flying() or ui.is_field_locked_on(image) or ui.field_special_kibo() is not None
            or not ui.is_hp_bar() or not .55 <= ui.hp_ratio() <= 1.
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None
            or (not entering and not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75))):
        return None
    fix = ui.minimap.update(image, rotation=False)
    if (fix.local and fix.plane == spec.plane and fix.position is not None and fix.camera is not None
            and math.isfinite(fix.camera) and fix.similarity >= .86 and fix.inlier >= .60
            and math.dist(fix.position, spec.pos[:2]) <= 2.25 and not ui.nav_gate_at(spec.plane, fix.position)):
        return fix.position, fix.camera
    return None


def opening_mist(ui, spec, plates):
    """Request a stationary pause only. Never transfer an ambiguous picture into combat."""
    if len(plates) != 3 or ui.is_combo() or ui.is_auto_fighting():
        return None
    pose = _core_pose(ui, spec)
    if pose is None:
        return None
    image = ui.device.image
    r, g, b = cv2.split(image[135:595:5, 250:1000:5].astype(np.int16))
    # 20126 and 20128: mist covers 92% and 73% of the field. Its
    # specks extend through the level strip without a cyan ring or dark label.
    if np.mean((b - g > 21) & (b - g < 69) & (g - r >= -6) & (g - r <= 34)) < .70:
        return None
    seen = []
    for plate in plates:
        icon = getattr(plate, 'icon', None)
        if (not isinstance(icon, tuple) or len(icon) != 2 or not all(isinstance(z, (int, np.integer)) for z in icon)
                or not .70 <= getattr(plate, 'similarity', 1.) <= .72 or any(math.dist(icon, p) < 70 for p in seen)):
            return None
        x, y = icon
        if not (250 <= x <= 1050 and 150 <= y <= 575):
            return None
        r, g, b = cv2.split(image[y-14:y+15, x-75:x+15].astype(np.int16))
        if (r.min() < 96 or np.any(g - r > 20) or np.any(g - r < -4) or np.any(b - g < 3)
                or np.any(b - g > 60) or np.mean(b - g >= 30) < .91
                or np.count_nonzero(r >= 175) > 160 or np.std(r) > 22.):
            return None
        seen.append(icon)
    return pose if _zero(image) else None


def descent_mist(ui, spec, plates):
    """Wait through a falling spark before the objective appears. A name or card still stops the visit."""
    if spec.id != 20128 or len(plates) != 1 or ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75):
        return None
    image = ui.device.image
    plate = plates[0]
    icon = getattr(plate, 'icon', None)
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not isinstance(icon, tuple) or len(icon) != 2
            or not all(isinstance(z, (int, np.integer)) for z in icon)
            or not .70 <= getattr(plate, 'similarity', 1.) <= .72):
        return None
    x, y = icon
    if not (280 <= x <= 960 and 150 <= y <= 520):
        return None
    # 18:58:33, PL20128. Fog filled 95.6% of the field. The six pale
    # pixels at (509,252) were surrounded by a featureless blue strip
    # all the way through the level box and the species line.
    r, g, b = cv2.split(image[135:595:5, 250:1000:5].astype(np.int16))
    if np.mean((b-g > 21) & (b-g < 69) & (g-r >= -6) & (g-r <= 34)) < .93:
        return None
    text = image[y-18:y+30, x-67:x-15]
    if text.min() < 76 or text.max() > 188 or text.std(axis=(0, 1)).max() > 4.:
        return None
    r, g, b = cv2.split(image[y-14:y+15, x-14:x+15].astype(np.int16))
    bright = r > 132
    if (not 86 <= np.median(r) <= 113 or r.min() < 76 or r.max() > 220 or not 8 <= bright.sum() <= 38
            or np.count_nonzero(r >= 175) > 10 or bright[8:21, 8:21].sum() != bright.sum()
            or np.any(g-r < 0) or np.any(g-r > 33) or np.any(b-g < 16) or np.any(b-g > 68)):
        return None
    if (ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting() or enemy_bars(image)
            or enemy_bars(cv2.addWeighted(image, 1.5, image, 0., -85.))):
        return None
    pose = _core_pose(ui, spec, entering=True)
    if (pose is None or math.dist(pose[0], spec.pos[:2]) > 1.25 or abs(angle_diff(pose[1], 283.)) > 6.
            or ui.device.image is not image):
        return None
    return LandingPause(image, pose, descent=True)


class LandingPause:
    """Consume only fresh pictures from the existing observation loop. No controls or additional timeout."""

    def __init__(self, image, pose=None, *, descent=False):
        self.started = time.monotonic()
        self.pose = pose
        self.descent = descent
        self.samples = [image[60:600:8, 150:1100:8].copy()]

    def check(self, ui, spec):
        entering = spec.id == 20128 and len(self.samples) == 1
        if self.pose is not None:
            here = _core_pose(ui, spec, entering=True) if self.descent and entering else _core_pose(ui, spec)
            if (here is None or math.dist(here[0], self.pose[0]) > .45
                    or abs(angle_diff(here[1], self.pose[1])) > 8.):
                return SKIP
        elif not _at_landing(ui, spec):
            return SKIP
        if entering and time.monotonic() - self.started > 3.:
            return SKIP
        if not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75):
            if (entering and not ui.is_field_combat() and not ui.is_combo() and not ui.is_auto_fighting()
                    and not enemy_bars(ui.device.image)):
                return 'wait'
            return SKIP
        view = ui.device.image[60:600:8, 150:1100:8]
        if any(np.count_nonzero(cv2.absdiff(view, old).max(axis=2) > 20) < 8 for old in self.samples):
            return 'wait'
        if len(self.samples) == 1 and not _zero(ui.device.image):
            return SKIP
        self.samples.append(view.copy())
        # Drop three clean frames before the normal two readings.
        return 'wait' if len(self.samples) <= 4 else None
