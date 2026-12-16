"""
Take down a standing tower below gold so a new round can be played. A separate, gated path.

12-13 03:27 PL10220: a tap on 拆除祖赞卡之梯 took the tower down at once, with no dialog, and the
pedestal offered 搭建祖赞卡之梯 again. The reward ticks of the drawer stayed. Gates (coordinator 12-15):
  (a) the tower's recorded best is below gold, (b) that round was played to its end and its chests were
  confirmed opened (no 宝箱 row left), (c') the region's challenge count on the panel did not drop since the
  round ended (coordinator 12-15 evening; replaces 'done in the route record', which only a fully counted
  region ever reaches).
Never PL10220, never a tower whose record is gold.
"""
import math
import os

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.map.route.record import RouteRecord

DEMOLISH = '拆除祖赞卡之梯'
BUILD = '搭建祖赞卡之梯'
# 拆除 has shown no dialog. Only a dialog with exactly one of these titles may be confirmed.
DEMOLISH_TITLES = ('拆除祖赞卡之梯',)
# The last 'stack result' of the rounds whose towers still stand (local logs): 10221 12-13 21:54 6/16,
# 10223 12-14 09:21 5/17, 10224 12-14 09:37 6/14. A result kept in the route record replaces these.
LOGGED_BEST = {10221: 6, 10223: 5, 10224: 6}
BOARDS = (10219, 10221, 10222, 10223, 10224)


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


def _panel_count(record, spec):
    """The region's challenge count from the last panel snapshot beside the route record."""
    from module.config.config_file import ConfigFile

    folder = os.path.dirname(record.file.file)
    planes = ConfigFile(record.file.config_name, 'explore_panel', folder=folder).load().get('planes', {})
    region = planes.get(str(spec.plane), {}).get('regions', {}).get(str(spec.region), {})
    count = region.get('challenge')
    return int(count[0]) if isinstance(count, list) and count and isinstance(count[0], int) else None


def remember_stack(ui, spec, score, opened=0):
    """Keep the best stacked score, that the round ended, its opened chests and the region's panel count then."""
    record, _ = _entry(ui, spec)
    if record is None:
        return
    file = _stack_file(record)
    data = file.load()
    key = str(spec.id)
    best = data.setdefault('best', {})
    best[key] = max(score, int(best.get(key, 0)))
    # A new round leaves a new tower and new chests.
    data['chests_checked'] = [i for i in data.get('chests_checked', []) if i != spec.id]
    data.setdefault('finished', {})[key] = {'opened': int(opened), 'panel': _panel_count(record, spec)}
    file.save(data)


def round_claimed(ui, spec):
    """The last finished round's own chests were opened when it ended."""
    record, _ = _entry(ui, spec)
    finished = _stack_file(record).load().get('finished', {}).get(str(spec.id)) if record is not None else None
    return bool(finished) and int(finished.get('opened', 0)) >= 1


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


def recorded_best(ui, spec):
    record, _ = _entry(ui, spec)
    kept = _stack_file(record).load().get('best', {}).get(str(spec.id)) if record is not None else None
    logged = LOGGED_BEST.get(spec.id)
    known = [int(v) for v in (kept, logged) if v is not None]
    return max(known) if known else None


def may_demolish(ui, spec):
    """Gates (a), (b) and (c') and the never-list. The 宝箱 part of (b) is also the caller's fresh read."""
    if game_lang() != 'cn' or spec.type != 16 or spec.id not in BOARDS:
        return False
    record, entry = _entry(ui, spec)
    goal = spec.target_3star_score
    best = recorded_best(ui, spec)
    if record is None:
        return False
    if (entry or {}).get('rewards', {}).get('gold') or goal is None or best is None or best >= goal:
        logger.info(f'T16 pl={spec.id}: tower stays, recorded best {best} against gold {goal}')
        return False
    finished = _stack_file(record).load().get('finished', {}).get(str(spec.id))
    opened = max(int((finished or {}).get('opened', 0)), int((entry or {}).get('rewards', {}).get('opened', 0)))
    if finished is None or opened < 1:
        logger.info(f'T16 pl={spec.id}: tower stays, no finished round with opened chests on record')
        return False
    then, now = finished.get('panel'), _panel_count(record, spec)
    if then is None or now is None or now < then:
        logger.info(f'T16 pl={spec.id}: tower stays, region panel count {now} against {then} at the round end')
        return False
    return True


def _rows(ui):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    return [r for r in OCR_MG_INTERACT.detect_and_ocr(ui.device.image) if (r.ocr_text or '').strip()]


def _texts(rows):
    return [(r.ocr_text or '').strip() for r in rows]


def demolish(ui, spec):
    """Tap the sole 拆除 row read twice, then require the build row back. True once the tower is down."""
    best = recorded_best(ui, spec)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=4)):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return False
        rows = _rows(ui)
        texts = _texts(rows)
        if '宝箱' in texts or BUILD in texts:
            return False
        actions = [r for r in rows if _texts([r])[0] == DEMOLISH]
        if len(actions) != 1 or getattr(actions[0], 'score', 1.) < .9:
            previous = None
            continue
        row = actions[0]
        if previous is not None and math.dist(previous, row.center) <= 6.:
            logger.info(f'T16 pl={spec.id}: demolishing the tower, stacked {best} before')
            ui.device.click(row.button)
            break
        previous = row.center
    else:
        return False
    # 23:34:37 (mg-altar7): the tower came down, but with wild plates in view each read took 1.0-1.3 s and the
    # build row was read once (45.85) before the 8 s ran out. Give it 15 s; a plates-only read keeps the count.
    seen = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(15., count=8)):
        if ui.appear(POPUP_CONFIRM):
            from tasks.explore.minigames.runner import OCR_MG_DIALOG

            lines = sorted(OCR_MG_DIALOG.detect_and_ocr(ui.device.image), key=lambda r: r.center[1])
            # The top line of the dialog is its title.
            title = (lines[0].ocr_text or '').strip() if lines else ''
            if title in DEMOLISH_TITLES:
                logger.info(f'T16 pl={spec.id}: confirming the demolish dialog {title}')
                ui.appear_then_click(POPUP_CONFIRM, interval=2.)
                continue
            logger.warning(f'T16 pl={spec.id}: unknown dialog {title!r} after 拆除, leaving it unconfirmed')
            ui.device.key_back()
            return False
        if not ui.is_in_main():
            seen = 0
            continue
        texts = _texts(_rows(ui))
        if DEMOLISH in texts:
            seen = 0
        elif BUILD in texts:
            seen += 1
        if seen >= 2:
            logger.info(f'T16 pl={spec.id}: tower down, stacked {best} -> 0, the build row is back')
            return True
    return False
