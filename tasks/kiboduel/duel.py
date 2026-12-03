import re

from alasio.base.image.imfile import crop
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.kiboduel.asset import (
    DUEL_CARD_IN, DUEL_DEFEAT, DUEL_EDIT, DUEL_EDITOR_SAVE, DUEL_EXIT, DUEL_FORFEIT_CHECK,
    DUEL_FORFEIT_CONFIRM, DUEL_PAUSE, DUEL_SLOT_EMPTY, DUEL_START)
from module.base.button import ClickButton
from module.device.control import insert_swipe
from module.ocr.ocr import Ocr
from tasks.base.ui import UI

# The interaction rows right of the character near an NPC, the duelist's one reads 奇波对决·<name>
OCR_INTERACT = Ocr((700, 280, 1100, 470), name='OCR_INTERACT')
DUEL_INTERACT = '奇波对决'
# The button of the prep page reads 编成8只奇波开启对决 until the team has 8 kibo
OCR_DUEL_START = Ocr((500, 662, 790, 698), name='OCR_DUEL_START')
# Kibo box of the team editor: 4 columns of cards, the level "Lv.N" at the top of each card
OCR_DUEL_BOX = Ocr((28, 95, 425, 610), name='OCR_DUEL_BOX')
BOX_COLUMNS = (80, 177, 273, 370)
BOX_ROW_TOP = 118
BOX_ROW_PITCH = 129
BOX_ROWS = 4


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


class KiboDuelUI(UI):
    def duel_talk(self):
        """
        Start the conversation with the duelist standing next to the character.

        Returns:
            bool: If the prep page opened

        Pages:
            in: page_main, next to the duelist
            out: the duel prep page
        """
        logger.hr('Duel talk', level=2)
        timer = Timer(3, count=3)
        for _ in self.loop(timeout=30):
            if self.appear(DUEL_EDIT):
                return True
            if not self.is_in_main():
                # VS splash between the world and the prep page
                continue
            if timer.reached():
                rows = [r for r in OCR_INTERACT.detect_and_ocr(self.device.image) if DUEL_INTERACT in r.ocr_text]
                if rows:
                    logger.info(f'Duel interaction: {rows[0].ocr_text}')
                    self.device.click(rows[0].button)
                    timer.reset()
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
                if not empty.started():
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
            # The card settles into the slot
            settle = Timer(1.5, count=2).start()
            for _ in self.loop():
                if settle.reached():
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
            out: the result page DUEL DEFEAT
        """
        logger.hr('Duel forfeit', level=2)
        for _ in self.loop(timeout=90):
            if self.appear(DUEL_DEFEAT):
                return True
            # Only the dialog 是否放弃对决？ is confirmed
            if self.appear(DUEL_FORFEIT_CHECK) and self.appear_then_click(DUEL_FORFEIT_CONFIRM, interval=3):
                continue
            if self.appear_then_click(DUEL_PAUSE, interval=3):
                continue
        return False

    def duel_exit(self):
        """
        Pages:
            in: the result page of the duel
            out: page_main
        """
        for _ in self.loop(timeout=120):
            if self.is_in_main():
                break
            if self.appear_then_click(DUEL_EXIT, interval=3):
                continue
