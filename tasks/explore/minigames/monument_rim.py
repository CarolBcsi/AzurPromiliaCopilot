"""Verify the first orange switch on the southern approach to PL20388."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff

SWITCH = (895.854, -18.089, 245.22)


def _surface(image):
    """The blue paving under the character already dominates before the switch goes down."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    hsv = cv2.cvtColor(image[458:600, 410:840], cv2.COLOR_RGB2HSV)
    orange = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    blue = cv2.inRange(hsv, (94, 68, 170), (132, 255, 255))
    # Two stretches of the front rim separated by the character and an
    # inclined strip on the left. Exclude the distant panel on the right.
    left = np.s_[12:113, 38:128]
    middle = np.s_[46:98, 52:112]
    bottom = np.s_[107:141, 70:198]
    right = np.s_[87:134, 256:400]
    warm = [cv2.countNonZero(orange[area]) for area in (left, middle, bottom, right)]
    # The blue effect fills the area beside the left rail while the
    # old orange bands are still visible. It cannot authorize either state.
    if cv2.countNonZero(blue[:89, :50]) > 1200 or (warm[0] > 2400 and cv2.countNonZero(blue[:9, :154]) > 550):
        return None
    if (2400 <= warm[0] <= 3950 and 1300 <= warm[1] <= 2050
            and 1100 <= warm[2] <= 2150 and 1200 <= warm[3] <= 2400):
        # Both ends must form the same slim, gently sloping edge.
        centres = []
        for area in (bottom, right):
            ys, xs = np.nonzero(orange[area])
            if np.ptp(xs) < 92 or np.std(ys) > 8.:
                return None
            centres.append(area[0].start + np.median(ys))
        if 2 <= centres[0] - centres[1] <= 22:
            return True
    # 06:01:25: the blue flash starts *before* the orange edge disappears.
    # Count the lowered state only once both arms have changed.
    if (max(warm) < 140 and cv2.countNonZero(blue[left]) >= 1500
            and cv2.countNonZero(blue[right]) >= 2400 and cv2.countNonZero(blue[middle]) <= 950):
        return False
    return None


def press_first(board, point):
    """Single on-site interaction. No press on a re-entry with a missing or already blue rim."""
    from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui = board.ui
    if (board.spec.id != 20388 or game_lang() != 'cn' or point != SWITCH or board.solved
            or board.spec != minigame_spec(20388) or not ui._has_nav_context()
            or board.raised != {SWITCH, (905.338, -17.86, 245.22)}
            or set(board.tablets) != {board.spec.object_world_pos(o) for o in board.spec.objects_by_spawner(6021480)}):
        return False
    pressed = False
    previous = origin = None
    for _ in ui.loop(skip_first=False, timeout=Timer(11., count=4)):
        image = ui.device.image
        if (not ui.is_in_main() or not board._active() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting() or ui.is_flying() or ui.is_mounted()
                or _protected(ui) or _close_plate(image) or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != board.spec.plane or p is None or fix.camera is None
                or not (fix.similarity >= .85 and fix.inlier >= .6 and abs(angle_diff(fix.camera, 350.)) <= 6.)
                or not math.dist(p, (895.84, -19.1)) <= .85 or not .55 <= math.dist(p, point[:2]) <= 2.15
                or ui.nav_gate_at(board.spec.plane, p) or (origin and math.dist(p, origin) > .4)):
            return False
        height = ui.nav_height_here(p)
        if height is None or not abs(height - point[2]) <= 1.:
            return False
        state = _surface(image)
        if state is not (not pressed):
            previous = None
            continue
        if not pressed:
            rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 292 <= r.center[1] <= 435]
            if (len(rows) != 1 or rows[0].ocr_text.strip() != '按压' or rows[0].score < .94
                    or math.dist(rows[0].center, (808, 364)) > 8.
                    or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2)):
                return False
        view = image[120:540:8, 240:1060:8]
        if previous and math.dist(previous[0], p) <= .25 and abs(angle_diff(previous[1], fix.camera)) <= 4.:
            if np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) < 8:
                continue
            if pressed:
                board.raised.remove(point)
                return True
            logger.info(f'T13 pl=20388: confirmed first orange rim from {p}')
            ui.device.click(rows[0].button)
            origin, pressed, previous = p, True, None
            continue
        previous = p, fix.camera, view.copy()
    return False
