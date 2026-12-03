from dataclasses import dataclass

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.grow.character.asset import CHARACTER_CHECK, EQUIP_TAB_ON
from assets.grow.gear.asset import (
    GEAR_DETAIL, GEAR_DETAIL_CHECK, GEAR_ENHANCE_CHECK, GEAR_ENHANCE_CONFIRM, GEAR_ONE_KEY, GEAR_QUICK_ON,
    STAR_CANCEL, STAR_CONFIRM, STAR_CONFIRM_CHECK, STAR_ONE_KEY, STAR_RESULT, STAR_TAB_ON)
from assets.grow.soul.asset import SOUL_ENHANCE, SOUL_REPLACE_BACK, SOUL_REPLACE_CHECK
from module.base.button import ClickButton
from module.ocr.ocr import Digit, Ocr
from tasks.grow.character import OCR_UNI, POPUP_BLANK
from tasks.grow.soul import EQUIP_TAB, GrowSoul

# Tab 装备 of 角色: the five pieces above 详情 / 一键装备, left to right: earring, pants, weapon, top, ring
GEAR_SLOTS = (
    ClickButton((892, 400, 932, 480), name='GEAR_SLOT_1'),
    ClickButton((955, 420, 995, 500), name='GEAR_SLOT_2'),
    ClickButton((1017, 400, 1057, 480), name='GEAR_SLOT_3'),
    ClickButton((1087, 420, 1127, 500), name='GEAR_SLOT_4'),
    ClickButton((1139, 400, 1179, 480), name='GEAR_SLOT_5'),
)
STAR_TAB = ClickButton((235, 660, 315, 686), name='STAR_TAB')
# 详情 of the tab 装备: "2443+512" of 生命, 攻击, 防御 (base + gear)
OCR_STATS = {
    'hp': Ocr((290, 499, 412, 523), name='OCR_STAT_HP'),
    'atk': Ocr((290, 528, 412, 552), name='OCR_STAT_ATK'),
    'def': Ocr((290, 558, 412, 582), name='OCR_STAT_DEF'),
}
# 装备强化: the current level of "02 » 03", the materials, the 尤尼 of 强化
OCR_GEAR_LEVEL = Digit((988, 128, 1036, 166), name='OCR_GEAR_LEVEL')
GEAR_MATERIALS = tuple((x1 + 4, 557, x2 - 4, 579) for x1, x2 in ((860, 947), (955, 1042), (1050, 1137), (1145, 1232)))
OCR_GEAR_COST = Digit((895, 610, 975, 636), name='OCR_GEAR_COST')
# The confirm of 一键赐予: the cost bar (element particles of one or more elements, then 尤尼; its items move with
# their number), the 尤尼 owned (top right, further right than on the other pages)
OCR_STAR_COST = Ocr((270, 508, 1000, 533), name='OCR_STAR_COST')
OCR_STAR_OWNED = Digit((1160, 24, 1252, 52), name='OCR_STAR_OWNED')
# 尤尼 one 一键赐予 can cost at most: 5 runes of a rank, 2000 each (talent_rune equipRuneThroughCoin + the dialog)
STAR_UNI_BOUND = 10000


def parse_stat(text):
    """
    Args:
        text (str): '2443+512', the base and what gear and 灵子 add

    Returns:
        int: The total, 0 if unreadable
    """
    total = 0
    for part in text.replace(' ', '').split('+'):
        digits = ''.join(c for c in part if c.isdigit())
        if digits:
            total += int(digits)
    return total


def red_pixels(image, area):
    """Pixels of red text, the count of a material the game has too few of"""
    x1, y1, x2, y2 = area
    pixels = image[y1:y2, x1:x2].reshape(-1, 3).astype(np.int16)
    r, g, b = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    return int(((r > 170) & (r - g > 60) & (r - b > 60)).sum())


@dataclass
class Stats:
    hp: int
    atk: int
    defence: int

    def __str__(self):
        return f'HP {self.hp} / ATK {self.atk} / DEF {self.defence}'


class GrowGear(GrowSoul):
    def gear_tab_enter(self, row):
        """
        Args:
            row (int): Roster row of the character

        Pages:
            in: Any
            out: page_character, tab 装备 of that character
        """
        self.character_enter()
        self.character_select(row)
        for _ in self.loop(timeout=20):
            if self.appear(EQUIP_TAB_ON):
                break
            if self.appear(CHARACTER_CHECK) and self.get_interval_timer(EQUIP_TAB, interval=3).reached():
                self.device.click(EQUIP_TAB)
                self.interval_reset(EQUIP_TAB, interval=3)
        # The pieces fade in with the tab
        self.wait_until_stable(GEAR_ONE_KEY)

    def gear_stats(self, row):
        """
        Returns:
            Stats: HP, ATK, DEF of the character with its gear and 灵子 (详情 of the tab 装备)

        Pages:
            in: Any
            out: page_character, tab 装备
        """
        self.gear_tab_enter(row)
        for _ in self.loop(timeout=20):
            if self.appear(GEAR_DETAIL_CHECK):
                break
            if self.appear_then_click(GEAR_DETAIL, interval=3):
                continue
        self.wait_until_stable(GEAR_DETAIL_CHECK)
        # The rows fade in: a frame mid-fade read 末音's DEF "118+46" as "40118+46"; two equal reads
        stats, last = None, None
        for _ in self.loop(timeout=6):
            stats = Stats(*(parse_stat(ocr.ocr_single_line(self.device.image)) for ocr in OCR_STATS.values()))
            if stats == last and stats.hp:
                break
            last = stats
        logger.attr(f'Stats {row}', stats)
        for _ in self.loop(timeout=20):
            if not self.appear(GEAR_DETAIL_CHECK) and self.appear(EQUIP_TAB_ON):
                break
            # 详情 toggles the summary
            if self.appear(GEAR_DETAIL_CHECK) and self.get_interval_timer(GEAR_DETAIL, interval=3).reached():
                self.device.click(GEAR_DETAIL)
                self.interval_reset(GEAR_DETAIL, interval=3)
        return stats

    def gear_one_key(self, row):
        """
        一键装备: the game puts the best free gear and 灵子 of the bag on the character, nothing is spent.
        It asks 可能会卸下已装备的部位，是否继续？ first.

        Pages:
            in: Any
            out: page_character, tab 装备
        """
        logger.info(f'One-key equip of character {row}')
        self.gear_tab_enter(row)
        clicked = False
        settle = Timer(2, count=4)
        for _ in self.loop(timeout=30):
            if self.handle_popup_confirm():
                clicked = True
                settle.reset()
                continue
            if not self.appear(EQUIP_TAB_ON):
                settle.reset()
                continue
            if not clicked:
                if self.appear_then_click(GEAR_ONE_KEY, interval=3):
                    settle.reset()
                    clicked = True
                continue
            if not settle.started():
                settle.start()
            if settle.reached():
                break

    def gear_enhance_enter(self, row, slot):
        """
        Args:
            row (int): Roster row of the character
            slot (int): 0 to 4, left to right on the tab 装备

        Returns:
            bool: If the page 装备强化 of that piece is open, False if the slot is empty

        Pages:
            in: Any
            out: 装备强化 of the piece
        """
        self.gear_tab_enter(row)
        button = GEAR_SLOTS[slot]
        for _ in self.loop(timeout=30):
            if self.appear(GEAR_ENHANCE_CHECK):
                break
            if self.appear(SOUL_REPLACE_CHECK):
                if self.appear_then_click(SOUL_ENHANCE, interval=3):
                    continue
                continue
            if self.appear(EQUIP_TAB_ON) and self.get_interval_timer(button, interval=3).reached():
                self.device.click(button)
                self.interval_reset(button, interval=3)
                continue
        else:
            return False
        self.wait_until_stable(GEAR_ENHANCE_CONFIRM)
        # One level a tap: the materials shown are those of the next level
        for _ in self.loop(timeout=10):
            if not self.appear(GEAR_QUICK_ON):
                break
            self.appear_then_click(GEAR_QUICK_ON, interval=2)
        return True

    def gear_enhance_affordable(self, uni_reserve):
        """
        Returns:
            tuple[bool, int, int]: (if the next level can be paid above the reserve, 尤尼 it costs, 尤尼 owned)

        Pages:
            in: 装备强化
        """
        image = self.device.image
        if not self.appear(GEAR_ENHANCE_CONFIRM):
            # At the highest level there is no 强化
            return False, 0, OCR_UNI.ocr_single_line(image)
        short = [i for i, area in enumerate(GEAR_MATERIALS) if red_pixels(image, area) > 15]
        cost = OCR_GEAR_COST.ocr_single_line(image)
        uni = OCR_UNI.ocr_single_line(image)
        # Owned / needed of each material, for the log of what was spent
        counts = [Ocr(area, name='OCR_GEAR_MATERIAL').ocr_single_line(image) for area in GEAR_MATERIALS]
        logger.attr('GearLevelCost', f'{[c for c in counts if c]} + {cost} 尤尼')
        if short:
            logger.info(f'Materials short: cells {short}')
            return False, cost, uni
        if uni - cost < uni_reserve:
            logger.info(f'尤尼 {uni} - {cost} below the reserve {uni_reserve}')
            return False, cost, uni
        return True, cost, uni

    def gear_enhance(self, row, slot, uni_reserve, max_levels=15):
        """
        Raise one piece of gear a level at a time while the materials are there and 尤尼 stays above the reserve.

        Returns:
            int: Levels gained

        Pages:
            in: Any
            out: page_character, tab 装备
        """
        logger.hr(f'Gear enhance: character {row}, slot {slot + 1}', level=3)
        if not self.gear_enhance_enter(row, slot):
            logger.info('No gear in this slot')
            return 0
        self.device.screenshot()
        start = level = OCR_GEAR_LEVEL.ocr_single_line(self.device.image)
        start_uni = OCR_UNI.ocr_single_line(self.device.image)
        for _ in range(max_levels):
            ok, cost, uni = self.gear_enhance_affordable(uni_reserve)
            if not ok:
                break
            self.device.click(GEAR_ENHANCE_CONFIRM)
            # The level turns ~2 s after the tap, after a flash. The 尤尼 owned drop by the cost of the button:
            # that is the level bought, also at the last level where the page shows the highest level alone
            # (no 强化, the level read fails there: three rarity-2 pieces were read as stuck at +6 at their +7)
            bought = False
            for _ in self.loop(timeout=8):
                if self.handle_level_up_popup():
                    continue
                if not self.appear(GEAR_ENHANCE_CHECK):
                    continue
                if OCR_UNI.ocr_single_line(self.device.image) == uni - cost:
                    bought = True
                    break
            if not bought:
                logger.warning('No 尤尼 spent on the tap, stop')
                break
            self.device.click_record_remove(GEAR_ENHANCE_CONFIRM)
            level += 1
            # The next level's materials fade in; at the highest level there is no 强化 any more
            self.wait_until_stable(GEAR_ENHANCE_CONFIRM)
            if not self.appear(GEAR_ENHANCE_CONFIRM):
                logger.info(f'Highest level +{level}')
                break
        self.device.screenshot()
        end_uni = OCR_UNI.ocr_single_line(self.device.image)
        if level > start:
            self.spending.add(f'gear character row {row} slot {slot + 1}', start, level, {}, start_uni - end_uni)
        self.gear_leave()
        return level - start

    def gear_leave(self):
        """
        Pages:
            in: 装备强化 or 装备替换
            out: page_character
        """
        for _ in self.loop(timeout=30):
            if self.appear(CHARACTER_CHECK):
                break
            if self.handle_level_up_popup():
                continue
            if self.appear_then_click(SOUL_REPLACE_BACK, interval=2):
                continue

    def handle_star_confirm(self, uni_reserve):
        """
        The confirm of 一键赐予: 完成星赐将消耗以下道具，是否进行一键星赐, with the runes and the cost.

        Returns:
            int | None: 尤尼 owned once confirmed, None if the dialog is not there (or not read twice the same yet),
                0 when cancelled because the 尤尼 are too close to the reserve.
        """
        if not self.appear(STAR_CONFIRM_CHECK):
            self.star_read = None
            return None
        # The dialog slides in, read until two frames agree
        uni = OCR_STAR_OWNED.ocr_single_line(self.device.image)
        if uni != getattr(self, 'star_read', None) or not uni:
            self.star_read = uni
            return None
        # The cost items one by one: particles of each element, then 尤尼
        cost = [r.ocr_text for r in OCR_STAR_COST.detect_and_ocr(self.device.image)]
        logger.attr('StarCost', f'{" + ".join(cost)} (尤尼 last, owned {uni})')
        if uni - STAR_UNI_BOUND < uni_reserve:
            logger.info(f'尤尼 {uni} too close to the reserve {uni_reserve}, cancel')
            self.appear_then_click(STAR_CANCEL, interval=3)
            return 0
        if self.appear_then_click(STAR_CONFIRM, interval=3):
            self.star_owned = uni
            return uni
        return None

    def star_one_key(self, row, uni_reserve):
        """
        一键赐予 of the tab 星赐: every rune of the current rank the character can be given (each a skill level or
        stats, for element particles and 尤尼), after its confirm with the cost.

        Returns:
            bool: If runes were given

        Pages:
            in: Any
            out: page_character, tab 星赐
        """
        logger.hr(f'星赐 one-key: character {row}', level=3)
        self.character_enter()
        self.character_select(row)
        for _ in self.loop(timeout=20):
            if self.appear(STAR_TAB_ON):
                break
            if self.appear(CHARACTER_CHECK) and self.get_interval_timer(STAR_TAB, interval=3).reached():
                self.device.click(STAR_TAB)
                self.interval_reset(STAR_TAB, interval=3)
        # The runes turn in
        self.wait_until_stable(STAR_ONE_KEY)
        if not self.appear(STAR_ONE_KEY):
            logger.info('Nothing to give')
            return 0
        self.device.click(STAR_ONE_KEY)
        confirmed = False
        settle = Timer(3, count=6).start()
        for _ in self.loop(timeout=40):
            owned = self.handle_star_confirm(uni_reserve)
            if owned is not None:
                confirmed |= owned > 0
                settle.reset()
                continue
            if self.handle_popup_confirm():
                settle.reset()
                continue
            # LEVEL UP of a rune, 技能提升 / 属性提升, a tap below closes it
            if self.appear(STAR_RESULT):
                if self.get_interval_timer(POPUP_BLANK, interval=1.5).reached():
                    self.device.click(POPUP_BLANK)
                    self.interval_reset(POPUP_BLANK, interval=1.5)
                settle.reset()
                continue
            if self.handle_level_up_popup():
                settle.reset()
                continue
            if self.handle_reward():
                settle.reset()
                continue
            if not self.appear(STAR_TAB_ON):
                settle.reset()
                continue
            if settle.reached():
                break
        if confirmed:
            # The cost is the StarCost line above, the tab shows no 尤尼 to count the difference
            self.spending.add(f'星赐 one-key character row {row}', 0, 0, {})
        return confirmed
