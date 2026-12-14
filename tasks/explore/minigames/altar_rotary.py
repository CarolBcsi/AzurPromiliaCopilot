"""Verify the investigation that precedes the ring controls at the underground pillar."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames import altar
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff
from tasks.map.route.navmesh import WATER_TAG


def _floor_path(ui, spec, here, pillar):
    """The same minimap location also has two surfaces at 187 and 193 m."""
    tracked = ui.nav_height_here(here)
    if (tracked is None or not abs(tracked - pillar[2]) < 1.
            or ui.nav_gate_at(spec.plane, here) or not ui.nav_flight_clear_of_gates(spec.plane, here, pillar[:2])):
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    for p in (here, *_samples(here, pillar[:2], .25)):
        layers = [i for i in mesh.candidates(p) if mesh.contains(i, p) and abs(mesh.height(i, p) - pillar[2]) < .75]
        if not layers or any(mesh.tags[i] == WATER_TAG for i in layers):
            return False
    return True


def _outlined_pillar(image):
    """Two tall edges of the highlighted pillar with a blue glyph between them."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    area = image[74:344, 415:993]
    r, g, b = cv2.split(area.astype(np.int16))
    white = area.min(axis=2) > 215
    blue = (b > 155) & (b - r > 64) & (b - g > 44) & (r > 45)
    edges = [x + w / 2 for x, y, w, h, n in cv2.connectedComponentsWithStats(white.astype(np.uint8))[2][1:]
             if h >= 154 and y < 48 and w <= 43 and h <= n <= h * 4]
    if len(edges) != 2 or not 75 <= abs(edges[0] - edges[1]) <= 128:
        return False
    lo, hi = sorted(edges)
    runes = [x + w / 2 for x, y, w, h, n in cv2.connectedComponentsWithStats(blue.astype(np.uint8))[2][1:]
             if lo + 6 < x + w / 2 < hi - 6 and 13 <= w <= 42 and 115 <= h <= 207 and 650 <= n <= 2300]
    return len(runes) == 1


def investigate(ui, child, pillar, before, goals):
    """True for a verified three-row control, None on other boards, False to stop without another tap."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if child.id != 10210 or game_lang() != 'cn' or not ui._has_nav_context():
        return None
    parent = minigame_spec(10201)
    if (before != 0 or child != altar.child_playable_spec(parent, 10210)
            or pillar != (635.49, -154.59, 107.86) or goals != altar.repair_goals(parent)):
        return False
    prior = origin = None
    pressed = False
    for _ in ui.loop(skip_first=False, timeout=Timer(13., count=4)):
        image = ui.device.image
        stamp = time.monotonic()
        if ui.appear(POPUP_CONFIRM):
            return False
        if not ui.is_in_main():
            if not pressed:
                return False
            ui._mg_exit_unresolved = True
            prior = None
            continue
        if not altar._active(ui) or not altar._quiet_entrance(ui):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != child.plane or p is None or fix.camera is None
                or not (fix.similarity >= .75 and fix.inlier >= .5 and .7 <= math.dist(p, pillar[:2]) <= 2.2)
                or not math.isfinite(fix.camera) or (origin is not None and math.dist(p, origin) > .3)
                or not _floor_path(ui, child, p, pillar)):
            return False
        if origin is None:
            origin = p
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 429]
        if sorted(r.ocr_text.strip() for r in rows) == sorted(altar.RINGS):
            # The normal turning loop still rechecks all three controls twice.
            ui._mg_exit_unresolved = False
            return True
        if pressed:
            continue
        if (len(rows) != 1 or rows[0].ocr_text.strip() != '调查' or rows[0].score < .94
                or math.dist(rows[0].center, (809, 364)) > 8. or not _outlined_pillar(image)
                or altar.repair_progress(altar.OCR_ALTAR_ROWS_CN.detect_and_ocr(image), goals) != (0, frozenset())):
            prior = None
            continue
        sample = image[120:540:8, 240:1060:8]
        if (prior and math.dist(prior[0], p) <= .22 and abs(angle_diff(prior[1], fix.camera)) <= 5.
                and math.dist(prior[2], rows[0].center) <= 6. and 0 < stamp - prior[3] <= 2.5
                and np.count_nonzero(cv2.absdiff(sample, prior[4]).max(axis=2) > 20) >= 8
                and time.monotonic() - stamp <= 1.3 and ui.device.image is image):
            logger.info(f'T14 pl=10201: investigating the highlighted rotary pillar at {p}')
            ui.device.click(rows[0].button)
            pressed = True
        prior = p, fix.camera, rows[0].center, stamp, sample.copy()
    if pressed:
        ui._mg_diag(child, 'after_investigation')
    return False
