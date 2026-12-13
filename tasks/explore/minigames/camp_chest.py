"""Recheck a 1m camp chest without walking off its ledge."""
import math
import time

import cv2
import numpy as np

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.chest.indicator import chest_indicators
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.map.control.state import MOUNT_AREA
from tasks.map.keywords import WorldInteraction_23
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import DONE, FAILED, SKIP


def _saddle_colour(image):
    """Distinguish a white saddle on yellow scenery from a yellow saddle inside the HUD ring."""
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return None
    x1, y1, x2, y2 = MOUNT_AREA
    r, g, b = cv2.split(image[y1+15:y2-15, x1+15:x2-15].astype(np.int16))
    white = np.count_nonzero((r > 200) & (g > 200) & (b > 200))
    yellow = np.count_nonzero((r > 220) & (g > 180) & (b < 170) & (r - b > 60))
    # PL20307/20313: 243–289 white and 4–26 yellow in the central 30px
    # while walking. The 12 mounted frames had 0–35 white, 234–431 yellow.
    if white >= 200 and yellow <= 50:
        return 'white'
    if yellow >= 180 and white <= 70:
        return 'yellow'
    return None


def prepare_camp_arrival(ui, spec, reward):
    """PL20307: tapping the white saddle at 1.4m took off and carried the player 24.6m away."""
    image = ui.device.image
    if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main()
            or ui.appear(POPUP_CONFIRM) or ui._mg_is_challenge_hud()):
        return FAILED
    if _protected(ui) or _close_plate(image):
        return SKIP
    if ui.is_mounted() and not ui.is_flying():
        colour = _saddle_colour(image)
        if colour is None:
            return FAILED
        if colour == 'white':
            fix = ui.minimap.update(image, rotation=False)
            if (not fix.local or fix.plane != spec.plane or fix.position is None
                    or fix.similarity < .68 or fix.inlier < .42 or math.dist(fix.position, reward[:2]) > 1.8):
                return FAILED
            logger.info('T12 pl=20307: yellow background around the white saddle, keeping off the mount button')
            outcome = face_camp_chest(ui, spec, fix.position, reward, time.monotonic() + 12.)
            return FAILED if outcome is None else outcome
    ui._mg_dismount()
    if ui.is_mounted() or ui.is_flying() or _saddle_colour(ui.device.image) != 'white':
        return FAILED
    return None


def face_camp_chest(ui, spec, start, reward, deadline):
    """Keep the original camp search if no lid is visible. A disc alone cannot certify an open chest."""
    if not ui._has_nav_context() or getattr(ui.device.image, 'shape', ()) != (720, 1280, 3):
        return None
    indicators = chest_indicators(ui)
    if not indicators:
        return None
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    lid = _floor(mesh, reward[:2])
    if lid is None or abs(lid - reward[2]) > 1.:
        return FAILED
    previous = sample = last_turn = None
    turns = 0
    for _ in ui.loop(skip_first=True, timeout=(10., 4)):
        image = ui.device.image
        if (time.monotonic() >= deadline or getattr(image, 'shape', ()) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui._mg_is_challenge_hud() or ui.is_flying()):
            return FAILED
        fix = ui.minimap.update(image, rotation=False)
        if _protected(ui) or _close_plate(image):
            return SKIP
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or fix.similarity < .68 or fix.inlier < .42
                or not .6 <= math.dist(here, reward[:2]) <= 1.8 or math.dist(here, start) > .3):
            return FAILED
        height, tracked = _floor(mesh, here), ui.nav_height_here(here)
        if (height is None or abs(height - lid) > .6 or ui.nav_gate_at(spec.plane, here)
                or (tracked is not None and abs(tracked - height) > 1.25)):
            return FAILED
        # PL20313: up to 979 yellow background pixels behind the white
        # saddle. Permit only a camera drag until the saddle reads on foot.
        mounted = ui.is_mounted()
        if spec.id in (20307, 20313):
            if (ui.nav_riding or ui.mount_dash_ready() or ui.is_fly_up_visible() or ui.mount_satiety() is not None
                    or _saddle_colour(image) != 'white'):
                return FAILED
        elif mounted:
            return FAILED
        if ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo() or enemy_bars(image):
            return FAILED if mounted else 'combat'
        view = image[60:600:8, 150:1100:8]
        if sample is not None:
            if np.count_nonzero(cv2.absdiff(sample, view).max(axis=2) > 20) < 8:
                continue
            indicators = chest_indicators(ui)
        if len(indicators) != 1 or indicators[0].distance != 1 or indicators[0].side:
            return FAILED
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        # If the original row survived its normal taps, do not tap it again.
        if sample is None and rows:
            return FAILED
        sample = view.copy()
        centre = None
        if rows:
            if (mounted or len(rows) != 1 or rows[0].matched_keyword != WorldInteraction_23
                    or rows[0].ocr_text != WorldInteraction_23.cn):
                return FAILED
            centre = rows[0].center
            if not (775 <= centre[0] <= 915 and abs(centre[1] - 364) <= 10):
                return FAILED
        if (previous is None or fix.camera is None or previous[0] is None
                or abs(angle_diff(previous[0], fix.camera)) > 10. or (centre is None) != (previous[1] is None)):
            previous = fix.camera, centre
            continue
        if time.monotonic() >= deadline:
            return FAILED
        if centre is not None:
            if math.dist(centre, previous[1]) > 6.:
                return FAILED
            if ui.interact_until_gone(CHEST_INTERACTIONS, wait=1., taps=1, settle=.6):
                ui.chest_count += 1
                return DONE
            return FAILED
        # A second drag on a delayed cloud frame overshot PL20291 by
        # 42 degrees. Require a measured change before correcting the turn.
        delta = angle_diff(bearing(here, reward), fix.camera)
        if (turns >= 2 or abs(delta) < 18. or (last_turn is not None and abs(angle_diff(last_turn, fix.camera)) < 12.)
                or (indicators[0].point[0] - 640) * delta <= 0):
            continue
        logger.info(f'T12 pl={spec.id}: 1m chest without a row, turning in place from {fix.camera:.0f}°')
        ui.joystick.camera_turn(max(-65., min(65., delta * .6)))
        turns += 1
        last_turn = fix.camera
        previous = None
    return FAILED
