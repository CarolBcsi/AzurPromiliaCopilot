"""滚地飞犰. Estimate lanes from real barrel placements and use the HUD to pace each turn."""
from __future__ import annotations

import re

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_BOWLING_ROLL
from module.ocr.ocr import DigitCounter, Ocr
from tasks.explore.minigames.data import best_bowling_angles
from tasks.map.resource.resource import angle_diff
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


def play_bowling(ui, spec):
    lanes = bowling_lanes(spec)
    entrances = spec.objects_by_tag('npc')
    if not lanes or len(entrances) != 1 or not spec.target_3star_score:
        return SKIP
    entrance = spec.object_world_pos(entrances[0])
    ui._mg_dismount()
    if not ui._mg_move_to(spec.plane, entrance, threshold=2., allow_fly=False, timeout=15.):
        return FAILED
    heading = lanes[0][0]
    if not ui.camera_set(heading, threshold=8):
        return FAILED
    trigger = ui._mg_trigger_prompt(spec, keywords=('奇波变身', '滚地飞犰'), wait_s=4.)
    if not trigger or trigger == 'overlay':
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
        desired, distance, _ = lanes[turn % len(lanes)]
        delta = angle_diff(desired, heading)
        if abs(delta) >= 2.:
            ui.joystick.camera_turn(delta)
            ui._mg_settle(0.8)
        heading = desired
        state = wait_for_roll(ui, total, 3 - turn, knocked)
        if not state:
            return FAILED
        knocked = state[0]
        if knocked == total:
            break
        hold_ms = min(1650, max(650, round(distance * 95)))
        logger.info(f'T19 pl={spec.id}: {knocked}/{total}, roll {turn + 1}, bearing {heading:.1f}, {hold_ms}ms')
        touch = ui.device.touch
        touch.down(1156, 610).commit().wait(hold_ms).up().commit().send()
        ui._mg_settle(3.0)
        if ui.is_in_main():
            break
    # The game may remove the HUD on the last hit. A gold chest is still necessary.
    for _ in ui.loop(skip_first=False, timeout=12.):
        if ui.is_in_main() and not ui._mg_is_challenge_hud():
            return ui._mg_claim_all_rewards(spec, require_chest=True)
        if ui.appear(POPUP_CONFIRM):
            return FAILED
    return FAILED
