"""PL20015: the sunlit sand behind the saddle and reticle can only justify a new camera view."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_TIMER, MG_MOLE_UNLOCKED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames import mole
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.state import MOUNT_AREA
from tasks.map.resource.resource import angle_diff, bearing

SIGN_STANCE = (477.85, 633.71)


def _white_icons(image):
    """Frames 14–126: 359–368 white pixels and no yellow in the central 30 px of the saddle."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    left, top, right, bottom = MOUNT_AREA
    saddle = image[top+15:bottom-15, left+15:right-15]
    r, g, b = cv2.split(saddle.astype(np.int16))
    if (np.count_nonzero(saddle.min(axis=2) > 200) < 330
            or np.any((r > 220) & (g > 180) & (b < 170) & (r - b > 60))):
        return False
    match = get_button(MG_MOLE_UNLOCKED).match_template_white(image, threshold=215, similarity=.96)
    if not match:
        return False
    x, y, x2, y2 = match.area
    patch = cv2.cvtColor(image[y:y2, x:x2], cv2.COLOR_RGB2GRAY)
    return bool(patch[mole._RIM].mean() - patch[mole._FILL].mean() >= 10.)


def _safe_frame(ui, spec, mesh):
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.appear(MG_MOLE_TIMER)
            or not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat() or ui.is_auto_fighting()
            or ui.is_combo() or enemy_bars(image) or ui.is_flying() or ui.is_fly_up_visible() or ui.nav_riding
            or ui.nav_flying or ui.mount_dash_ready() or ui.mount_satiety() is not None
            or ui.flight_stamina() is not None or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return None
    fix = ui.minimap.update(image, rotation=False)
    here = fix.position
    if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
            or not (fix.similarity >= .9 and fix.inlier >= .5) or math.dist(here, SIGN_STANCE) > .3
            or mole._protected(ui) or ui.nav_gate_at(spec.plane, here)):
        return None
    y = _floor(mesh, here)
    if y is None or abs(y - 220.9) > .45:
        return None
    return fix


def review_sand_view(ui, spec, holes):
    """Pan at most once. Only fresh frames passing the original guards can resume ordinary observation."""
    if (game_lang() != 'cn' or spec.id != 20015 or spec.plane != 101000 or spec != minigame_spec(20015)
            or getattr(ui, '_mole_sign_read', None) != spec.id or not ui._has_nav_context()
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return False
    target = initial = origin = deadline = None
    for turned in (False, True):
        previous = None
        for _ in ui.loop(skip_first=not turned, timeout=Timer(5., count=3)):
            now = time.monotonic()
            fix = _safe_frame(ui, spec, mesh)
            if fix is None:
                return False
            # At 63.39 s the label vanished for one frame. It breaks the pair,
            # even if the score underneath it remains legible.
            if not ui.appear(MG_MOLE_GOAL):
                previous = None
                continue
            image = ui.device.image
            if turned:
                # The white glyph alone can never override either veto.
                if math.dist(origin, fix.position) > .15:
                    return False
                if ui.is_mounted() or ui.is_field_locked_on() or mole._locked(ui):
                    previous = None
                    continue
                if (abs(angle_diff(fix.camera, initial)) < 6.
                        or abs(angle_diff(bearing(fix.position, target), fix.camera)) > 14.):
                    previous = None
                    continue
            elif (not ui.is_mounted() or not mole._locked(ui) or not _white_icons(image)
                  or abs(angle_diff(fix.camera, 264.5)) > 7.):
                return False
            if mole.OCR_MOLE_GOAL.ocr_single_line(image) != (0, 10, 10):
                return False
            seconds = mole._clock_sample(image, 70)
            if seconds is None or seconds < 5.:
                return False
            if turned and abs(now + seconds - deadline) > .8:
                return False
            sample = image[120:540:8, 240:1060:8]
            point = mole._view_hole(fix, holes)
            if point is None or math.dist(point[:2], (475.187, 632.214)) > .05:
                return False
            if (previous and math.dist(previous[0], fix.position) <= .15
                    and abs(angle_diff(previous[1], fix.camera)) <= 6.
                    and .15 <= previous[2] - seconds <= 2.5
                    and abs((now - previous[3]) - (previous[2] - seconds)) <= .8
                    and np.count_nonzero(cv2.absdiff(sample, previous[4]).max(axis=2) > 20) >= 8):
                if turned:
                    return True
                initial, target = fix.camera, point
                origin, deadline = fix.position, now + seconds
                error = angle_diff(bearing(fix.position, point), initial)
                if not -32. <= error <= -15. or time.monotonic() - now > .8:
                    return False
                logger.info(f'T24 pl=20015: recheck the sand from a fresh view at {fix.position}')
                ui.joystick.camera_turn(error * .5)
                ui._mg_settle(.7)
                break
            previous = fix.position, fix.camera, seconds, now, sample.copy()
        else:
            return False
    return False
