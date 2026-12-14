"""Recheck the orange fork at the bottom of PL20388's third switch view."""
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
from tasks.map.route.navmesh import WATER_TAG

_SWITCH = (895.854, -18.089, 245.22)
_STAND = (896.52, -17.10)
_NORTH_STAND = (895.65, -16.42)


def _fork(image):
    """The stem and both branches must form one luminous surface, without the blue flash."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    # 16:28:59: the companion and shoulder cover the right half of
    # the switch. Ignore that half, the player and the skill buttons.
    rgb = image[574:650, 335:558]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    if cv2.countNonZero(cv2.inRange(hsv, (94, 68, 170), (132, 255, 255))) > 120:
        return None
    orange = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(orange)
    large = np.flatnonzero(stats[1:, 4] > 420) + 1
    if len(large) != 1:
        return None
    idx = large[0]
    x, y, w, h, area = stats[idx].tolist()
    if (not 15 <= x <= 51 or not 1 <= y <= 16 or not 136 <= w <= 178
            or not 60 <= h <= 75 or y+h != 76 or not 1540 <= area <= 2310):
        return None
    pixels = labels == idx
    r, g, b = np.median(rgb[pixels], axis=0)
    if not (r >= 242 and 177 <= g <= 215 and 130 <= b <= 174 and g-b >= 29):
        return None
    # Normalise the 155x67 profile. A slanted stem slopes left
    # into the junction. Farther down the two arcs spread apart.
    mask = cv2.resize(pixels[y:y+h, x:x+w].astype(np.uint8), (155, 67), interpolation=cv2.INTER_NEAREST)
    stem = mask[:36]
    top, neck = (np.nonzero(section)[1] for section in (stem[:9], stem[-9:]))
    if (not 590 <= stem.sum() <= 860 or np.count_nonzero(stem.sum(axis=1) >= 12) < 33
            or not len(top) or not len(neck) or not 87 <= np.median(top) <= 107
            or not 74 <= np.median(neck) <= 96 or not 4 <= np.median(top)-np.median(neck) <= 18):
        return None
    outer = mask[54:64]
    if (outer[:, :40].sum() < 83 or outer[:, 125:].sum() < 83 or outer[:, 46:112].sum() > 25
            or mask[42:49, 40:74].sum() < 63 or mask[42:49, 99:131].sum() < 63
            or mask[:32, :58].sum() > 16 or mask[:32, 118:].sum() > 16):
        return None
    return x + 335, y + 574, w


def verify_west_lift(board, point, pressed_image=None):
    """Observe only after the existing blue check, verified first push and one press."""
    from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS
    from tasks.explore.minigames.monument_centre import blue_centre, centre_stop, lifted_centre
    from tasks.explore.minigames.monument_lift import lifted_tile, lowered_tile, same_lift
    from tasks.explore.minigames.monument_medallion import blue_frame, lifted, lowered, raised_frame
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui, spec = board.ui, board.spec
    if (spec.id != 20388 or spec.plane != 101000 or spec.type != 13 or game_lang() != 'cn'
            or spec != minigame_spec(20388) or not ui._has_nav_context() or point != _SWITCH or board.solved
            or board.raised != {(905.338, -17.86, 245.22)}
            or set(board.tablets) != {(892.802, -9.623, 245.22), (907.93, -7.359, 245.78)}):
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    tile = lowered_tile(pressed_image)
    centre = blue_centre(pressed_image)
    emblem = lowered(pressed_image)
    frame = blue_frame(pressed_image)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        image = ui.device.image
        if (not ui.is_in_main() or not board._active() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting() or ui.is_flying() or ui.is_mounted()
                or _protected(ui) or _close_plate(image) or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        # 19:25:10: standing farther north puts the raised rim below the
        # ordinary colour window, with the blue paving still in that window.
        if p is None:
            return False
        north = (tile is not None or frame is not None) and math.dist(p, _NORTH_STAND) <= .28
        frontal = north and frame is not None and tile is None
        close = centre is not None and math.dist(p, (895.62, -17.93)) <= .15
        middle = emblem is not None and math.dist(p, (895.70, -17.04)) <= .13
        if not north and not close and not middle and not math.dist(p, _STAND) <= .43:
            return False
        near, far, heading = (1.45, 1.94, 321.5) if north else (.8, 1.65, 330.)
        if close or middle or frontal:
            if not centre_stop(ui, fix, mesh):
                return False
            if frontal:
                heading = 349.5
            else:
                near, far, heading = (.93, 1.20, 349.5) if middle else (.17, .42, 351.)
        if (not fix.local or fix.plane != spec.plane or fix.camera is None
                or not (fix.similarity >= .88 and fix.inlier >= .60 and abs(angle_diff(fix.camera, heading)) <= 6.)
                or not near <= math.dist(p, point[:2]) <= far
                or ui.nav_gate_at(spec.plane, p) or ui.nav_gate_at(spec.plane, point[:2])
                or not ui.nav_flight_clear_of_gates(spec.plane, p, point[:2])):
            return False
        # A second floor lies 11 m below the board under the same pin.
        height = ui.nav_height_here(p)
        if (height is None or not abs(height - point[2]) <= .9
                or not any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG
                           and abs(mesh.height(t, p) - point[2]) <= .5 for t in mesh.candidates(p))):
            return False
        if frontal:
            shape, mask = raised_frame(image, frame) or (None, None)
        elif middle:
            shape, mask = lifted(image, emblem) or (None, None)
        elif close:
            shape, mask = lifted_centre(image, centre) or (None, None)
        elif north:
            shape, mask = lifted_tile(image, tile) or (None, None)
        else:
            shape, mask = _fork(image), None
        if shape is None or (not (north or middle) and board._pillar_state(point) is False):
            previous = None
            continue
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 292 <= r.center[1] <= 435]
        if (len(rows) != 1 or rows[0].ocr_text.strip() != '按压' or not rows[0].score >= .94
                or not math.dist(rows[0].center, (808, 364)) <= 8.
                or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2)
                or ui.device.image is not image):
            return False
        # A re-encoded copy of the same view changed nine individual
        # samples by >20, but none of the averaged blocks changed by 10.
        sample = cv2.resize(image[120:550, 240:1060], (103, 54), interpolation=cv2.INTER_AREA)
        if (previous and math.dist(previous[0], p) <= .20
                and abs(angle_diff(previous[1], fix.camera)) <= (6. if north and not frontal else 3.)
                and math.dist(previous[2], shape) <= 7. and math.dist(previous[3], rows[0].center) <= 5.):
            changes = np.count_nonzero(cv2.absdiff(sample, previous[4]).max(axis=2) > 10)
            if changes >= 10 and (not (north or close or middle) or same_lift(previous[5], mask, changes)):
                logger.info(f'T13 pl=20388: confirmed the raised west switch at {p} from the lower orange rim')
                return True
        previous = p, fix.camera, shape, rows[0].center, sample, mask
    return False
