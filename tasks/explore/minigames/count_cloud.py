"""数浮云. PL20403 starts through Guagua's conversation. The other three boards have no NPC."""
import re

from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START
from assets.story.asset import STORY_AUTO, STORY_HIDE, STORY_SKIP
from module.ocr.ocr import Ocr

# The speaker name moves above or below the choice area as the dialogue advances.
OCR_CLOUD_LINE = Ocr((260, 501, 1030, 636), name='OCR_CLOUD_LINE')
OCR_CLOUD_CHOICES = Ocr((780, 180, 1250, 491), name='OCR_CLOUD_CHOICES')


def _text(raw):
    return re.sub(r'[\s，,。.!！?？…]', '', raw or '')


def _trigger(ui, spec):
    from tasks.explore.minigames.runner import find_safe_interact_row

    start = spec.objects_by_tag('npc') or spec.objects_by_tag('board')
    if len(start) != 1 or start[0].spawner not in (6041161, 6043370):
        return False
    ui._mg_dismount()
    pos = spec.object_world_pos(start[0])
    if not ui._mg_move_to(spec.plane, pos, threshold=1.8, allow_fly=False, timeout=15.):
        return False
    for approach in range(2):
        if approach:
            # PL20406: the player had run beyond the board and was facing away.
            if not ui._mg_move_to(spec.plane, pos, threshold=1.2, allow_fly=False, speed='walk', timeout=6.):
                return False
            ui._mg_face_nearby(pos)
        previous = False
        for _ in ui.loop(skip_first=False, timeout=4.):
            if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
                return False
            row = find_safe_interact_row(ui.device.image, keywords=('数浮云',))
            valid = bool(row and row[0] == '数浮云')
            if previous and valid:
                ui.device.click(row[1])
                return True
            previous = valid
    return False


def _conversation(ui, accepted):
    """Return a known dialogue action, never a generic skip or an unknown choice."""
    from tasks.story.story import STORY_SCENE_LINE

    lines = [_text(r.ocr_text) for r in OCR_CLOUD_LINE.detect_and_ocr(ui.device.image)]
    # 20403, 90002802: the header 呱呱 and the sentence both start with 呱呱.
    # Remove only a discrete speaker label, preserving the subject of the sentence.
    line = ''.join(lines[1:] if len(lines) > 1 and lines[0] == '呱呱' else lines)
    # story_convenient 90002801..03. OCR can split the long third line.
    if not accepted and (line in ('呱呱你怎么了', '呱呱的头好晕呱')
                         or ('浮云们和其他奇波' in line and '数不清楚' in line)):
        return line, STORY_SCENE_LINE
    if not accepted and '帮呱呱数一下' in line and '几只浮云' in line:
        # 90002804 Option1 -> 90002805. Option2 declines the challenge.
        rows = OCR_CLOUD_CHOICES.detect_and_ocr(ui.device.image)
        replies = [r for r in rows if _text(r.ocr_text) == '帮助呱呱']
        if len(replies) == 1:
            return '帮助呱呱', replies[0].button
    if accepted and line == '谢谢你呱':
        return line, STORY_SCENE_LINE
    return None


def start_cloud_challenge(ui, spec):
    if not _trigger(ui, spec):
        return False
    previous = None
    accepted = False
    has_npc = bool(spec.objects_by_tag('npc'))
    for _ in ui.loop(skip_first=False, timeout=38.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return False
        if ui.is_in_main():
            previous = None
            continue
        if ui.appear(STORY_AUTO) or ui.appear(STORY_HIDE):
            if not has_npc or not ui.appear(STORY_SKIP):
                previous = None
                continue
            action = _conversation(ui, accepted)
            if action and action[0] == previous:
                if ui.click_interval(action[1], interval=1.5) and action[0] == '帮助呱呱':
                    accepted = True
                previous = None
            else:
                previous = action[0] if action else None
            continue
        previous = None
        if ui.handle_guide_card(interval=1.):
            continue
        if (ui.appear(MG_DRAWER_GOLD) and ui.appear(MG_DRAWER_SILVER)
                and ui.appear_then_click(MG_DRAWER_START, interval=2.)):
            logger.info(f'T41 pl={spec.id}: started from the medal drawer')
            return True
    return False
