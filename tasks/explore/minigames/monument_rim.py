"""Verify the first orange switch on the southern approach to PL20388."""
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


def _left_rim(image, pressed):
    """01:17:17: the follower hides the right edge, leaving the full left and front rails."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return False
    rgb = image[386:610, 385:612]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    white = cv2.inRange(hsv, (0, 0, 200), (180, 70, 255))
    orange = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    side, front = np.s_[82:188, 68:128], np.s_[184:210, 99:227]
    if pressed:
        # 00:33:29: the flash retains both orange rails. Wait for the
        # light to turn blue in the very same strips and the top to drop.
        blue = cv2.inRange(hsv, (94, 68, 210), (132, 255, 255))
        if (cv2.countNonZero(orange) > 60 or cv2.countNonZero(white[7:26, 137:219]) > 25
                or not 3200 <= cv2.countNonZero(blue[side]) <= 5700
                or not 1840 <= cv2.countNonZero(blue[front]) <= 3020):
            return False
        r, g, b = np.median(rgb[blue != 0], axis=0)
        return bool(52 <= r <= 103 and 130 <= g <= 181 and b >= 230)
    if (not 160 <= cv2.countNonZero(white[155:223, :45]) <= 260
            or not 85 <= cv2.countNonZero(white[50:75, 65:124]) <= 155
            or not 155 <= cv2.countNonZero(white[7:26, 137:219]) <= 270):
        return False
    # Two distinct components with the slanted rail leaning left,
    # and the thin front edge rising slightly towards the right.
    parts = cv2.connectedComponentsWithStats(orange)[2][1:].tolist()
    large = sorted((x, y, w, h, n) for x, y, w, h, n in parts if n > 350)
    if len(large) != 2:
        return False
    (x, y, w, h, n), (u, v, a, b, count) = large
    if (not (63 <= x <= 73 and 77 <= y <= 87 and 53 <= w <= 65 and 103 <= h <= 116 and 2650 <= n <= 3210)
            or not (94 <= u <= 103 and 182 <= v <= 192 and u+a == 227 and 18 <= b <= 27 and 1600 <= count <= 2090)):
        return False
    top, bottom = (np.nonzero(strip)[1] for strip in (orange[side][:10], orange[side][-10:]))
    left, right = (np.nonzero(strip)[0] for strip in (orange[front][:, :16], orange[front][:, -16:]))
    return bool(min(map(len, (top, bottom, left, right))) >= 130
                and 21 <= np.median(top)-np.median(bottom) <= 35
                and 3 <= np.median(left)-np.median(right) <= 9)


def _left_stance(ui, fix, height):
    from tasks.map.route.navmesh import WATER_TAG

    p = fix.position
    if (not math.dist(p, (896.32, -19.66)) <= .18 or not abs(height - SWITCH[2]) <= .55
            or ui.appear(GET_REWARD) or ui.is_world_dead() or ui.is_field_locked_on() or ui.joystick.is_down
            or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.
            or not ui.nav_flight_clear_of_gates(fix.plane, p, SWITCH[:2])):
        return False
    mesh = getattr(ui.nav_walk(fix.plane), 'mesh', None)
    return (mesh is not None and mesh.tags is not None and mesh.vertex_y is not None
            and any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG
                    and abs(mesh.height(t, p) - height) < .5 for t in mesh.candidates(p)))


def press_first(board, point, *, left_only=False):
    """Single on-site interaction. No press on a re-entry with a missing or already blue rim."""
    from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui = board.ui
    if (board.spec.id != 20388 or game_lang() != 'cn' or point != SWITCH or board.solved
            or board.spec != minigame_spec(20388) or not ui._has_nav_context()
            or board.raised != {SWITCH, (905.338, -17.86, 245.22)}
            or set(board.tablets) != {board.spec.object_world_pos(o) for o in board.spec.objects_by_spawner(6021480)}):
        return False
    if left_only and (not ui.is_in_main() or not board._active() or ui.appear(POPUP_CONFIRM)
                      or ui.is_field_combat() or not _left_rim(ui.device.image, False)):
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
        if left_only and not _left_stance(ui, fix, height):
            return False
        if not (_left_rim(image, pressed) if left_only else _surface(image) is (not pressed)):
            previous = None
            continue
        if not pressed or left_only:
            rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 292 <= r.center[1] <= 435]
            if (len(rows) != 1 or rows[0].ocr_text.strip() != '按压' or rows[0].score < .94
                    or math.dist(rows[0].center, (808, 364)) > 8.
                    or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2)
                    or image is not ui.device.image):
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
