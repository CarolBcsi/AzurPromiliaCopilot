"""
Take down a standing tower below gold so a new round can be played. A separate, gated path.

12-13 03:27 PL10220: a tap on 拆除祖赞卡之梯 took the tower down at once, with no dialog, and the
pedestal offered 搭建祖赞卡之梯 again. The reward ticks of the drawer stayed. Gates (coordinator 12-15):
  (a) the tower's recorded best is below gold, (b) no 宝箱 row is left beside it,
  (c) the challenge is done in the route record (the panel counted it).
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


def remember_stack(ui, spec, score):
    """Keep the best stacked score of every finished round, gold included."""
    record, _ = _entry(ui, spec)
    if record is None:
        return
    file = _stack_file(record)
    data = file.load()
    best = data.get('best', {})
    best[str(spec.id)] = max(score, int(best.get(str(spec.id), 0)))
    # A new round leaves a new tower and new chests.
    checked = [i for i in data.get('chests_checked', []) if i != spec.id]
    file.save({'version': 1, 'best': best, 'chests_checked': checked})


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
    """Gates (a) and (c) and the never-list. Gate (b) is the caller's fresh read of the rows."""
    if game_lang() != 'cn' or spec.type != 16 or spec.id not in BOARDS:
        return False
    record, entry = _entry(ui, spec)
    goal = spec.target_3star_score
    best = recorded_best(ui, spec)
    if record is None or entry is None or entry.get('status') != 'done':
        logger.info(f'T16 pl={spec.id}: tower stays, the challenge is not done in the route record')
        return False
    if entry.get('rewards', {}).get('gold') or goal is None or best is None or best >= goal:
        logger.info(f'T16 pl={spec.id}: tower stays, recorded best {best} against gold {goal}')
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
    seen = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(8., count=6)):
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
        seen = seen + 1 if BUILD in texts and DEMOLISH not in texts else 0
        if seen >= 2:
            logger.info(f'T16 pl={spec.id}: tower down, stacked {best} -> 0, the build row is back')
            return True
    return False
