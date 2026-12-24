from alasio.base.timer import Timer
from alasio.logger import logger

from assets.grow.character.asset import CHARACTER_CHECK, EQUIP_TAB_ON
from assets.grow.gear.asset import GEAR_ENHANCE_CHECK
from assets.grow.soul.asset import (
    SOUL_ADD, SOUL_CHECK, SOUL_CLOSE, SOUL_CONFIRM, SOUL_ENHANCE, SOUL_MINUS, SOUL_PICKER_CHECK,
    SOUL_REPLACE_BACK, SOUL_REPLACE_CHECK)
from module.base.button import ClickButton
from module.base.words import has_any_word
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import SOUL_PICKER_CLOSE, page_character
from tasks.grow.cells import SOUL_CELLS
from tasks.grow.character import OCR_UNI, GrowCharacter, Panel, given_uni, leading_number
from tasks.grow.keywords import Soul

# Tab 装备 of 角色 and the 灵子 of the character, the big circle above its equipment
EQUIP_TAB = ClickButton((365, 660, 445, 686), name='EQUIP_TAB')
SOUL_SLOT = ClickButton((955, 225, 1065, 335), name='SOUL_SLOT')
# Level-up page of a 灵子: "6 / 50" and "0/35"; breakthrough cap lock text "星识等级需达到40级"
OCR_SOUL_LEVEL = Ocr((1035, 110, 1150, 158), name='OCR_SOUL_LEVEL')
OCR_SOUL_EXP = DigitCounter((1050, 182, 1112, 201), name='OCR_SOUL_EXP')
OCR_SOUL_CAP_LOCK = Ocr((950, 500, 1220, 545), name='OCR_SOUL_CAP_LOCK')
# 装备替换: the 灵子 of the character on the right, its name, "Lv.6/50" and "0/35"
OCR_REPLACE_NAME = Ocr((960, 122, 1220, 162), name='OCR_REPLACE_NAME')
OCR_REPLACE_LEVEL = Ocr((930, 236, 1040, 266), name='OCR_REPLACE_LEVEL')
OCR_REPLACE_EXP = DigitCounter((1195, 247, 1250, 268), name='OCR_REPLACE_EXP')
# Seconds the page has to close after the tap on its back arrow. It stood for 2.2 s on a busy host (JP 12-24, load 36)
REPLACE_LEFT = 5
# Seconds until a slot of the tab 装备 is tapped again, and until 装备替换 is given up. The page takes 1.1 s in the
# median of 423 logged openings, 3 to 12 s on a busy host (JP 12-25, 7 recordings). A tap in between did not start the
# loading again there. 5 taps at most: a page that opens for nobody in the team stays below the click guard's 12
REPLACE_OPEN, REPLACE_LIMIT = 9, 40


def parse_level_cap(text):
    """
    Args:
        text (str): '6 / 50', '30/50'

    Returns:
        tuple[int, int]: (level, cap), 0 if unreadable
    """
    text = text.replace(' ', '')
    level, _, cap = text.partition('/')
    return leading_number(level), leading_number(cap)


class GrowSoul(GrowCharacter):
    # Title of the page handle_replace_back() tapped last
    replace_tapped = None

    def soul_replace_enter(self, row, fast=False):
        """
        Open 装备替换 of a character, its 灵子 selected.

        Args:
            row (int): Roster row of the character
            fast (bool): Without the wait for the character, the caller compares the 灵子 on the page

        Returns:
            bool: As soul_replace_open()

        Pages:
            in: Any
            out: 装备替换
        """
        logger.info(f'Soul of character {row}')
        if fast:
            self.ui_ensure(page_character)
            self.character_pick(row)
        else:
            self.character_show(row)
        return self.soul_replace_open()

    def soul_replace_open(self):
        """
        Returns:
            bool: If 装备替换 opened

        Pages:
            in: page_character, the character selected
            out: 装备替换, its 灵子 selected
        """
        self.interval_clear(SOUL_SLOT, interval=REPLACE_OPEN)
        equip = Timer(5)
        for _ in self.loop(timeout=REPLACE_LIMIT):
            if self.appear(SOUL_REPLACE_CHECK):
                return True
            if self.appear(EQUIP_TAB_ON):
                self.handle_slot_open(SOUL_SLOT)
                continue
            if self.appear(CHARACTER_CHECK):
                if equip.reached():
                    self.device.click(EQUIP_TAB)
                    equip.reset()
                continue
        logger.warning(f'装备替换 did not open in {REPLACE_LIMIT} s')
        return False

    def handle_slot_open(self, button):
        """
        Args:
            button (ClickButton): Slot of the tab 装备, its interval cleared before the loop that waits for 装备替换

        Returns:
            bool: If tapped
        """
        if not self.get_interval_timer(button, interval=REPLACE_OPEN).reached():
            return False
        self.device.click(button)
        self.interval_reset(button, interval=REPLACE_OPEN)
        return True

    def soul_replace_read(self):
        """
        Returns:
            tuple[int, int, int, int]: Level, cap, exp and exp to the next level of the 灵子 of the character

        Pages:
            in: 装备替换
        """
        level, cap = parse_level_cap(OCR_REPLACE_LEVEL.ocr_single_line(self.device.image).replace('Lv.', ''))
        exp, _, total = OCR_REPLACE_EXP.ocr_single_line(self.device.image)
        logger.attr('SoulOfCharacter', f'Lv{level}/{cap} {exp}/{total}')
        return level, cap, exp, total

    def soul_replace_name(self):
        """
        Returns:
            Soul | None: The 灵子 of the character in the game data, by its name

        Pages:
            in: 装备替换
        """
        name = OCR_REPLACE_NAME.ocr_single_line(self.device.image)
        soul = Soul.find_ocr(name) if name else None
        logger.attr('SoulName', f'{name} -> {soul}')
        return soul

    def soul_peek(self, row):
        """
        Args:
            row (int): Roster row of the character

        Returns:
            tuple[int, int, int, int]: As soul_replace_read(), the 灵子 slides in: two equal reads

        Pages:
            in: page_character
            out: page_character
        """
        self.soul_replace_enter(row)
        last, now = None, None
        stable = Timer(0.5, count=2).start()
        for _ in self.loop(timeout=8):
            now = self.soul_replace_read()
            if now != last:
                last = now
                stable.reset()
                continue
            if now[0] and stable.reached():
                break
        self.soul_peeked = self.soul_replace_name()
        self.soul_leave()
        return now

    def soul_enhance_enter(self):
        """
        Pages:
            in: 装备替换
            out: level-up page of the 灵子 (or breakthrough-capped 灵子 page where SOUL_CHECK hides)
        """
        for _ in self.loop(timeout=20):
            if self.appear(SOUL_CHECK):
                break
            if self.appear(SOUL_CLOSE) and not self.appear(SOUL_REPLACE_CHECK) and not self.appear(SOUL_ENHANCE):
                break
            if self.appear_then_click(SOUL_ENHANCE, interval=3):
                continue
        if self.appear(SOUL_CHECK):
            self.wait_until_stable(SOUL_CONFIRM)

    def soul_cells(self):
        return SOUL_CELLS.cells(self.device.image, self.match_multi(SOUL_MINUS, search=None))

    def soul_read(self):
        """
        Returns:
            Panel: Level and exp of the 灵子, the cells are read in the picker

        Pages:
            in: level-up page of the 灵子
        """
        level, cap = parse_level_cap(OCR_SOUL_LEVEL.ocr_single_line(self.device.image))
        exp, _, total = OCR_SOUL_EXP.ocr_single_line(self.device.image)
        uni = OCR_UNI.ocr_single_line(self.device.image)
        capped = 0 < cap <= level
        if not capped and not self.appear(SOUL_CHECK):
            lock_txt = OCR_SOUL_CAP_LOCK.ocr_single_line(self.device.image)
            # 星识等级需达到40级, JP 必要星識レベル 40
            if has_any_word(lock_txt, '需达到', '等级'):
                logger.info(f'Soul breakthrough gated: {lock_txt}')
                capped = True
        logger.attr('Soul', f'Lv{level}/{cap} {exp}/{total} uni={uni} capped={capped}')
        return Panel(level=level, exp=exp, total=total, cells=[], uni=uni, capped=capped), cap

    def soul_picker_open(self):
        """
        Pages:
            in: level-up page of the 灵子
            out: its material picker

        Returns:
            bool: False when the 灵子 is breakthrough-capped (no material tray / SOUL_ADD button)
        """
        for _ in self.loop(timeout=20):
            if self.appear(SOUL_PICKER_CHECK):
                break
            if not self.appear(SOUL_CHECK) and self.appear(SOUL_CLOSE) and not self.appear(SOUL_ADD):
                logger.info('Soul is at breakthrough cap (no material picker), skip picker open')
                return False
            if self.appear_then_click(SOUL_ADD, interval=3):
                continue
        if not self.appear(SOUL_PICKER_CHECK):
            return False
        self.wait_until_stable(SOUL_PICKER_CHECK)
        return True

    def soul_picker_close(self):
        """
        Pages:
            in: material picker
            out: level-up page of the 灵子 (or breakthrough-capped 灵子 page where SOUL_CHECK hides)
        """
        closed_settle = Timer(1.0, count=2)
        for _ in self.loop(timeout=20):
            if not self.appear(SOUL_PICKER_CHECK):
                if self.appear(SOUL_CHECK):
                    break
                if self.appear(SOUL_CLOSE):
                    closed_settle.start()
                    if closed_settle.reached():
                        break
                    continue
            else:
                closed_settle.clear()
                if self.get_interval_timer(SOUL_PICKER_CLOSE, interval=2).reached():
                    self.device.click(SOUL_PICKER_CLOSE)
                    self.interval_reset(SOUL_PICKER_CLOSE, interval=2)
                continue

    def soul_confirm(self):
        """
        Tap 升级 until the materials are used, close SUCCESS and LEVEL UP.

        Pages:
            in: level-up page of the 灵子, materials given, picker closed
            out: level-up page of the 灵子, no material
        """
        logger.info('Soul confirm')
        clicked = False
        settle = Timer(3, count=6)
        for _ in self.loop(timeout=30):
            if self.handle_level_up_popup():
                settle.reset()
                continue
            if self.handle_popup_confirm():
                continue
            if not self.appear(SOUL_CHECK):
                # Either SUCCESS popup is showing, or the soul just reached its breakthrough cap (60/60 -> 60/70)
                if clicked and self.appear(SOUL_CLOSE):
                    if not settle.started():
                        settle.start()
                    if settle.reached():
                        break
                else:
                    settle.reset()
                continue
            # An empty first slot: the materials are used
            if not self.appear(SOUL_ADD):
                if self.appear_then_click(SOUL_CONFIRM, interval=3):
                    clicked = True
                    settle.reset()
                continue
            if not clicked:
                logger.warning('No material to confirm')
                break
            if not settle.started():
                settle.start()
            if settle.reached():
                break

    def handle_replace_back(self, left):
        """
        Back from 装备强化 or 装备替换, one tap each. A second one on a page that is about to close goes through to the
        page behind it, in the end the character page is left for the menu: it is made only if the page still stands
        after REPLACE_LEFT seconds. A frame between two pages, with the arrow and no title, counts as the page tapped.

        Args:
            left (Timer): Of the loop that calls, started with each tap

        Returns:
            bool: If tapped
        """
        page = next((check for check in (GEAR_ENHANCE_CHECK, SOUL_REPLACE_CHECK) if self.appear(check)), None)
        if page in (None, self.replace_tapped) and not left.reached():
            return False
        if not self.appear_then_click(SOUL_REPLACE_BACK, interval=2):
            return False
        self.replace_tapped = page
        left.reset()
        return True

    def soul_leave(self):
        """
        Pages:
            in: level-up page of the 灵子 or 装备替换
            out: page_character
        """
        left = Timer(REPLACE_LEFT, count=5)
        for _ in self.loop(timeout=30):
            if self.appear(CHARACTER_CHECK):
                break
            if self.handle_level_up_popup():
                continue
            if self.appear(SOUL_PICKER_CHECK):
                if self.get_interval_timer(SOUL_PICKER_CLOSE, interval=2).reached():
                    self.device.click(SOUL_PICKER_CLOSE)
                    self.interval_reset(SOUL_PICKER_CLOSE, interval=2)
                continue
            if self.appear_then_click(SOUL_CLOSE, interval=2):
                continue
            if self.handle_replace_back(left):
                continue

    def soul_stock(self, row):
        """
        Returns:
            dict[ExpItem, int]: The 星脉结晶 of the bag, read in the material picker of a 灵子 (the 升级 panel of a
                character at its cap shows none)

        Pages:
            in: Any
            out: page_character
        """
        self.soul_replace_enter(row)
        self.soul_enhance_enter()
        if not self.soul_picker_open():
            self.soul_leave()
            return {}
        self.device.screenshot()
        stock = {cell.item: cell.count for cell in self.soul_cells()}
        logger.attr('CrystalStock', {item.cn: n for item, n in stock.items()})
        self.soul_picker_close()
        self.soul_leave()
        return stock

    def soul_open(self, row, expected):
        """
        Open 装备替换 of a character for a level-up of its 灵子, and compare that with the one read before.

        Args:
            row (int): Roster row of the character
            expected (tuple | None): As soul_expected(), None: nothing to compare with

        Returns:
            bool: If it is the 灵子 of the character

        Pages:
            in: Any
            out: 装备替换 if True, page_character else
        """
        if expected is None:
            return self.soul_replace_enter(row)
        for fast in (True, False):
            self.soul_replace_enter(row, fast=fast)
            for _ in self.loop(timeout=3):
                if (self.soul_replace_read(), self.soul_replace_name()) == expected:
                    return True
            self.character_shown = None
            self.soul_leave()
        logger.warning(f'装备替换 of character {row} shows another 灵子 than {expected}, nothing is given')
        return False

    def soul_level_up(self, row, plan_fn, expected=None):
        """
        Level up the 灵子 of a character with experience items, never with other 灵子.

        Args:
            row (int): Roster row of the character
            plan_fn (callable): (Panel with the cells of the picker) -> dict[ExpItem, int], empty to stop
            expected (tuple | None): The 灵子 as read before, compared before anything is given

        Returns:
            tuple[int, int]: Level before and after, (0, 0) if there is nothing to give

        Pages:
            in: page_character
            out: page_character
        """
        if not self.soul_open(row, expected):
            return 0, 0
        self.soul_enhance_enter()
        self.device.screenshot()
        panel, cap = self.soul_read()
        before = after = panel.level
        for _ in range(4):
            if panel.capped or not panel.level:
                break
            self.soul_picker_open()
            self.device.screenshot()
            panel.cells = self.soul_cells()
            logger.attr('SoulStock', {c.item.cn: c.count for c in panel.cells})
            plan = plan_fn(panel)
            given = self.items_give(plan, self.soul_cells, SOUL_MINUS) if plan else {}
            self.soul_picker_close()
            if not given:
                break
            self.soul_confirm()
            self.device.screenshot()
            last = panel
            panel, cap = self.soul_read()
            self.spending.add(f'灵子 of character row {row}', last.level, panel.level, given, given_uni(given))
            if panel.level <= last.level:
                break
            after = panel.level
            if not self.wants_more(plan_fn, panel, last.cells, given):
                break
        self.soul_leave()
        logger.attr('SoulLevel', f'{before} -> {after}')
        return before, after
