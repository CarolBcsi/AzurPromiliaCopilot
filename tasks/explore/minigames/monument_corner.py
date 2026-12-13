"""Leave the side of a moved tablet without jumping across its centre."""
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
from tasks.explore.minigames.monument import _switch_leg
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing


def _route(board, target):
    """Only for the first return to the lowered switch or the second slide inspection."""
    spec, origin = board.spec, board.ui.minimap.position
    if (game_lang() != 'cn' or spec.id not in (20386, 20388) or spec != minigame_spec(spec.id)
            or board.solved or origin is None or len(board.tablets) != 2):
        return None
    if spec.id == 20388:
        # The old northeast leg crossed the stone at 1.31m and
        # triggered a jump. Leave from its west side towards the south.
        box = (892.802, -9.623, 245.22)
        if (target != (895.854, -18.089, 245.22) or target in board.raised
                or box not in board.tablets or math.dist(origin, (891.49, -9.74)) > .65):
            return None
        return box, ((891.2, -11.6), (893.6, -12.9), (895., -15.7), (895.6, -16.76))
    box = (748.415, -147.263, 237.056)
    if (target != box or box not in board.tablets or math.dist(origin, (749.69, -147.12)) > .65
            or not any(p[:2] == (751.527, -155.708) for p in board.tablets)):
        return None
    # This is an inspection only. The actual fourth push needs a fresh
    # stance after the other tablet moves on the third push.
    return box, ((750.4, -149.3), (748.05, -149.62), (746.6, -149.1), (746.773, -147.868))


def _clear(board, here, end, box):
    ui, spec = board.ui, board.spec
    gap = math.dist(here, box[:2])
    blockers = [*board.tablets, *board.raised]
    if gap < 1.4:
        # The prompt can leave the character inside the usual margin.
        # Only allow a strictly outward step along the same surface.
        if (gap < 1.2 or math.dist(end, box[:2]) < 2.
                or sum((x - c) * (y - x) for x, y, c in zip(here, end, box)) <= 0.):
            return False
        blockers.remove(box)
    return (not ui.nav_gate_at(spec.plane, end)
            and _switch_leg(ui, spec, here, end, box[2], blockers))


def approach_corner(board, target):
    """Return True only for a new stationary reading beside the requested object. No interactions."""
    plan = _route(board, target)
    if plan is None:
        return None
    ui, spec = board.ui, board.spec
    box, corners = plan
    if not ui._has_nav_context():
        return False
    last = ui.minimap.position
    pending = previous = None
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(54., count=3)):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or not board._active()
                or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
                or ui.is_flying() or ui.is_mounted() or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
                or not (fix.similarity >= .68 and fix.inlier >= .42 and math.isfinite(fix.camera))
                or _protected(ui) or _close_plate(image) or ui.nav_gate_at(spec.plane, here)
                or math.dist(last, here) > (.4 if not steps else 2.)):
            return False
        height = ui.nav_height_here(here)
        if height is None or not abs(height - box[2]) <= 1.25:
            return False
        view = image[120:540:8, 240:1060:8]
        if (not previous or math.dist(previous[0], here) > .25 or abs(angle_diff(previous[1], fix.camera)) > 6.
                or np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) < 8):
            previous = here, fix.camera, view.copy()
            continue
        end = corners[0]
        gap = math.dist(here, end)
        if pending is not None and gap > pending - .12:
            return False
        ui.nav_height_track(here)
        if gap <= .8:
            corners = corners[1:]
            if not corners:
                return 1. <= math.dist(here, target[:2]) <= 2.35
            end = corners[0]
            gap = math.dist(here, end)
        if steps >= 14 or not _clear(board, here, end, box):
            return False
        steps += 1
        last, pending, previous = here, gap, None
        duration = min(900, max(180, round(1000 * (gap - .28) / MotionModel.WALK_SPEED)))
        logger.info(f'T13 pl={spec.id}: walk from {here} towards {end} around the tablet')
        walk_pulse(ui.device, bearing(here, end) - fix.camera - GotoController.CONE_OFFSET, duration)
        ui._mg_settle(.45)
    return False
