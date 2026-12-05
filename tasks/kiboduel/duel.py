import re
import time

import numpy as np
from alasio.base.image.imfile import crop
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.kiboduel.asset import (
    DUEL_AUTO_LOCKED, DUEL_CARD_IN, DUEL_DEFEAT, DUEL_EDIT, DUEL_EDITOR_SAVE, DUEL_EXIT, DUEL_PAUSE,
    DUEL_SLOT_EMPTY, DUEL_START)
from module.base.button import ClickButton
from module.device.control import insert_swipe
from module.ocr.ocr import Ocr
from tasks.kiboduel.ai import BattleState, DuelCard, KiboDuelAI, SkillSlot, get_duel_stage
from tasks.map.interact import WorldInteract
from tasks.map.keywords import WorldInteraction_34

# The button of the prep page reads 编成8只奇波开启对决 until the team has 8 kibo
OCR_DUEL_START = Ocr((500, 662, 790, 698), name='OCR_DUEL_START')
# Result banner area (DUEL DEFEAT / DUEL VICTORY)
OCR_DUEL_RESULT = Ocr((430, 125, 850, 185), name='OCR_DUEL_RESULT')
# Kibo box of the team editor: 4 columns of cards, the level "Lv.N" at the top of each card
OCR_DUEL_BOX = Ocr((28, 95, 425, 610), name='OCR_DUEL_BOX')
BOX_COLUMNS = (80, 177, 273, 370)
BOX_ROW_TOP = 118
BOX_ROW_PITCH = 129
BOX_ROWS = 4

# Battle HUD (1280x720, measured against collection/kiboduel/battle.webp):
# Top-right auto-battle toggle (same spot as DUEL_AUTO_LOCKED when unlocked at region level III+)
DUEL_AUTO_BUTTON = ClickButton((1182, 18, 1220, 56), name='DUEL_AUTO_BUTTON')
# Player (blue, left) and enemy (red/orange, right) top HP bar strips
DUEL_PLAYER_HP_AREA = (175, 36, 569, 49)
DUEL_ENEMY_HP_AREA = (712, 36, 1108, 49)
# Fan of up to 7 playable summon cards along the bottom arc (~100 px x-pitch)
DUEL_HAND_SLOTS = (
    ClickButton((315, 600, 365, 660), name='DUEL_HAND_0'),
    ClickButton((415, 580, 465, 640), name='DUEL_HAND_1'),
    ClickButton((515, 568, 565, 628), name='DUEL_HAND_2'),
    ClickButton((615, 563, 665, 623), name='DUEL_HAND_3'),
    ClickButton((713, 568, 763, 628), name='DUEL_HAND_4'),
    ClickButton((813, 580, 863, 640), name='DUEL_HAND_5'),
    ClickButton((913, 600, 963, 660), name='DUEL_HAND_6'),
)
# Provisional bottom-right duel skill buttons (pending live calibration when duel master skills unlock)
DUEL_SKILL_SLOTS = (
    ClickButton((1095, 575, 1155, 635), name='DUEL_SKILL_0'),
    ClickButton((1180, 540, 1240, 600), name='DUEL_SKILL_1'),
)


def duel_hp_ratios(image):
    """
    Estimate (player_hp_ratio, enemy_hp_ratio) in [0.0, 1.0] from the top duel HP bars.
    Player bar (left) fills bright blue; enemy bar (right) fills bright red/orange.
    """
    px1, py1, px2, py2 = DUEL_PLAYER_HP_AREA
    p_strip = image[py1:py2, px1:px2].astype(np.int16)
    p_blue = (p_strip[..., 2] > 170) & (p_strip[..., 2] - p_strip[..., 0] > 60)
    p_cols = p_blue.mean(axis=0) > 0.35
    player_ratio = float(p_cols.mean()) if p_cols.size else 1.0

    ex1, ey1, ex2, ey2 = DUEL_ENEMY_HP_AREA
    e_strip = image[ey1:ey2, ex1:ex2].astype(np.int16)
    e_red = (e_strip[..., 0] > 180) & (e_strip[..., 0] - e_strip[..., 2] > 80)
    e_cols = e_red.mean(axis=0) > 0.35
    enemy_ratio = float(e_cols.mean()) if e_cols.size else 1.0

    return round(player_ratio, 3), round(enemy_ratio, 3)


def box_cell(x, y):
    """
    Args:
        x, y: Centre of the Lv text of a card

    Returns:
        tuple[int, int]: (column, row) of the card in the box
    """
    column = min(range(len(BOX_COLUMNS)), key=lambda i: abs(BOX_COLUMNS[i] - x))
    row = max(0, round((y - BOX_ROW_TOP) / BOX_ROW_PITCH))
    return column, row


def box_card_centre(column, row):
    return BOX_COLUMNS[column], BOX_ROW_TOP + 42 + BOX_ROW_PITCH * row


def box_level_area(column, row):
    """
    Returns:
        tuple[int, int, int, int]: Where the "Lv.N" of a card of the box is
    """
    x, y = BOX_COLUMNS[column], BOX_ROW_TOP + BOX_ROW_PITCH * row
    return x - 28, y - 10, x + 16, y + 10


class KiboDuelUI(WorldInteract):
    def duel_talk(self):
        """
        Start the conversation with the duelist standing next to the character: the row 奇波对决·<name>
        (world_interact 34) is tapped until the prep page shows (SRC combat_enter_from_map).

        Returns:
            bool: If the prep page opened

        Pages:
            in: page_main, next to the duelist
            out: page_duel_prep
        """
        logger.hr('Duel talk', level=2)
        for _ in self.loop(timeout=30):
            if self.appear(DUEL_EDIT):
                return True
            if not self.is_in_main():
                # VS splash between the world and the prep page
                continue
            row = self.interact_row(WorldInteraction_34)
            if row is not None and self.click_interval(row, interval=3):
                logger.info(f'Duel interaction: {row}')
        logger.warning('No duelist to talk to here')
        return False

    def duel_box_candidates(self):
        """
        Returns:
            list[tuple[int, ClickButton]]: Level and card of the kibo of the box that are not in the team,
                highest level first. Trial kibo of the duel are always in the team.

        Pages:
            in: the duel team editor
        """
        taken = set()
        for button in self.match_multi(DUEL_CARD_IN, search=None):
            x1, y1, x2, y2 = button.area
            # The minus sits at the upper right of its card, its Lv text 40 px left of it
            taken.add(box_cell((x1 + x2) // 2 - 40, (y1 + y2) // 2 + 10))
        cells = [(column, row) for row in range(BOX_ROWS) for column in range(len(BOX_COLUMNS))
                 if (column, row) not in taken]
        # Each level read on its own line: a detection pass over the whole box misses some of them
        crops = [crop(self.device.image, box_level_area(column, row), copy=False) for column, row in cells]
        cards = []
        for (column, row), (text, _) in zip(cells, OCR_DUEL_BOX.ocr_multi_lines(crops)):
            res = re.search(r'(\d+)$', text.replace(' ', ''))
            if not res or not re.match(r'^[LlIi1]?[vVyY]', text.replace(' ', '')):
                continue
            x, y = box_card_centre(column, row)
            card = ClickButton((x - 20, y - 20, x + 20, y + 20), name=f'DUEL_BOX_{column}_{row}')
            cards.append((int(res.group(1)), card))
        cards.sort(key=lambda card: -card[0])
        return cards

    def duel_drag(self, source, target):
        """
        Long press a card of the box and drop it on a slot of the team, a plain swipe scrolls the box
        """
        p1 = ((source.button[0] + source.button[2]) // 2, (source.button[1] + source.button[3]) // 2)
        p2 = ((target.button[0] + target.button[2]) // 2, (target.button[1] + target.button[3]) // 2)
        logger.info(f'Duel team: {source} -> {target}')
        builder = self.device.touch
        builder.down(*p1).commit().wait(900)
        for point in insert_swipe(p0=p1, p3=p2, speed=12)[1:]:
            builder.move(*point).commit().wait(15)
        builder.move(*p2).commit().wait(300)
        builder.up().commit()
        builder.send()

    def duel_team_fill(self):
        """
        Fill the empty slots of the duel team with the kibo of the box, highest level first,
        then save. Only the duel team changes.

        Returns:
            bool: If the team is full

        Pages:
            in: the duel team editor
            out: the duel prep page
        """
        logger.hr('Duel team', level=2)
        tried = set()
        # The cards of the box come in a moment after the editor opens
        empty = Timer(3, count=6)
        for _ in self.loop(timeout=90):
            if not self.appear(DUEL_EDITOR_SAVE):
                empty.clear()
                continue
            slots = self.match_multi(DUEL_SLOT_EMPTY, search=None)
            if not slots:
                break
            cards = [card for card in self.duel_box_candidates() if card[1].name not in tried]
            if not cards:
                empty.start()
                if empty.reached():
                    logger.warning('No kibo left in the box for the duel team')
                    return False
                continue
            empty.clear()
            level, card = cards[0]
            tried.add(card.name)
            logger.info(f'Duel team add a Lv.{level} kibo')
            self.duel_drag(card, slots[0])
            # The card settles into the slot: one empty slot less
            for _ in self.loop(timeout=3):
                if len(self.match_multi(DUEL_SLOT_EMPTY, search=None)) < len(slots):
                    break
        for _ in self.loop(timeout=30):
            if self.appear(DUEL_EDIT):
                break
            if self.appear_then_click(DUEL_EDITOR_SAVE, interval=3):
                continue
        return True

    def duel_start(self):
        """
        Returns:
            bool: If the duel started

        Pages:
            in: the duel prep page
            out: the duel, or the screen choosing the first kibo before it
        """
        logger.hr('Duel start', level=2)
        filled = False
        for _ in self.loop(timeout=60):
            if self.appear(DUEL_PAUSE):
                return True
            if self.appear(DUEL_EDITOR_SAVE):
                if filled or not self.duel_team_fill():
                    return False
                filled = True
                continue
            if not self.appear(DUEL_EDIT):
                # Loading, the first kibo countdown
                continue
            if self.appear_then_click(DUEL_START, interval=5):
                continue
            if '编成' in OCR_DUEL_START.ocr_single_line(self.device.image):
                if self.appear_then_click(DUEL_EDIT, interval=5):
                    continue
        logger.warning('Duel did not start')
        return False

    def duel_forfeit(self):
        """
        Give the duel up, taking part is what the quests count.

        Pages:
            in: the duel
            out: page_duel_result (DUEL DEFEAT)
        """
        logger.hr('Duel forfeit', level=2)
        for _ in self.loop(timeout=90):
            if self.appear(DUEL_DEFEAT):
                return True
            if self.handle_duel_leftover():
                continue
        return False

    def duel_result_status(self):
        """
        Inspect whether the duel has reached a result screen.

        Returns:
            str: `'defeat'`, `'victory'`, or `''` if still in battle / transition
        """
        if self.appear(DUEL_DEFEAT):
            return 'defeat'
        if self.appear(DUEL_EXIT):
            text = OCR_DUEL_RESULT.ocr_single_line(self.device.image).upper()
            if 'VICTORY' in text or '胜利' in text:
                return 'victory'
            return 'defeat'
        return ''

    def duel_summon_card(self, card_button, target_point):
        """
        Summon a kibo card from the battle hand onto `target_point` `(x, y)` on the battlefield.
        Uses a quick swipe from the card centre to the lane drop point.
        """
        p1 = ((card_button.button[0] + card_button.button[2]) // 2,
              (card_button.button[1] + card_button.button[3]) // 2)
        p2 = (int(target_point[0]), int(target_point[1]))
        logger.info(f'Duel summon: {card_button} -> {p2}')
        builder = self.device.touch
        builder.down(*p1).commit().wait(120)
        for point in insert_swipe(p0=p1, p3=p2, speed=24)[1:]:
            builder.move(*point).commit().wait(12)
        builder.move(*p2).commit().wait(100)
        builder.up().commit()
        builder.send()

    def duel_battle_state(
        self,
        stage_id=None,
        *,
        elapsed_sec=0.0,
        auto_enabled=False,
        squad_avg_level=0.0,
        cost=5.0,
        deployed_count=0,
        hand=None,
        skills=None,
    ):
        """
        Build a `BattleState` snapshot from the current battle frame for `KiboDuelAI`.
        """
        stage = get_duel_stage(stage_id) if stage_id else None
        player_hp, enemy_hp = duel_hp_ratios(self.device.image)
        auto_unlocked = not self.appear(DUEL_AUTO_LOCKED)
        default_hand = hand
        if default_hand is None:
            default_hand = [
                DuelCard(
                    slot_index=idx,
                    name=btn.name,
                    level=int(squad_avg_level) if squad_avg_level > 0 else 1,
                    cost=2,
                    ready=True,
                    button=btn,
                )
                for idx, btn in enumerate(DUEL_HAND_SLOTS)
            ]
        default_skills = skills
        if default_skills is None:
            default_skills = [
                SkillSlot(skill_id=idx + 1, slot_index=idx, cooldown_sec=12.0, ready=True, button=btn)
                for idx, btn in enumerate(DUEL_SKILL_SLOTS)
            ]
        return BattleState(
            stage_id=int(stage_id or 0),
            recommend_level=stage.recommend_level if stage is not None else 0,
            squad_avg_level=float(squad_avg_level),
            elapsed_sec=float(elapsed_sec),
            player_hp_ratio=player_hp,
            enemy_hp_ratio=enemy_hp,
            cost=float(cost),
            deployed_count=int(deployed_count),
            max_deployed=stage.kibo_number if stage is not None else 3,
            hand=list(default_hand),
            skills=list(default_skills),
            auto_unlocked=auto_unlocked,
            auto_enabled=bool(auto_enabled),
        )

    def duel_battle(
        self,
        stage_id=None,
        *,
        ai=None,
        smart_battle=False,
        timeout=180,
        squad_avg_level=0.0,
    ):
        """
        Execute a KiboDuel match.

        By default (`smart_battle=False`), delegates immediately to `duel_forfeit()` so
        existing fast-forfeit daily/weekly completion behavior is preserved unchanged.

        When `smart_battle=True`, runs `KiboDuelAI` to enable auto-battle (if unlocked),
        cast skills off cooldown, summon advantage cards into tactical lanes, and cleanly
        fall back to `duel_forfeit()` if enemy power far exceeds squad level or defeat
        becomes unavoidable.

        Returns:
            str: `'victory'`, `'defeat'`, or `'forfeit'`
        """
        if not smart_battle:
            self.duel_forfeit()
            return 'forfeit'

        logger.hr('Duel smart battle', level=2)
        stage = get_duel_stage(stage_id) if stage_id else None
        engine = ai if ai is not None else KiboDuelAI(stage=stage)
        auto_enabled = False
        started_at = time.monotonic()

        for _ in self.loop(timeout=timeout):
            status = self.duel_result_status()
            if status:
                logger.attr('DuelResult', status)
                return status
            if not self.appear(DUEL_PAUSE):
                continue

            now = time.monotonic()
            state = self.duel_battle_state(
                stage_id=stage_id,
                elapsed_sec=now - started_at,
                auto_enabled=auto_enabled,
                squad_avg_level=squad_avg_level,
            )
            decision = engine.decide(state, now=now)
            if decision.action == 'forfeit':
                logger.info(f'Duel AI fallback forfeit: {decision.reason}')
                self.duel_forfeit()
                return 'forfeit'
            if decision.action == 'enable_auto':
                if self.click_interval(DUEL_AUTO_BUTTON, interval=3):
                    auto_enabled = True
                    logger.info('Duel AI enabled auto-battle')
                continue
            if decision.action == 'cast_skill' and decision.skill is not None:
                btn = decision.skill.button
                if btn is not None and self.click_interval(btn, interval=2):
                    engine.mark_skill_used(decision.skill.skill_id, now=now)
                    logger.info(f'Duel AI skill: {btn}')
                continue
            if decision.action == 'summon' and decision.card is not None and decision.target_point is not None:
                btn = decision.card.button
                if btn is not None and self.get_interval_timer(btn, interval=2).reached():
                    self.duel_summon_card(btn, decision.target_point)
                    self.interval_reset(btn, interval=2)
                continue

        logger.warning('Duel smart battle timed out, falling back to forfeit')
        self.duel_forfeit()
        return 'forfeit'
