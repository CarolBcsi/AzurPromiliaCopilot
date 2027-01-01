"""
The tower of an earlier round. It stands for good, and the sign offers nothing but to take it down: without that the
challenge cannot be played again, whoever built it (10219 and 10224 on every visit from 12-15 to 12-25).

12-13 03:27 PL10220: a tap on 拆除祖赞卡之梯 took the tower down at once, with no dialog, and the pedestal offered
搭建祖赞卡之梯 again. The ticks of the rewards stay. It goes when the tent over the sign has no tick (three stars are
not won) and none of its chests stands closed.
"""
import math
import os

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.words import variants
from tasks.explore.minigames.race_finish import TIERS, closed_chests
from tasks.explore.minigames.rewards import collect_result
from tasks.explore.minigames.totem import standing_tower
from tasks.map.route.record import RouteRecord

DEMOLISH = '拆除祖赞卡之梯'
BUILD = '搭建祖赞卡之梯'
# 拆除 has shown no dialog. Only a dialog with exactly one of these titles, or its JP text, may be confirmed.
DEMOLISH_TITLES = ('拆除祖赞卡之梯',)
# Looks without any row, about .35 s apart, after which the tower is taken for gone
GONE_LOOKS = 14


def _entry(ui, spec):
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        return None, None
    return record, record.entries.get(spec.to_route_target().key)


def _stack_file(record):
    """config/<name>.totem_stack.json beside the route record. A done route entry drops its rewards."""
    from module.config.config_file import ConfigFile

    folder = os.path.dirname(record.file.file)
    return ConfigFile(record.file.config_name, 'totem_stack', folder=folder)


def remember_stack(ui, spec, score, opened=0):
    """Keep the best stacked score, and that the round's own chests were opened"""
    record, _ = _entry(ui, spec)
    if record is None:
        return
    file = _stack_file(record)
    data = file.load()
    best = data.setdefault('best', {})
    best[str(spec.id)] = max(score, int(best.get(str(spec.id), 0)))
    # A new round leaves a new tower and new chests
    data['chests_checked'] = sorted({*data.get('chests_checked', [])} - {spec.id} | ({spec.id} if opened else set()))
    file.save(data)


def known_offset(ui, spec):
    """
    Returns:
        float: Seconds the throws of the last round on this device were off the fitted time (LeadSearch), of this board
            or else of the last one played, 0 if none is known
    """
    record, _ = _entry(ui, spec)
    offsets = _stack_file(record).load().get('offset', {}) if record is not None else {}
    return float(offsets.get(str(spec.id), offsets.get('last', 0.)))


def remember_offset(ui, spec, offset):
    record, _ = _entry(ui, spec)
    if record is None or offset is None:
        return
    file = _stack_file(record)
    data = file.load()
    data.setdefault('offset', {}).update({str(spec.id): round(offset, 2), 'last': round(offset, 2)})
    file.save(data)


def chests_checked(ui, spec):
    """The chests beside this standing tower were already walked to and claimed once."""
    record, _ = _entry(ui, spec)
    return record is not None and spec.id in _stack_file(record).load().get('chests_checked', [])


def mark_chests_checked(ui, spec):
    record, _ = _entry(ui, spec)
    if record is None:
        return
    file = _stack_file(record)
    data = file.load()
    data['chests_checked'] = sorted({*data.get('chests_checked', []), spec.id})
    file.save(data)


def three_stars(ui, spec):
    """If all rewards of the challenge are won, by the record or by the tick of its tent. None: not readable"""
    from tasks.explore.minigames.marker import TentObservation, log_marker_tick

    record, entry = _entry(ui, spec)
    best = _stack_file(record).load().get('best', {}).get(str(spec.id), 0) if record is not None else 0
    goal = spec.target_3star_score
    if (entry or {}).get('rewards', {}).get('gold') or goal and best >= goal:
        return True
    if ui._mg_ticked is not None:
        return ui._mg_ticked
    # 12-25 and 12-27: six of eleven looks from beside the tower gave nothing, and it stayed for another day
    way = getattr(ui, '_minimap_target_obs', None)
    if isinstance(way, TentObservation) and way.target_key == spec.to_route_target().key and way.open:
        logger.info(f'T16 pl={spec.id}: open, the tent had no tick on {way.unticked} pictures on the way here')
        return False
    return log_marker_tick(ui, spec, 'with a tower', back=True)


def clear_tower(ui, spec, base):
    """
    Make room for a new round: first the chests an earlier one left, then its tower.

    Args:
        base: Of the tower, (x, z, height)

    Returns:
        bool: If a round can be started, she is at the sign
    """
    tower, chest = standing_tower(ui)
    if not tower and not chest:
        return False
    places = [spec.object_world_pos(o) for o in spec.objects_by_tag(*TIERS)]
    if not places:
        # Where its chests stand is not known (62071)
        return False
    if chest or not chests_checked(ui, spec) or closed_chests(ui, places):
        logger.info(f'T16 pl={spec.id}: a standing tower left its chests, opening them')
        collect_result(ui, spec, gold=False, verified=True)
        mark_chests_checked(ui, spec)
    if not tower or closed_chests(ui, places) != []:
        return False
    if three_stars(ui, spec) is not False:
        logger.info(f'T16 pl={spec.id}: tower stays, three stars are won or cannot be read')
        return False
    # The look at the tent took her away from the sign
    return ui._t16_start(spec, base) or demolish(ui, spec) and ui._t16_start(spec, base)


def _rows(ui):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    return [r for r in OCR_MG_INTERACT.detect_and_ocr(ui.device.image) if (r.ocr_text or '').strip()]


def _texts(rows):
    return [(r.ocr_text or '').strip() for r in rows]


def demolish(ui, spec):
    """Tap the sole 拆除 row read twice, then require the build row back. True once the tower is down."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=4)):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return False
        rows = _rows(ui)
        texts = _texts(rows)
        # The chest row is read with its count in front too, 2宝箱
        if any('宝箱' in t for t in texts) or BUILD in texts:
            return False
        actions = [r for r in rows if _texts([r])[0] == DEMOLISH]  # cn-only: rows of ActionRows
        if len(actions) != 1 or getattr(actions[0], 'score', 1.) < .9:
            previous = None
            continue
        row = actions[0]
        if previous is not None and math.dist(previous, row.center) <= 6.:
            logger.info(f'T16 pl={spec.id}: demolishing the tower')
            ui.device.click(row.button)
            break
        previous = row.center
    else:
        return False
    # 23:34:37 (mg-altar7): the tower came down, but with wild plates in view each read took 1.0-1.3 s and the
    # build row was read once (45.85) before the 8 s ran out. Give it 15 s; a plates-only read keeps the count.
    # JP 01-01 15:47, 10223: it came down, and no row at all for 15 s, she stood with her back to the sign. Who starts
    # the round looks for the build row from all sides and presses no other
    seen = gone = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(15., count=8)):
        if ui.appear(POPUP_CONFIRM):
            from tasks.explore.minigames.runner import OCR_MG_DIALOG

            lines = sorted(OCR_MG_DIALOG.detect_and_ocr(ui.device.image), key=lambda r: r.center[1])
            # The top line of the dialog is its title.
            title = (lines[0].ocr_text or '').strip() if lines else ''
            if any(title in variants(word) for word in DEMOLISH_TITLES):
                logger.info(f'T16 pl={spec.id}: confirming the demolish dialog {title}')
                ui.appear_then_click(POPUP_CONFIRM, interval=2.)
                continue
            logger.warning(f'T16 pl={spec.id}: unknown dialog {title!r} after 拆除, leaving it unconfirmed')
            ui.device.key_back()
            return False
        if not ui.is_in_main():
            seen = gone = 0
            continue
        texts = _texts(_rows(ui))
        gone = 0 if texts else gone + 1
        if gone >= GONE_LOOKS:
            logger.info(f'T16 pl={spec.id}: tower down, no row from where she stands')
            return True
        if DEMOLISH in texts:
            seen = 0
        elif BUILD in texts:
            seen += 1
        if seen >= 2:
            logger.info(f'T16 pl={spec.id}: tower down, the build row is back')
            return True
    return False
