"""T02 finish: back to the world after the last pickup, the finish chests, and the same chests on a later visit.

PL12081, 2026-12-15 09:12:24: 13/14 at 42.7 s, then the HUD and clock went on the last pickup. An
exploration level-up banner and the achievement toast 「星旅·新芽山谷」 covered the world for a few
seconds while three chests stood 8-9 m away; the run was logged as failed and left them. PL10053,
09:07:59: the last pickup at 42.8 s, over the 30 s gold time, opened the CHALLENGE CLEARED screen
with 结算退出 / 重新挑战 instead.
"""
import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.race_result.asset import MG_RACE_CLEARED, MG_RACE_RESULT_EXIT
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED


def wait_finish(ui, spec):
    """
    Wait for the world after the last pickup. Overlays without a button (level-up banner, achievement
    toast) are waited out; the CLEARED screen is left by its exit button once seen on two frames.

    Returns:
        bool: If back on the world HUD without the race HUD
    """
    from tasks.explore.minigames.race import _active

    world = cleared = 0
    clicked = Timer(3.)
    for _ in ui.loop(skip_first=False, timeout=Timer(20., count=10)):
        if ui.appear(POPUP_CONFIRM):
            return False
        if ui.is_in_main():
            cleared = 0
            if _active(ui):
                world = 0
                continue
            world += 1
            if world >= 2:
                return True
            continue
        world = 0
        if ui.appear(MG_RACE_CLEARED) and ui.appear(MG_RACE_RESULT_EXIT):
            cleared += 1
            if cleared >= 2 and (not clicked.started() or clicked.reached()):
                logger.info(f'T02 pl={spec.id}: challenge cleared below three stars, leaving the result')
                ui.device.click(MG_RACE_RESULT_EXIT)
                clicked.reset()
            continue
        cleared = 0
    logger.warning(f'T02 pl={spec.id}: no world after the finish')
    return False


def _entry(ui, spec, create=False):
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        return None, None
    key = spec.to_route_target().key
    if create:
        return record, record.entries.setdefault(key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
    return record, record.entries.get(key)


def remember_finish(ui, spec, gold):
    """Every seed counted: the finish chests stand until opened, a later visit can claim them without a race."""
    mark_finish(ui, spec, 'gold' if gold else 'cleared')


def forget_finish(ui, spec):
    record, entry = _entry(ui, spec)
    if entry is None or 'race' not in entry.get('rewards', {}):
        return
    del entry['rewards']['race']
    record.save()


def pending_finish(ui, spec):
    """
    Returns:
        str | None: 'gold' or 'cleared' while a finished race still has its chests to claim
    """
    _, entry = _entry(ui, spec)
    if entry is None or entry.get('status') == DONE:
        return None
    state = entry.get('rewards', {}).get('race')
    return state if state in ('gold', 'cleared') else None


def claim_finish(ui, spec, gold):
    """
    Open the finish chests. Three stars only with the gold time or a verified gold drop.

    Returns:
        str: DONE, or FAILED below three stars or without a chest opened
    """
    before = ui.chest_count
    ui._mg_race_gold = None
    result = ui._mg_claim_all_rewards(spec, require_chest=True)
    verified_gold = ui._mg_race_gold == spec.id
    ui._mg_race_gold = None
    if ui.chest_count > before:
        # Opened chests do not come back. A lower tier can still be raced again for gold.
        forget_finish(ui, spec)
    return result if gold or verified_gold else FAILED


def resume_finish(ui, spec, pending):
    """
    A finished race whose chests were left: go to the gold chest and claim, no new race.

    Args:
        pending (str): 'gold' or 'cleared' from the route record, or 'sign' when the sign offered no race

    Returns:
        str: DONE or FAILED
    """
    gold_chest = spec.objects_by_tag('chest_2')
    if len(gold_chest) != 1:
        forget_finish(ui, spec)
        return FAILED
    position = spec.object_world_pos(gold_chest[0])
    logger.info(f'T02 pl={spec.id}: race finished earlier ({pending}), claiming the finish chests at {position}')
    ui._mg_dismount()
    if not ui._mg_move_to(spec.plane, position, threshold=6., allow_fly=not spec.forbid_fly, timeout=60.):
        return FAILED
    before = ui.chest_count
    # Without a remembered time the chests decide: only the gold chest or all three count
    result = claim_finish(ui, spec, gold=pending != 'cleared')
    if ui.chest_count == before:
        logger.info(f'T02 pl={spec.id}: no finish chest left to open')
        if pending != 'sign':
            forget_finish(ui, spec)
            return result
        # Do not fly to this finish again for an empty sign, race when the sign offers it
        mark_finish(ui, spec, 'checked')
        if _no_chest_in_view(ui):
            # PL10048 13:47-13:48: no race at the sign and an empty finish, its three chests opened
            # on earlier visits (12-14 01:18, wave 8). Nothing is left to play or claim here.
            logger.info(f'T02 pl={spec.id}: race completed and claimed earlier')
            return DONE
    return result


def _no_chest_in_view(ui):
    """No chest indicator within 15 m, on two frames of the world HUD."""
    from tasks.chest.indicator import chest_indicators

    clear = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(3., count=3)):
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            return False
        if any(not indicator.distance or indicator.distance <= 15 for indicator in chest_indicators(ui)):
            return False
        clear += 1
        if clear >= 2:
            return True
    return False


def inert_sign(ui, spec, course):
    """
    PL12081, 2026-12-15 10:04: back at the sign after a won race whose chests stood at the finish,
    the sign offered no 坐骑挑战 on two tries, from 1.4 m. Its finish is worth one look per record.

    Returns:
        bool: Standing at the sign on the world HUD, no race running, finish not checked before
    """
    from tasks.explore.minigames.race import _active

    if getattr(ui, '_mg_race_sign', 'unknown') is not None:
        # A sign that offered the race, a drawer or an overlay is not an empty sign
        return False
    _, entry = _entry(ui, spec)
    if entry is not None and entry.get('rewards', {}).get('race') == 'checked':
        return False
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or _active(ui):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (fix.position is not None and fix.local and fix.similarity >= .68 and fix.inlier >= .42
            and math.dist(fix.position, course.entrance[:2]) <= 3.)


def mark_finish(ui, spec, state):
    record, entry = _entry(ui, spec, create=True)
    if entry is None or entry.get('status') == DONE:
        return
    entry.setdefault('rewards', {})['race'] = state
    record.save()
