"""Recheck the PL20396 investigation prompt during the short turn at the northwest side."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIELD_RETREAT_HP
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP

NORTHWEST = (592.21, 727.44)
WEST = (591.44, 726.75)


def _ground(ui, spec, dummy, here):
    """Verify the approach and the ground beyond the short pulse, without crossing the dummy."""
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    height = ui.nav_height_here(here)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or height is None
            or not abs(height - dummy[2]) <= 1. or ui.nav_gate_at(spec.plane, here)):
        return False
    gap = math.dist(here, dummy[:2])
    if not 1.05 <= gap <= (1.75 if math.dist(here, WEST) <= .15 else 1.6):
        return False
    end = tuple(x + .66 * (y - x) / gap for x, y in zip(here, dummy))
    line = walk.line(here, end)
    if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, here, end):
        return False
    floors = []
    for point in (here, *_samples(here, end, .15)):
        y = _floor(mesh, point)
        if y is None or not abs(y - dummy[2]) <= .55 or ui.nav_gate_at(spec.plane, point):
            return False
        floors.append(y)
    path = mesh.route(here, end, heights=(floors[0], floors[-1]), radius=.2)
    return path.status == 'mesh' and path.points == [end] and not hasattr(path.points[0], 'kind')


def _observe(ui, spec, dummy, image, *, west=False, turned=False):
    from tasks.explore.minigames.scarecrow import _active, _wave_bars, _wheat_pair

    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting()
            or ui.is_combo() or ui.is_field_locked_on(image) or not ui.is_hp_bar() or ui.hp_ratio() <= FIELD_RETREAT_HP
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None
            or enemy_bars(image) or _wave_bars(image) or _wheat_pair(image) or _active(ui)):
        return FAILED
    fix = ui.minimap.update(image, rotation=True)
    here = fix.position
    if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None or fix.rotation is None
            or not all(map(math.isfinite, (*here, fix.rotation, fix.camera)))
            or not fix.similarity >= .68 or not fix.inlier >= .42
            or abs(angle_diff(fix.camera, 353.)) > 12.):
        return FAILED
    if west:
        # 19:58:21: the player coasted west to 1.63 m, facing north.
        # Only accept a short eastward turn on the same dry strip.
        if (math.dist(here, WEST) > (.60 if turned else .15) or not 1.05 <= math.dist(here, dummy[:2]) <= 1.75
                or not (fix.similarity >= .92 and fix.inlier >= .54)
                or abs(angle_diff(bearing(here, dummy), 104.)) > 10.
                or (not turned and abs(angle_diff(fix.rotation, 1.)) > 8.)
                or not .97 <= ui.hp_ratio() <= 1.):
            return FAILED
    elif math.dist(here, NORTHWEST) > .36:
        return FAILED
    return fix if _ground(ui, spec, dummy, here) else FAILED


def face_and_verify(ui, spec, dummy, here):
    """On two empty startup reads, face the post once and inspect the new frames immediately."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if (game_lang() != 'cn' or spec.id != 20396 or spec != minigame_spec(20396)
            or dummy != (593.01, 726.35, 221.057) or here is None
            or not isinstance(ui.device.image, np.ndarray)):
        return None
    west = math.dist(here, WEST) <= .15
    if not west and math.dist(here, NORTHWEST) > .36:
        return None
    if not ui._has_nav_context():
        return FAILED
    # The caller just checked two empty frames. Use the second only
    # as a reference for a fresh empty view, never as a prompt.
    initial = ui.device.image
    anchor = _observe(ui, spec, dummy, initial, west=west)
    if isinstance(anchor, str):
        return anchor
    if _protected(ui) or _close_plate(initial):
        return SKIP
    previous = None, anchor.position, anchor.camera, anchor.rotation, initial[120:540:8, 240:1060:8].copy()
    last_view = time.monotonic()
    turned = False
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=4)):
        started = time.monotonic()
        image = ui.device.image
        fix = _observe(ui, spec, dummy, image, west=west, turned=turned)
        if isinstance(fix, str):
            return fix
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        # Check both plate sizes and the current census after reading
        # position and text on this frame, before any possible input.
        if image is not ui.device.image:
            return FAILED
        if _protected(ui) or _close_plate(image):
            return SKIP
        direction = bearing(fix.position, dummy)
        error = abs(angle_diff(direction, fix.rotation))
        if rows and (len(rows) != 1 or rows[0].ocr_text.strip() != '调查' or not rows[0].score >= .9
                     or math.dist(rows[0].center, (809, 364)) > 8. or error > 12.):
            return FAILED
        # Do not use a result left by a slow OCR call or a changed screenshot.
        if image is not ui.device.image or time.monotonic() - started > .5:
            previous = None
            continue
        sample = image[120:540:8, 240:1060:8]
        row = rows[0] if rows else None
        ready = (previous and 0. < started - last_view <= 1.5
                 and bool(row) == bool(previous[0]) and math.dist(previous[1], fix.position) <= .25
                 and abs(angle_diff(previous[2], fix.camera)) <= 6. and abs(angle_diff(previous[3], fix.rotation)) <= 7.
                 and np.count_nonzero(cv2.absdiff(sample, previous[4]).max(axis=2) > 20) >= 8)
        if ready and row and math.dist(previous[0], row.center) <= 5.:
            # At 08:05:20/21 the next settling frame was already too
            # far to the west. Use only the button on the latest frame.
            if image is not ui.device.image or time.monotonic() - started > .5:
                return FAILED
            ui.device.click(row.button)
            logger.info(f'T23 pl=20396: 调查 at {fix.position} after facing the post')
            return 'triggered'
        if ready and not row and not turned and (90. <= error <= 119. if west else 12. < error <= 35.):
            if image is not ui.device.image or time.monotonic() - started > .5:
                return FAILED
            walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, 95)
            turned, previous = True, None
            continue
        previous = row.center if row else None, fix.position, fix.camera, fix.rotation, sample.copy()
        last_view = started
    return FAILED
