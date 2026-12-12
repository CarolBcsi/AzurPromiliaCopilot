"""T24 阻止捣乱的地息灵. Only an exposed mole at a known hole can be a target."""
import math
import re
import time

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_CHALLENGE_CHECK, MG_EXIT, MG_SUBMAP_CHALLENGE_CHECK
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_MOUND, MG_MOLE_QUESTION, MG_MOLE_TIMER
from module.base.button import get_button
from module.ocr.ocr import DigitCounter, Ocr
from tasks.combat.enemy import enemy_bars
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP

OCR_MOLE_GOAL = DigitCounter((153, 247, 219, 272), name='OCR_MOLE_GOAL')
OCR_MOLE_CLOCK = Ocr((564, 36, 717, 75), name='OCR_MOLE_CLOCK')


def mole_targets(image):
    """Localise the moving gold question mark, then verify the earth mound directly below.

    PL12055 has both a live target and a sprouting leafy decoy in the same frame.
    The question mark and the mound scale together with distance from the camera.
    """
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return []
    red, green, blue = cv2.split(image[200:470, 235:1020].astype(np.int16))
    gold = ((red > 170) & (green > 120) & (red - green > 15) & (green - blue > 32) & (red - blue > 63))
    mask = cv2.morphologyEx(gold.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    out = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (12 <= w <= 62 and 10 <= h <= 60 and abs(w - h) <= w * .28 and area >= .12 * w * h):
            continue
        scale = (w + h) / 50.
        cx, cy = x + 235 + w // 2, y + 200 + h // 2
        crop = gray[cy - round(scale * 24):cy + round(scale * 98),
                    cx - round(scale * 72):cx + round(scale * 34)]
        sample = cv2.resize(crop, (106, 122), interpolation=cv2.INTER_LINEAR)
        if not any(cv2.matchTemplate(sample[:50, 46:], t.image_luma, cv2.TM_CCOEFF_NORMED).max() >= .68
                   for t in get_button(MG_MOLE_QUESTION).templates):
            continue
        for template in get_button(MG_MOLE_MOUND).templates:
            match = cv2.matchTemplate(sample[26:], template.image_luma, cv2.TM_CCOEFF_NORMED)
            _, similarity, _, (mx, my) = cv2.minMaxLoc(match)
            if similarity >= .75:
                out.append((round(cx + (mx - 37) * scale), round(cy + (my + 33) * scale), scale))
                break
    return out


def _visible_hole(image, fix, holes):
    """Match the target's screen centre against its world bearing, size and ground layer."""
    matches = []
    for x, y, scale in mole_targets(image):
        for hole in holes:
            dist = math.dist(fix.position, hole[:2])
            angle = angle_diff(bearing(fix.position, hole), fix.camera)
            # PL12055 at 6.3 m and 6.9 m: x=704 and x=415, size 25 px, y=350.
            if not (0.8 <= dist <= 8. and abs(angle) < 38.):
                continue
            projection = 640 + 940 * dist * math.sin(math.radians(angle)) / (dist * math.cos(math.radians(angle)) + 4)
            if abs(x - projection) > 65 or abs(scale - 10.4 / (dist + 4)) > .38:
                continue
            if 280 <= y <= 550:
                matches.append((dist, hole))
    return matches[0] if len(matches) == 1 else None


def _view_hole(fix, holes):
    """Look towards the most nearby holes at once. This never selects a strike target."""
    nearby = []
    for point in holes:
        distance = math.dist(fix.position, point[:2])
        if .8 <= distance <= 8.:
            nearby.append((bearing(fix.position, point), distance, point))
    if not nearby:
        return None

    def rank(candidate):
        direction, distance, _ = candidate
        covered = sum(abs(angle_diff(direction, other[0])) <= 32 for other in nearby)
        return -covered, distance

    return min(nearby, key=rank)[2]


def _clock_sample(image, limit):
    """MM:SS:hundredths, independent of the static centre slash and the 0/10 goal."""
    text = OCR_MOLE_CLOCK.ocr_single_line(image).replace(' ', '').replace('：', ':')
    if not re.fullmatch(r'\d{2}:[0-5]\d:\d{2}', text):
        return None
    minutes, seconds, hundredths = map(int, text.split(':'))
    left = minutes * 60 + seconds + hundredths / 100
    return left if 0 < left <= limit else None


def _protected(ui):
    return ui.field_special_kibo() is not None or bool(ui.field_kibo_plates())


def _at_sign(ui, pos):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42
            and math.dist(fix.position, pos[:2]) <= 2.0)


def _play(ui, spec, holes):
    """The normal world menu disappears while the timed HUD owns the screen."""
    params = spec.parsed_params()
    goal = int(params['tier3'])
    limit = int(params['challengeTime'])
    score = 0
    previous = None
    attempted = False
    confirmed = False
    moves = 0
    turns = 0
    last_pan = None
    next_sample = time.monotonic() + 4.
    clock = None
    end_frames = 0
    for _ in ui.loop(skip_first=False, timeout=limit + 12):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if not (ui.appear(MG_MOLE_GOAL) and ui.appear(MG_MOLE_TIMER)):
            previous = None
            end_frames = end_frames + 1 if ui.is_in_main() and not ui._mg_is_challenge_hud() else 0
            if end_frames >= 2:
                if confirmed and score >= goal:
                    return ui._mg_claim_all_rewards(spec, require_chest=True)
                return FAILED
            continue
        end_frames = 0
        now = time.monotonic()
        if now >= next_sample:
            # The 70–90 s round outlasts the device's 60 s wait limit. Require real
            # countdown progress at wall-clock speed even while waiting for a score.
            next_sample = now + 4.
            left = _clock_sample(ui.device.image, limit)
            if left is not None:
                if clock and left < clock[1] and abs(now + left - sum(clock)) < 1.5:
                    ui.device.stuck_record_clear()
                clock = now, left
        fix = ui.minimap.update(ui.device.image)
        if fix.position is None or fix.similarity < .68 or fix.inlier < .42 or fix.camera is None:
            previous = None
            continue
        if _protected(ui):
            return SKIP
        if ui.is_field_locked_on() or enemy_bars(ui.device.image) or ui.is_mounted() or ui.is_flying():
            return SKIP
        current, _, total = OCR_MOLE_GOAL.ocr_single_line(ui.device.image)
        if total != goal or current < score or current > goal:
            previous = None
            continue
        if current > score:
            if previous == ('score', current):
                logger.info(f'T24 pl={spec.id}: score {score} -> {current}/{goal}')
                ui.device.stuck_record_clear()
                confirmed = confirmed or attempted
                attempted = False
                previous = None
                score = current
            else:
                previous = ('score', current)
            continue
        # Never repeat a strike without an observed score advance. An effect, MISS or
        # disappearing target does not show that the action worked.
        if attempted or score == goal:
            previous = None
            continue
        visible = _visible_hole(ui.device.image, fix, holes)
        if not visible:
            # PL12055 arrived facing the stalls at 289 degrees. The nearest three
            # holes were at 344, 13 and 42 degrees, all outside the visible cone.
            point = _view_hole(fix, holes)
            if not point or turns >= 4 or time.monotonic() - now > .55:
                previous = None
                continue
            direction = bearing(fix.position, point)
            error = angle_diff(direction, fix.camera)
            if abs(error) <= 14:
                previous = None
                continue
            if (not previous or previous[:2] != ('pan', point)
                    or abs(angle_diff(previous[2], fix.camera)) > 7
                    or math.dist(previous[3], fix.position) > .5):
                previous = ('pan', point, fix.camera, fix.position)
                continue
            damping = .5
            if last_pan:
                gain = abs(angle_diff(fix.camera, last_pan[0]) / last_pan[1])
                damping = .8 / max(1.3, min(gain, 3.5))
            drag = error * damping
            logger.info(f'T24 pl={spec.id}: camera {fix.camera:.0f} -> {direction:.0f}, turn {drag:.1f}')
            ui.joystick.camera_turn(drag)
            ui._mg_settle(.7)
            turns += 1
            last_pan = fix.camera, drag
            previous = None
            continue
        dist, point = visible
        if previous != ('hole', point):
            previous = ('hole', point)
            continue
        previous = None
        if time.monotonic() - now > .55:
            continue
        direction = bearing(fix.position, point)
        aligned = fix.rotation is not None and abs(angle_diff(direction, fix.rotation)) < 22.
        if dist > 2.5 or not aligned:
            if moves >= 6:
                continue
            heading = direction - (fix.camera + GotoController.CONE_OFFSET)
            duration = max(.13, min(1.45, (dist - 1.8) / MotionModel.WALK_SPEED))
            logger.info(f'T24 pl={spec.id}: approach verified hole {point[:2]}, {dist:.1f}m')
            walk_pulse(ui.device, heading, round(duration * 1000))
            moves += 1
            turns = 0
            last_pan = None
            continue
        if _protected(ui) or ui.is_field_combat():
            return SKIP
        if time.monotonic() - now > .55:
            continue
        logger.info(f'T24 pl={spec.id}: one normal attack on verified hole {point[:2]} at {dist:.1f}m')
        ui.field_attack(taps=1)
        attempted = True
        moves = 0
    return FAILED


def observe_mole(ui, spec):
    """Only start on a known entry. A world-space yellow patch cannot identify a live target."""
    from tasks.explore.minigames.runner import find_safe_interact_row

    entries = spec.objects_by_spawner(6040761)
    holes = spec.objects_by_spawner(6040770)
    params = spec.parsed_params()
    if (len(entries) != 1 or not holes or not spec.objects_by_spawner(6040760)
            or not all(params.get(key, '').isdigit() for key in ('tier3', 'challengeTime'))):
        return SKIP
    sign = spec.object_world_pos(entries[0])
    ui._mg_dismount()
    if not ui.is_in_main() or ui.is_field_combat() or _protected(ui):
        return SKIP
    if not ui._mg_move_to(spec.plane, sign, threshold=1.65, allow_fly=False, timeout=18.):
        return FAILED
    previous = False
    for _ in ui.loop(skip_first=False, timeout=5.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return FAILED
        if _protected(ui):
            return SKIP
        row = find_safe_interact_row(ui.device.image, keywords=('阅读',))
        valid = bool(row and row[0] == '阅读' and _at_sign(ui, sign))
        if previous and valid:
            ui.device.click(row[1])
            break
        previous = valid
    else:
        return FAILED

    # PL12055: the normal menu and quest list are still visible during the 3-2-1 banner.
    frames = 0
    for _ in ui.loop(skip_first=False, timeout=17.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if _protected(ui):
            return SKIP
        active = (ui.appear(MG_CHALLENGE_CHECK) and ui.appear(MG_EXIT)) or ui.appear(MG_SUBMAP_CHALLENGE_CHECK)
        frames = frames + 1 if active else 0
        if frames == 2:
            logger.info(f'T24 pl={spec.id}: challenge HUD after reading sign, {len(holes)} holes')
            ui._mg_diag(spec, 'mole_hud')
        if frames >= 2 and ui.appear(MG_MOLE_GOAL) and ui.appear(MG_MOLE_TIMER):
            return _play(ui, spec, [spec.object_world_pos(o) for o in holes])
    return FAILED
