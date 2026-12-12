"""T23 守护稻草人. The scarecrow must survive multiple waves until the timer runs out."""
import math
import re
import time

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.ocr.ocr import Ocr
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _position, _protected
from tasks.explore.minigames.rewards import open_reward
from tasks.map.world.world import DONE, FAILED, SKIP

OCR_GUARD_TIMER = Ocr((548, 12, 716, 50), name='OCR_T23_TIMER')
OCR_GUARD_HP = Ocr((50, 269, 118, 293), name='OCR_T23_HP')


def _active(ui):
    if ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75) or ui.appear(MG_SUBMAP_RESTART, similarity=.78):
        return True
    # PL20351: on yellow wheat the objective header scored .746 and there was no restart
    # row. The timer appears before the objective, so require both live numbers as well.
    if not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.68):
        return False
    timer = OCR_GUARD_TIMER.ocr_single_line(ui.device.image).replace(' ', '')
    if not re.fullmatch(r'(?:00:[0-5]\d|01:[0-2]\d):\d{2}', timer) or timer == '00:00:00':
        return False
    hp = OCR_GUARD_HP.ocr_single_line(ui.device.image).replace(' ', '')
    return bool(re.fullmatch(r'(?:[1-9]\d?|100)%', hp))


def _start(ui, spec, dummy):
    from tasks.explore.minigames.runner import find_safe_interact_row

    ui._mg_dismount()
    if not ui._mg_move_to(spec.plane, dummy, threshold=2., allow_fly=False, timeout=10.):
        return FAILED
    ui._mg_face_nearby(dummy)
    previous = None
    actions = ('修复', '修复稻草人', '守护稻草人', '调查', '坚守之志', '开始挑战')
    for _ in ui.loop(skip_first=False, timeout=6.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        if _protected(ui):
            return SKIP
        here = _position(ui)
        if here is None or math.dist(here, dummy[:2]) > 3.:
            previous = None
            continue
        if _active(ui):
            return 'active'
        row = find_safe_interact_row(ui.device.image, keywords=actions)
        name = row[0] if row and row[0] in actions else None
        if name and previous == name:
            logger.info(f'T23 pl={spec.id}: {name}')
            ui.device.click(row[1])
            return 'triggered'
        previous = name
    return FAILED


def defend_scarecrow(ui, spec):
    dummy = spec.objects_by_tag('dummy')
    chest = spec.objects_by_tag('chest')
    if len(dummy) != 1 or dummy[0].spawner != 6040891 or len(chest) != 1 or chest[0].spawner != 50030:
        return SKIP
    params = spec.parsed_params()
    guard = int(params['GuardTime'])
    interval = int(params['SpawnIntervals'])
    anchor = spec.object_world_pos(dummy[0])
    state = _start(ui, spec, anchor)
    if state in (FAILED, SKIP):
        return state

    start = time.monotonic()
    active = False
    activated_at = None
    missing = 0
    engaged = False
    for _ in ui.loop(skip_first=False, timeout=guard + interval + 24):
        if ui.appear(POPUP_CONFIRM):
            return FAILED
        now = time.monotonic()
        if activated_at is None and now - start > 20:
            return FAILED
        if not ui.is_in_main():
            active = engaged = False
            missing = 0
            if activated_at is None and not ui.handle_guide_card(interval=1):
                ui._mg_try_start_intro_drawer()
            continue
        if _protected(ui):
            return SKIP
        if not _active(ui):
            active = engaged = False
            if activated_at is not None:
                missing += 1
                if missing >= 3:
                    break
            continue
        missing = 0
        if not active:
            active = True
            continue
        if activated_at is None:
            activated_at = now
            logger.info(f'T23 pl={spec.id}: guarding for {guard}s, spawn interval {interval}s')
        # A wave gap is not a win. Only engage visible enemies on a confirmed objective,
        # then read the HUD again. No speculative attack or wandering out of the field.
        if not (ui.is_auto_fighting() or ui.is_combo() or enemy_bars(ui.device.image)):
            engaged = False
            continue
        if not engaged:
            engaged = True
            continue
        here = _position(ui)
        if here is None:
            continue
        if math.dist(here, anchor[:2]) > spec.range:
            return FAILED
        remaining = guard + interval - (now - activated_at)
        if remaining <= 0:
            return FAILED
        result = ui.field_fight(provoke=False, timeout=min(remaining, 2 * interval), shiny_action='abort')
        if result in ('shiny', 'shiny_starlink', 'avoid'):
            return SKIP
        if result not in ('win', 'none', 'timeout'):
            return FAILED
        active = engaged = False
    else:
        return FAILED

    here = _position(ui)
    if here is None or math.dist(here, anchor[:2]) > spec.range or ui.is_field_combat():
        return FAILED
    return DONE if open_reward(ui, spec, 'chest') else FAILED
