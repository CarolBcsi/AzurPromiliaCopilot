"""滚地飞犰. Estimate lanes from real barrel placements and use the HUD to pace each turn."""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_BOWLING_ROLL
from module.base.words import variants
from module.ocr.ocr import DigitCounter, Ocr
from tasks.explore.minigames.data import best_bowling_angles
from tasks.map.world.world import FAILED, SKIP

OCR_BARRELS = DigitCounter((125, 121, 185, 146), name='OCR_BARRELS')
OCR_ROLLS = Ocr((125, 148, 185, 174), name='OCR_ROLLS')


def bowling_lanes(spec):
    """The Rebound0 objects are rails. PL12036 has 11 rails and exactly 10 scoring barrels."""
    starts = spec.objects_by_tag('start')
    barrels = [o for o in spec.objects_by_tag('blq') if o.spawner == 6021640]
    if len(starts) != 1 or len(barrels) < (spec.target_3star_score or 1):
        return []
    origin = spec.object_world_pos(starts[0])[:2]
    targets = [spec.object_world_pos(o)[:2] for o in barrels]
    return best_bowling_angles(origin, targets, cone_deg=5., shots=3)


def read_rolls(image, total):
    knocked, _, maximum = OCR_BARRELS.ocr_single_line(image)
    if maximum != total or not 0 <= knocked <= total:
        return None
    # The 3/3 in both captured PL12036 frames reads as 313. Only accept that slash
    # substitution between a valid attempt count and the fixed three-attempt maximum.
    match = re.fullmatch(r'([0-3])[/／1]3', OCR_ROLLS.ocr_single_line(image).replace(' ', ''))
    if match is None:
        return None
    return knocked, int(match[1])


def wait_for_roll(ui, total, remaining, floor=0):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=14.):
        if ui.appear(POPUP_CONFIRM):
            return None
        if not ui.appear(MG_BOWLING_ROLL) or not ui._mg_is_challenge_hud():
            previous = None
            continue
        result = read_rolls(ui.device.image, total)
        if result is not None and result[0] >= floor and result[1] == remaining and result == previous:
            return result
        previous = result
    return None


@lru_cache(maxsize=1)
def _faces():
    """The same green barrel face is smaller and less inclined in the rear rows."""
    path = Path(__file__).resolve().parents[3] / 'assets' / 'explore' / 'MG_BOWLING_BARREL.webp'
    face = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if face is None:
        return ()
    out = []
    for angle in (0, 10):
        matrix = cv2.getRotationMatrix2D((34, 30), angle, 1)
        level = cv2.warpAffine(face, matrix, (68, 60), borderMode=cv2.BORDER_REPLICATE)
        for size in (0.50, 0.60, 0.70, 0.80, 0.90, 1.0, 1.10):
            out.append((size, cv2.resize(level, None, fx=size / 2, fy=size / 2, interpolation=cv2.INTER_AREA)))
    return tuple(out)


def barrel_centres(image):
    """Match the rim and pale emblem, suppressing duplicate scales and the fixed HUD."""
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return []
    gray = cv2.cvtColor(image[250:480, 80:1230], cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    candidates = []
    kernel = np.ones((9, 9), dtype=np.uint8)
    for size, face in _faces():
        scores = cv2.matchTemplate(small, face, cv2.TM_CCOEFF_NORMED)
        peaks = (scores >= 0.71) & (scores == cv2.dilate(scores, kernel))
        for y, x in zip(*np.where(peaks)):
            px, py = 80 + int(x) * 2 + face.shape[1], 250 + int(y) * 2 + face.shape[0]
            r = round(size * 18)
            top = image[py - round(size * 24):py - round(size * 8), px - r:px + r]
            body = image[py:py + round(size * 20), px - r:px + r]
            red, green, blue = body.mean(axis=(0, 1))
            contrast = green - top[:, :, 1].mean()
            if 18 <= contrast <= 76 and green >= 130 and green > red and green >= blue - 35:
                candidates.append((float(scores[y, x]), px, py, size))
    out = []
    for _, x, y, size in sorted(candidates, reverse=True):
        if not any(math.hypot(x - u, y - v) < 38 * size for u, v, _ in out):
            out.append((x, y, size))
    return out


def _rear_view(image):
    # In the overhead replay both the HUD and roll button can be visible. The
    # controllable rear view has the armadillo's orange back below the lane.
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return False
    hud = cv2.cvtColor(image[596:682, 490:790], cv2.COLOR_RGB2HSV)
    warm = cv2.inRange(hud, (0, 60, 155), (23, 255, 255))
    # PL12036 02:35:25: MISS extended 17 px into this strip (610 px total).
    # The orange markings in the rear view form a taller connected region.
    _, _, stats, _ = cv2.connectedComponentsWithStats(warm)
    return any(h >= 20 and area >= 250 for _, _, _, h, area in stats[1:].tolist())


def _visible_lane(image):
    if not _rear_view(image):
        return None
    barrels = barrel_centres(image)
    if not barrels:
        return None
    # Given the same shot count, prefer the closest (largest) barrel. Its
    # projection is less affected by an occluded rear row or a partial rail.
    def priority(item):
        x, _, size = item
        aligned = sum(abs(x - other[0]) <= 66 for other in barrels)
        return aligned, size, -abs(x - 640)

    return max(barrels, key=priority)


def _lane_angle(x, size):
    """Approximate the barrel bearing from the player, allowing for the camera behind it."""
    # PL12036: fitting the two rear views with the same four-barrel column
    # gives 616–662 px focal length and 2.6–3.7 m camera setback. A full-size
    # face was the front barrel at 8.2 m. Always measure again after a pan.
    observed = math.atan2(x - 640., 640.)
    distance = max(6., 11.2 / size - 3.)
    return math.degrees(observed + math.asin(3. * math.sin(observed) / distance))


def aim_roll(ui, total, remaining, floor):
    """Two consistent, current views of a launchable lane are required after every pan."""
    previous = None
    turns = 0
    sweeps = 0
    correction = None
    for _ in ui.loop(skip_first=False, timeout=35.0):
        if ui.appear(POPUP_CONFIRM) or ui.is_in_main():
            return None
        if not ui.appear(MG_BOWLING_ROLL) or not ui._mg_is_challenge_hud():
            previous = None
            continue
        image = ui.device.image
        if not _rear_view(image):
            previous = None
            continue
        state = read_rolls(image, total)
        if state is None or state[1] != remaining or state[0] < floor:
            previous = None
            continue
        lane = _visible_lane(image)
        if previous and state == previous[0] and state[0] == total:
            return total, None, None
        if lane is None:
            # PL12036: the camera can reset to a cliff or a tree after
            # transforming. A sweep can only request another view, never a roll.
            stable = previous and state == previous[0] and previous[1] is None
            previous = state, None
            if not stable:
                continue
            if sweeps >= 6:
                return None
            logger.info(f'T19: no barrels in rear view, scanning right (pass {sweeps + 1})')
            ui.joystick.camera_turn(35.)
            ui._mg_settle(.65)
            sweeps += 1
            previous = correction = None
            continue
        x, y, size = lane
        stable = (previous and state == previous[0] and previous[1] is not None
                  and math.dist(previous[1], (x, y)) <= 12)
        previous = state, (x, y)
        if not stable:
            continue
        if abs(x - 640) <= 28:
            return state[0], x, size
        if turns >= 5:
            return None
        angle = _lane_angle(x, size)
        gain = 1.
        if correction:
            old_angle, old_y, old_size, requested = correction
            observed = (old_angle - angle) / requested
            # A newly selected row is not a measurement of camera sensitivity.
            if abs(y - old_y) <= 45 and abs(size - old_size) <= .25 and .45 <= observed <= 2.8:
                gain = observed
        delta = math.copysign(min(32., max(1.5, abs(angle) * .68 / gain)), angle)
        correction = angle, y, size, delta
        logger.info(f'T19: barrel at ({x}, {y}), correcting camera by {delta:.1f} degrees')
        ui.joystick.camera_turn(delta)
        ui._mg_settle(0.65)
        previous = None
        turns += 1
    return None


def _gold_marker(ui, spec):
    """Only on a fresh local fix, project an unambiguous in-view marker onto the gold slot."""
    from tasks.chest.indicator import chest_indicators, indicator_position

    gold = spec.objects_by_tag('chest_2')
    if len(gold) != 1 or gold[0].spawner != 50030:
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.camera is None or fix.similarity < 0.68 or fix.inlier < 0.42
            or not fix.local):
        return False
    pos = spec.object_world_pos(gold[0])[:2]
    others = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('chest_0', 'chest_1')]
    for indicator in chest_indicators(ui):
        if indicator.side:
            continue
        target = indicator_position(indicator, fix.position, fix.camera)
        if target and math.dist(target, pos) <= 0.85 and all(math.dist(target, p) > 1.4 for p in others):
            return True
    return False


def finish_bowling(ui, spec, total, knocked):
    """A low score, an unknown score or the return to the world alone cannot award gold."""
    previous = None
    markers = 0
    for _ in ui.loop(skip_first=False, timeout=14.):
        if ui.appear(POPUP_CONFIRM):
            return FAILED
        if ui._mg_is_challenge_hud():
            count, _, maximum = OCR_BARRELS.ocr_single_line(ui.device.image)
            if maximum == total and knocked <= count <= total and previous == count:
                knocked = count
            previous = count if maximum == total else None
            markers = 0
            continue
        previous = None
        if not ui.is_in_main():
            markers = 0
            continue
        if knocked >= spec.target_3star_score:
            return ui._mg_claim_all_rewards(spec, require_chest=True)
        markers = markers + 1 if _gold_marker(ui, spec) else 0
        if markers >= 2:
            return ui._mg_claim_all_rewards(spec, require_chest=True)
        if not markers:
            return FAILED
    return FAILED


def _launch_side(spec, entrance):
    """Approach the sign from inside the launch area, clear of the untransformed armadillo."""
    starts = spec.objects_by_tag('start')
    if len(starts) != 1:
        return None
    start = spec.object_world_pos(starts[0])
    distance = math.dist(start[:2], entrance[:2])
    if distance < 1. or abs(start[2] - entrance[2]) > 1.5:
        return None
    pose = tuple(a + (b - a) * .85 / distance for a, b in zip(entrance, start))
    if any(math.dist(pose[:2], spec.object_world_pos(o)[:2]) < 1. for o in spec.objects_by_tag('qb')):
        return None
    return pose


def _enter(ui, spec, entrance, heading):
    # PL20009: 1.0 m behind the sign gave no prompt. PL12036 showed the
    # transformation on the launch side at 0.43 and 0.71 m, not behind it at 0.84 m.
    for goal, radius in ((entrance, .62), (_launch_side(spec, entrance), .40)):
        if goal is None or not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            return False
        arrived = ui._mg_move_to(spec.plane, goal, threshold=radius, speed='walk', allow_fly=False, timeout=12.)
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            return False
        if not arrived:
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if (fix.position is None or not fix.local or fix.similarity < .68 or fix.inlier < .42
                    or math.dist(fix.position, entrance[:2]) > 2.5):
                continue
        if goal != entrance:
            ui._mg_face_nearby(entrance)
        # A camera turn is only an initial guess. The game selects another
        # heading during transformation, so the roll needs its own visual check.
        ui.camera_set(heading, threshold=8)
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            return False
        triggers = ('奇波变身', '滚地飞犰')
        trigger = ui._mg_trigger_prompt(spec, keywords=triggers, wait_s=3.)
        if trigger is None:
            continue
        return any(trigger in variants(word) for word in triggers)
    return False


def play_bowling(ui, spec):
    lanes = bowling_lanes(spec)
    entrances = spec.objects_by_tag('npc')
    if not lanes or len(entrances) != 1 or not spec.target_3star_score:
        return SKIP
    entrance = spec.object_world_pos(entrances[0])
    ui._mg_dismount()
    if not _enter(ui, spec, entrance, lanes[0][0]):
        return FAILED
    ui._mg_settle(1.5)
    ui._mg_dismiss_intro()
    total = len(spec.objects_by_tag('blq'))
    if wait_for_roll(ui, total, 3) != (0, 3):
        return FAILED
    # Both counters and the launch control are visible during the opening countdown.
    ui._mg_settle(3.2)
    knocked = 0
    for turn in range(3):
        aim = aim_roll(ui, total, 3 - turn, knocked)
        if aim is None:
            logger.warning(f'T19 pl={spec.id}: no stable aligned lane for roll {turn + 1}')
            if ui.is_in_main():
                return finish_bowling(ui, spec, total, knocked)
            return FAILED
        knocked, x, _ = aim
        if knocked == total:
            break
        distance = lanes[turn % len(lanes)][1]
        hold_ms = min(1650, max(650, round(distance * 95)))
        logger.info(f'T19 pl={spec.id}: {knocked}/{total}, roll {turn + 1}, barrel x={x}, {hold_ms}ms')
        touch = ui.device.touch
        touch.down(1156, 610).commit().wait(hold_ms).up().commit().send()
        if turn < 2:
            # The reset camera can point at the wall after the roll, then move
            # through an overhead replay. Reacquire from the active view only.
            ui._mg_settle(3.0)
    return finish_bowling(ui, spec, total, knocked)
