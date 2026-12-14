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
from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS, PUSH, _switch_leg, _WEST_CORNERS
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

SOUTH_STANCE = (118.72, 1221.62)


def _route(board, target):
    """Only known approaches beside a moved tablet with the original switch layout."""
    spec, origin = board.spec, board.ui.minimap.position
    if (game_lang() != 'cn' or spec.id not in (20385, 20386, 20388) or spec != minigame_spec(spec.id)
            or board.solved or origin is None or len(board.tablets) != 2):
        return None
    if spec.id == 20385:
        box = (118.886, 1223.098, 250.53)
        if (target != box or box not in board.tablets or math.dist(origin, (117.24, 1223.39)) > .65
                or not any(p[:2] == (120.871, 1231.876) for p in board.tablets)
                or (121.812, 1222.436, 250.53) not in board.raised):
            return None
        # 06:17:10: a continuous walk overshot the southwest bend
        # by 1.4m. The straight shortcut passes within 1.23m of the box.
        return box, (_WEST_CORNERS[0], (118.89, 1221.5))
    if spec.id == 20388:
        # The old northeast leg crossed the stone at 1.31m and
        # triggered a jump. Leave from its west side towards the south.
        box = (892.802, -9.623, 245.22)
        if (target != (895.854, -18.089, 245.22) or target in board.raised
                or box not in board.tablets):
            return None
        # 21:30:48: the verified push row was slightly farther south.
        # The direct run slid past the switch and lost the press row.
        if (math.dist(origin, (891.49, -9.74)) > .65
                and not (math.dist(origin, (891.39, -10.51)) <= .25
                         and 1.4 <= math.dist(origin, box[:2]) <= 2.1
                         and board.raised == {(905.338, -17.86, 245.22)}
                         and (907.93, -7.359, 245.78) in board.tablets)):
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


def _observation(board, box):
    ui, spec = board.ui, board.spec
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or not board._active()
            or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
            or ui.is_flying() or ui.is_mounted() or enemy_bars(image)):
        return None
    fix = ui.minimap.update(image, rotation=False)
    here = fix.position
    if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
            or not (fix.similarity >= .68 and fix.inlier >= .42 and math.isfinite(fix.camera))
            or not all(map(math.isfinite, here)) or _protected(ui) or _close_plate(image)
            or ui.nav_gate_at(spec.plane, here)):
        return None
    height = ui.nav_height_here(here)
    if height is None or not abs(height - box[2]) <= 1.25:
        return None
    return here, fix.camera, image[120:540:8, 240:1060:8].copy()


def _steady(previous, current):
    return (previous is not None and math.dist(previous[0], current[0]) <= .25
            and abs(angle_diff(previous[1], current[1])) <= 6.
            and np.count_nonzero(cv2.absdiff(current[2], previous[2]).max(axis=2) > 20) >= 8)


def _past_bend(board, corners, here, gap):
    """Use the next straight segment only if it passes through the current waypoint."""
    # 00:34:10: a .90 m gap prompted a short pulse that only moved
    # .08 m. The 4.03 m straight to the next bend passes within .04 m
    # of this waypoint. The full new leg still needs _clear below.
    if (board.spec.id != 20388 or corners[:2] != ((893.6, -12.9), (895., -15.7))
            or not .8 < gap <= 1. or math.dist(here, (893.24, -12.07)) > .18
            or board.raised != {(905.338, -17.86, 245.22)}
            or (907.93, -7.359, 245.78) not in board.tablets):
        return False
    difference = angle_diff(bearing(here, corners[0]), bearing(here, corners[1]))
    return abs(difference) <= 6. and gap * abs(math.sin(math.radians(difference))) <= .1


def approach_corner(board, target):
    """Return True only for a new stationary reading beside the requested object. No interactions."""
    plan = _route(board, target)
    if plan is None:
        return None
    ui = board.ui
    box, corners = plan
    if not ui._has_nav_context():
        return False
    last = ui.minimap.position
    pending = previous = None
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(54., count=3)):
        observed = _observation(board, box)
        if observed is None or math.dist(last, observed[0]) > (.4 if not steps else 2.):
            return False
        if not _steady(previous, observed):
            previous = observed
            continue
        here, camera, _ = observed
        end = corners[0]
        gap = math.dist(here, end)
        if pending is not None and gap > pending - .12:
            return False
        ui.nav_height_track(here)
        # 02:54:44: the step carried past the last bend and already
        # reached the switch stance. Walking back displaced the view.
        if (board.spec.id == 20388 and corners == ((895., -15.7), (895.6, -16.76))
                and math.dist(here, (895.63, -16.36)) <= .20 and math.dist(here, corners[-1]) <= .55
                and 1.55 <= math.dist(here, target[:2]) <= 1.90 and abs(angle_diff(camera, 349.)) <= 5.
                and math.dist(last, (895.76, -14.68)) <= .30
                and board.raised == {(905.338, -17.86, 245.22)} and (907.93, -7.359, 245.78) in board.tablets):
            return (not ui.is_field_locked_on() and not ui.joystick.is_down
                    and ui.is_hp_bar() and .98 <= ui.hp_ratio() <= 1.
                    and _clear(board, last, here, box) and _clear(board, last, corners[-1], box)
                    and _clear(board, here, target[:2], box))
        if gap <= .8 or _past_bend(board, corners, here, gap):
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
        logger.info(f'T13 pl={board.spec.id}: walk from {here} towards {end} around the tablet')
        walk_pulse(ui.device, bearing(here, end) - camera - GotoController.CONE_OFFSET, duration)
        ui._mg_settle(.45)
    return False


def verify_south(board, target):
    """PL20385 first slide. Read the south-side prompt before the next switch, without pressing either."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    if board.spec.id != 20385 or not callable(getattr(board.ui, '_has_nav_context', None)):
        return None
    arrived = approach_corner(board, target)
    if not arrived:
        return arrived
    ui = board.ui
    # 15:08:07: at 91 degrees both 推动 and 按压 were visible.
    # At 310 and 355 degrees only 推动 was in the interaction strip.
    # This side view is for inspection only, never a directional push.
    direction = bearing(target, (119.548, 1226.024))
    turns = 0
    before_turn = None
    tablet = None
    previous = row = None
    for _ in ui.loop(skip_first=False, timeout=Timer(24., count=3)):
        observed = _observation(board, target)
        if observed is None:
            return False
        here, camera, _ = observed
        if (math.dist(here, SOUTH_STANCE) > .65 or not 1.4 <= math.dist(here, target[:2]) <= 2.35
                or any(math.dist(here, p[:2]) <= 2.8 for p in (*board.tablets, *board.raised) if p != target)
                or not _clear(board, here, _WEST_CORNERS[0], target)):
            previous = row = tablet = None
            continue
        steady = _steady(previous, observed)
        previous = observed
        error = angle_diff(direction, camera)
        if abs(error) > 22. and abs(angle_diff(camera, 310.)) > 6.:
            tablet = None
            row = None
            if not steady:
                continue
            if turns == 1 and abs(angle_diff(camera, before_turn)) <= 6.:
                from tasks.explore.minigames.monument_south import clear_marker_turn

                handled = clear_marker_turn(board, target, observed)
                if handled is not None:
                    return handled
            if turns >= 4:
                return False
            before_turn = camera
            ui.joystick.camera_turn(.55 * error)
            ui._mg_settle(.8)
            previous = None
            turns += 1
            continue
        image = ui.device.image
        # A tracked distance (637m, y=523) is well below the action rows.
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 427]
        if len(rows) == 2 and turns and game_lang() == 'cn':
            from tasks.explore.minigames.monument_south import tablet_face

            # At 15 degrees both the pressure switch and push prompt
            # remain visible. Inspect the stone itself from this stance.
            face = tablet_face(board, target, observed, rows)
            if (face and steady and tablet and math.dist(face, tablet) <= 4.
                    and image is ui.device.image):
                logger.info(f'T13 pl=20385: verified tablet face at {face} from {here}')
                return True
            tablet, row = (face if image is ui.device.image else None), None
            continue
        tablet = None
        if (len(rows) != 1 or rows[0].ocr_text.strip() not in PUSH
                or math.dist(rows[0].center, (808, 364)) > 8.
                or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2)):
            row = None
            continue
        if steady and row and math.dist(row, rows[0].center) <= 8.:
            logger.info(f'T13 pl=20385: verified the first slide from the south at {here}')
            return True
        row = rows[0].center
    return False
