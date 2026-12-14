"""Verify the low distance label on the southeastern approach to PL12062."""
import math
import re
import time

import cv2
import numpy as np

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.explore.minigames.altar_entry import _settled, _stair_view
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff

OCR_ALTAR_LOWER_DISTANCE = Ocr((872, 514, 970, 550), name='OCR_ALTAR_LOWER_DISTANCE')
OCR_ALTAR_STAIR_DISTANCE = Ocr((906, 503, 992, 536), name='OCR_ALTAR_STAIR_DISTANCE')


def lower_marker(image, rows):
    """The distance may be detected without the pin glyph. Require both in the image."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or len(rows) != 2 or game_lang() != 'cn'):
        return None
    action, distance = sorted(rows, key=lambda row: row.center[1])
    if (action.ocr_text.strip() != '开启' or math.dist(action.center, (808, 364)) > 6.
            or not getattr(action, 'score', 0.) >= .96 or not getattr(distance, 'score', 0.) >= .97
            or not re.fullmatch(r'127[1-3]m', distance.ocr_text or '') or not hasattr(distance, 'box')):
        return None
    x, y = distance.center
    left, top, right, bottom = distance.box
    if (not 46 <= right-left <= 58 or not 18 <= bottom-top <= 26
            or math.dist((x, y), ((left+right)/2, (top+bottom)/2)) > 1.):
        return None
    if 915 <= x <= 925 and 530 <= y <= 535:
        reader = OCR_ALTAR_LOWER_DISTANCE
    elif 941 <= x <= 947 and 517 <= y <= 522 and distance.ocr_text == '1273m':
        reader = OCR_ALTAR_STAIR_DISTANCE
    else:
        return None
    # 10:34:08 and 11:45:37. The cyan badge has a pale vertical
    # stem and a separate wide base even over the white skill glyph.
    rgb = image[y-57:y-9, x-24:x+24]
    r, g, b = cv2.split(rgb.astype(np.int16))
    cyan = ((b > 155) & (g-r > 35) & (b-r > 56)).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(cyan)[2][1:].tolist()
    large = [part for part in stats if part[4] > 28]
    if len(large) != 1:
        return None
    u, v, w, h, area = large[0]
    if reader is OCR_ALTAR_STAIR_DISTANCE:
        # 22:16:07–09 the entire badge was visible above 1273m.
        if not (7 <= u <= 13 and 9 <= v <= 13 and 25 <= w <= 32 and 25 <= h <= 31 and 340 <= area <= 410):
            return None
        white_range = 110, 150
    elif 5 <= u <= 12 and 5 <= v <= 10 and 29 <= w <= 38 and 26 <= h <= 38 and 390 <= area <= 730:
        white_range = 130, 300
    else:
        return None
    _, s, value = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV))
    white = ((value > 194) & (s < 55)).astype(np.uint8)
    parts = cv2.connectedComponentsWithStats(white)[2][1:].tolist()
    if (not white_range[0] <= white.sum() <= white_range[1]
            or not any(19 <= x <= 23 and 9 <= y <= 14 and 4 <= w <= 8 and 10 <= h <= 16 and n >= 30
                       for x, y, w, h, n in parts)
            or not any(9 <= x <= 14 and 23 <= y <= 28 and 21 <= w <= 29 and 6 <= h <= 10 and n >= 60
                       for x, y, w, h, n in parts)):
        return None
    if reader.ocr_single_line(image).strip() != distance.ocr_text:
        return None
    return action, distance


def lower_view(ui, fix, pillar, image, rows, stamp):
    """A valid marker alone cannot establish the interaction radius or the correct floor."""
    from tasks.explore.minigames.altar import _active, _quiet_entrance

    spec = minigame_spec(12062)
    if (spec.plane != 100000 or spec.type != 14 or pillar != (-465.56, 414.179, 120.043)
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('main')] != [pillar]
            or not fix.local or fix.plane != spec.plane or not (fix.similarity >= .92 and fix.inlier >= .65)
            or fix.position is None or not 1.3 <= math.dist(fix.position, pillar[:2]) <= 2.2
            or math.dist(fix.position, (-464.39, 413.36)) > .45
            or getattr(fix, 'camera', None) is None or not abs(angle_diff(fix.camera, 318.)) <= 7.):
        return None
    label = lower_marker(image, rows)
    if (not label or image is not ui.device.image or ui.appear(GET_REWARD) or _active(ui)
            or not _quiet_entrance(ui) or ui.is_world_dead() or ui.is_field_locked_on() or ui.is_fly_up_visible()
            or ui.joystick.is_down or _saddle_colour(image) != 'white' or not ui.is_hp_bar()
            or not .98 <= ui.hp_ratio() <= 1. or ui.nav_gate_at(spec.plane, fix.position)):
        return None
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    tracked = ui.nav_height_here(fix.position)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None or tracked is None:
        return None
    y = _floor(mesh, fix.position)
    if (y is None or not abs(y-pillar[2]) <= .55 or not abs(y-tracked) <= .55
            or not ui.nav_flight_clear_of_gates(spec.plane, fix.position, pillar[:2])
            or time.monotonic() - stamp > 1.25 or image is not ui.device.image):
        return None
    action, distance = label
    return action, (stamp, fix.position, fix.camera, distance.center, distance.ocr_text, _stair_view(image))


def same_lower_view(prior, current):
    return (0. < current[0]-prior[0] <= 2. and math.dist(prior[1], current[1]) <= .2
            and abs(angle_diff(prior[2], current[2])) <= 5. and math.dist(prior[3], current[3]) <= 4.
            and prior[4] == current[4] and _settled(prior[5], current[5]))
