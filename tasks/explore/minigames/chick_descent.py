"""PL10105. The eastern stack is below the transformed chick, under the cave ceiling."""
import math
import time

import cv2
import numpy as np

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.chick_course import FAR, STACK, _passage
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_ascent import OCR_SEED_METRES
from tasks.map.resource.resource import angle_diff


def _markers(image):
    """Two low markers. Only the isolated eastern seed has a legible, unstacked distance."""
    hits = get_button(MG_RACE_SEED).match_multi(image, search=(330, 410, 950, 666))
    if len(hits) != 2:
        return None
    pair = sorted(((a+c)//2, (b+d)//2) for a, b, c, d in (hit.area for hit in hits))
    (x, y), (cx, cy) = pair
    if not (444 <= x <= 471 and 570 <= y <= 583 and 635 <= cx <= 650 and 596 <= cy <= 604
            and 170 <= cx-x <= 200 and 17 <= cy-y <= 30):
        return None
    label = image[y+11:y+28, x-20:x+20]
    canvas = np.zeros((100, 240, 3), np.uint8)
    canvas[8:93, 20:220] = cv2.resize(label, (200, 85), interpolation=cv2.INTER_CUBIC)
    if OCR_SEED_METRES.ocr_single_line(canvas).strip().replace(' ', '') == '10m':
        return pair
    return None


def _spread(image):
    """The camera is against the cave wall. An airborne crown now occupies most of the lower view."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return False
    r, g, b = cv2.split(image[159:618, 300:990].astype(np.int16))
    green = (g > 120) & (g-b > 56) & (g-r > 19) & (r > 65)
    # 21:35:48 and 23:01:16. On the way off the stack the crown
    # shrank from 69–82% to 5%, with the same markers still in view.
    core = green[286:391, 132:538]
    return (.62 <= green[241:].mean() <= .89 and core.mean() >= .90 and green[:210].mean() < .005
            and g[286:391, 132:538][core].std() >= 6.)


def _quiet(ui):
    from tasks.explore.minigames.chick import _active

    return (_active(ui) and not ui.appear(POPUP_CONFIRM) and not _protected(ui) and not _close_plate(ui.device.image)
            and not enemy_bars(ui.device.image) and not ui.is_field_combat() and not ui.is_auto_fighting()
            and not ui.is_combo() and not ui.joystick.is_down)


def over_stack(ui, spec, target, remaining, height, history):
    """Authorize one fold only. The caller still needs two new matching score readings for every pickup."""
    if (game_lang() != 'cn' or spec != minigame_spec(10105) or getattr(ui, '_mg_chick_course', None) != spec.id
            or height != STACK[-1][2] or target != FAR[1] or sorted(remaining) != sorted(FAR)
            or len(history) < 2 or not ui._has_nav_context()):
        return False
    first, before, start = history[-2]
    second, after, end = history[-1]
    if (ui.device.image is not after or not .16 <= end-start <= 1.35
            or not 0. <= time.perf_counter()-end <= .6):
        return False
    for fix, image in ((first, before), (second, after)):
        if (not fix.local or fix.plane != spec.plane or fix.position is None or fix.camera is None
                or not (fix.similarity >= .91 and fix.inlier >= .63 and 217. <= fix.camera <= 231.)
                or not math.dist(fix.position, target[:2]) <= .7 or not _spread(image)):
            return False
    if (math.dist(first.position, second.position) > .16 or abs(angle_diff(first.camera, second.camera)) > 4.
            or not _quiet(ui) or not _passage(ui, spec, second.position, FAR[0][:2])):
        return False
    diff = cv2.absdiff(before[400:570, 360:930], after[400:570, 360:930]).max(axis=2)
    if np.count_nonzero(diff > 24) < 2500:
        return False
    a, b = _markers(before), _markers(after)
    return bool(a and b and all(math.dist(p, q) <= 4. for p, q in zip(a, b))
                and time.perf_counter()-end <= 1.4 and ui.device.image is after)
