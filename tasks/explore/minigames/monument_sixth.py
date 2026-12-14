"""Observe PL20388's sixth slide between the raised switch and the newly moved tablet."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from assets.explore.monument.asset import MG_TABLET_FRONT
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames import monument, monument_corner
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG

STOP = (906.60, -16.17)
TARGET = (904.32, -15.038, 245.22)
OTHER = (909.965, -13.003, 245.22)
SWITCH = (905.338, -17.86, 245.22)


def _rune(image):
    """Blue rune on the right, independently checked in luma and blue-minus-red contrast."""
    template = get_button(MG_TABLET_FRONT).templates[0].image
    if template.shape != (99, 86, 3):
        return None
    stamp = cv2.resize(template, None, fx=.95, fy=.95, interpolation=cv2.INTER_AREA)
    window = image[168:304, 815:970]
    score = cv2.matchTemplate(cv2.cvtColor(window, cv2.COLOR_RGB2GRAY),
                              cv2.cvtColor(stamp, cv2.COLOR_RGB2GRAY), cv2.TM_CCOEFF_NORMED)
    _, quality, _, (x, y) = cv2.minMaxLoc(score)
    h, w = stamp.shape[:2]
    centre = x+815+w//2, y+168+h//2
    if not quality >= .84 or math.dist(centre, (897, 239)) > 8.:
        return None
    tile = window[y:y+h, x:x+w]
    blue = cv2.subtract(tile[:, :, 2], tile[:, :, 0])
    ref = cv2.subtract(stamp[:, :, 2], stamp[:, :, 0])
    if not cv2.matchTemplate(blue, ref, cv2.TM_CCOEFF_NORMED)[0, 0] >= .92:
        return None
    ink = (blue > 78) & (tile[:, :, 2] > 132) & (cv2.subtract(tile[:, :, 2], tile[:, :, 1]) > 45)
    return centre if 605 <= ink.sum() <= 980 else None


def _raised(image):
    """The orange emblem, stem and bottom rail are a single component on the left."""
    tile = image[308:518, 283:648]
    hsv = cv2.cvtColor(tile, cv2.COLOR_RGB2HSV)
    white = cv2.inRange(hsv, (0, 0, 208), (180, 70, 255))
    if not 900 <= cv2.countNonZero(white) <= 1550:
        return False
    warm = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    parts = cv2.connectedComponentsWithStats(warm)[2][1:].tolist()
    large = [p for p in parts if p[4] > 340]
    if len(large) != 1:
        return False
    x, y, w, h, area = large[0]
    if (not 16 <= x <= 30 or not 34 <= y <= 44 or not 282 <= w <= 312
            or not 134 <= h <= 147 or not 5920 <= area <= 7500):
        return False
    r, g, b = np.median(tile[warm != 0], axis=0)
    return bool(r >= 238 and 165 <= g <= 204 and 98 <= b <= 151 and g-b >= 39
                and 1250 <= cv2.countNonZero(warm[34:68, 100:270]) <= 2170
                and 1280 <= cv2.countNonZero(warm[75:160, 169:221]) <= 1650
                and 2080 <= cv2.countNonZero(warm[165:182, 32:288]) <= 2490)


def _on_board(ui, here, camera):
    # 02:30:19: the same pin covers floors at 234.9 and 245.23 m.
    # The other tablet lies behind the camera, out of interaction range.
    if (math.dist(here, STOP) > .14 or abs(angle_diff(camera, 262.)) > 4.
            or not 2.45 < math.dist(here, TARGET[:2]) <= 2.68
            or not 29. <= angle_diff(bearing(here, TARGET), camera) <= 40.
            or not -52. <= angle_diff(bearing(here, SWITCH), camera) <= -38.
            or math.dist(here, OTHER[:2]) < 4.4 or abs(angle_diff(bearing(here, OTHER), camera)) < 120.):
        return False
    height = ui.nav_height_here(here)
    mesh = getattr(ui.nav_walk(101000), 'mesh', None)
    if (height is None or not abs(height - TARGET[2]) <= .55 or mesh is None
            or mesh.tags is None or mesh.vertex_y is None):
        return False
    for stop in (SWITCH[:2], TARGET[:2]):
        if not ui.nav_flight_clear_of_gates(101000, here, stop):
            return False
        for p in (here, *_samples(here, stop, .25)):
            if (ui.nav_gate_at(101000, p)
                    or not any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG
                               and abs(mesh.height(t, p) - height) < .55 for t in mesh.candidates(p))):
                return False
    return True


def verify_sixth(board, step):
    """Read-only. Only the inspection for step eight before step seven can use this proof."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui, spec = board.ui, board.spec
    if (game_lang() != 'cn' or spec != minigame_spec(20388) or step != solve_t13_monument_square(spec)[7]
            or board.solved or set(board.tablets) != {TARGET, OTHER}
            or board.raised != {SWITCH, (895.854, -18.089, 245.22)}
            or ui.minimap.position is None or math.dist(ui.minimap.position, STOP) > .14):
        return None
    if not ui._has_nav_context():
        return False
    prior = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        stamp = time.monotonic()
        observed = monument_corner._observation(board, TARGET)
        if (not observed or ui.is_world_dead() or ui.is_field_locked_on() or ui.appear(GET_REWARD)
                or ui.joystick.is_down or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
            return False
        here, camera, _ = observed
        if not _on_board(ui, here, camera):
            prior = None
            continue
        image = ui.device.image
        face = _rune(image)
        if not face or not _raised(image):
            prior = None
            continue
        rows = sorted(OCR_MG_INTERACT.detect_and_ocr(image), key=lambda row: row.center[1])
        if (len(rows) != 2 or rows[0].ocr_text.strip() not in monument.PRESS
                or rows[1].ocr_text.strip() not in monument.PUSH or not min(r.score for r in rows) >= .96
                or math.dist(rows[0].center, (808, 340)) > 5. or math.dist(rows[1].center, (808, 389)) > 5.
                or parse_progress_pair(monument.OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2)
                or image is not ui.device.image):
            return False
        if time.monotonic() - stamp > 1.25:
            prior = None
            continue
        if (prior and 0. < stamp-prior[0] <= 2.5 and monument_corner._steady(prior[1], observed)
                and math.dist(prior[2], face) <= 4.):
            logger.info(f'T13 pl=20388: verified the sixth slide from {here}, both prompts untouched')
            return True
        prior = stamp, observed, face
    return False
