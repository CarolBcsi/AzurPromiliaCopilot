"""
What KiboGrow and its 潜能训练 read alike: the kibo on 奇波喂食, the list of its fruits, the tip of a material, a kibo
of 奇波小屋 by its score.
"""
from collections import namedtuple
from typing import Iterable, List

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_BACK
from assets.base.popup.asset import POPUP_CONFIRM
from assets.grow.kibo.asset import FEED_BUTTON, FEED_CHECK, FEED_CONFIRM, FRUIT_MINUS
from assets.kibo_grow.asset import ITEM_TIP
from module.base.button import ClickButton
from module.base.lang import game_lang
from module.base.words import new_kanji, variants
from module.exception import GameStuckError
from module.ocr.ocr import Digit, Ocr
from module.ui.draggable_list import DragList
from tasks.grow.kibo import OCR_FEED_LEVEL, GrowKibo, kibo_by_label
from tasks.kibo.box_inspector import kibo_panel_score, kibo_slot_is_selected

# 奇波喂食: score of the kibo
OCR_FEED_SCORE = Digit((942, 142, 1002, 164), name='OCR_FEED_SCORE')
# Item tip: 拥有数量 and its title (尤尼)
OCR_TIP_COUNT = Digit((164, 207, 320, 229), name='OCR_TIP_COUNT')
OCR_TIP_NAME = Ocr((524, 212, 760, 246), name='OCR_TIP_NAME')
TIP_CLOSE = ClickButton((1138, 186, 1174, 222), name='TIP_CLOSE')
# 奇波小屋: the selected kibo's name
OCR_BOX_NAME = Ocr((840, 102, 1010, 128), name='OCR_BOX_NAME')
# Box grid 6 x 5, the score under each kibo
BOX_COLUMNS = tuple(125 + round(104.4 * i) for i in range(6))
BOX_ROWS = tuple(154 + round(110.75 * i) for i in range(5))
BOX_SCORES = tuple(Digit((x - 12, y - 11, x + 38, y + 11), name='OCR_BOX_SCORE') for y in BOX_ROWS for x in BOX_COLUMNS)

# The fruits of 奇波喂食: experience, 潜能 (only those the bag has), 因子, two cards a row, more than the page holds. It
# is dragged between the columns: a drag that gets lost there touches no card
FRUIT_LIST = DragList('FRUIT_LIST', (45, 95, 575, 690), drag_vector=(0.42, 0.48), drag_area=(299, 110, 311, 640),
                      far_vector=(0.6, 0.75))
OCR_FRUIT_LIST = Ocr((30, 95, 590, 700), name='OCR_FRUIT_LIST')
# More views than the list can have: 102 因子果实, 6 潜能果实 and 4 for experience are 56 rows of 123 px, a drag is 250
FRUIT_VIEWS = 40
CARD_X = (40, 314)
CARD_HEIGHT = 106

# name: as name_key() has it. x, y: the upper left corner. text: the lines of the effect
FruitCard = namedtuple('FruitCard', ('name', 'x', 'y', 'text'))


def cjk(text):
    """Text of a label without the icons OCR reads around it: CJK, the kana of a JP name and the dot of 好胜·优良."""
    for dot in '.・-—一':
        if dot != '一':
            text = (text or '').replace(dot, '·')
    return ''.join(c for c in (text or '') if '一' <= c <= '鿿' or '぀' <= c <= 'ヿ' or c in '·々')


def name_key(text):
    """The name of an item, as the game has it or as it is read, to compare the two"""
    return new_kanji(cjk(text))


def names_of(items) -> dict:
    """
    Returns:
        dict[str, list]: name_key() of what the game calls them now -> the items of that name
    """
    out, lang = {}, game_lang()
    for item in items:
        out.setdefault(name_key(item.text(lang)), []).append(item)
    return out


def cards_same(now, last) -> bool:
    """If two looks show the same cards. A name is found a pixel higher or lower"""
    return len(now) == len(last) and all(
        a._replace(y=b.y) == b and abs(a.y - b.y) <= 2 for a, b in zip(now, last))


class KiboFeed(GrowKibo):
    # 异色 or 星彩 if the name of the kibo last read on 奇波喂食 says so
    feed_look = ''

    def twice(self, read, timeout=8, same=lambda now, last: now == last):
        """
        Args:
            read (Callable): Reads the current screenshot, None if that is not clear
            timeout (int):
            same (Callable): If two looks say the same

        Returns:
            What `read` says on two looks in a row, 0.6 s apart or more, None if it says None until the time is over
        """
        last, stable = None, Timer(0.6)
        for _ in self.loop(timeout=timeout):
            now = read()
            if now is None or last is None or not same(now, last):
                last = now
                stable.reset()
                continue
            if stable.reached():
                return now
        return None

    """
    The list of the fruits
    """

    def fruits_shown(self) -> bool:
        """The label 经验果实 of FRUIT_CHECK is out of sight once the list is dragged, 确认喂食 is not"""
        return self.appear(FEED_CONFIRM) and not self.appear(POPUP_CONFIRM)

    def fruits_gone(self) -> bool:
        return self.appear(FEED_CHECK) and self.appear(FEED_BUTTON) and not self.appear(FEED_CONFIRM)

    def fruits_open(self):
        """
        Pages:
            in: 奇波喂食, tab 果实
            out: its fruits, the start of the list
        """
        for _ in self.loop(timeout=20):
            if self.fruits_shown():
                break
            if self.fruits_gone():
                self.click_interval(FEED_BUTTON, interval=3)
        self.wait_until_stable(FEED_CONFIRM)

    def fruits_close(self):
        """
        What is chosen is given back with it, nothing is fed (JP 12-11: 15 fruits).

        Pages:
            in: fruits, wherever the list stands
            out: 奇波喂食, tab 果实
        """
        for _ in self.loop(timeout=15):
            if self.fruits_gone():
                return
            if self.fruits_shown():
                self.click_interval(MENU_BACK, interval=3)
        raise GameStuckError('The fruits of 奇波喂食 do not close')

    def fruits_chosen(self) -> List[tuple]:
        """
        Returns:
            list[tuple[int, int]]: Upper left corner of the cards that are chosen: dark bar on top, minus at the corner.
                One without the other is none, now and then a look finds a minus where there is no card
        """
        out, image = [], self.device.image
        for minus in self.match_multi(FRUIT_MINUS, search=(15, 95, 600, 690)):
            x, y = (minus.area[0] + minus.area[2]) // 2, (minus.area[1] + minus.area[3]) // 2
            # The middle of a minus is 4 px right of the corner of its card and 9 px below it
            left = min(CARD_X, key=lambda column: abs(column - x))
            bar = image[max(y - 5, 0):y + 3, left + 40:left + 180].max(axis=2).mean()
            if abs(x - left - 4) <= 12 and bar < 110:
                out.append((left, y - 9))
        return out

    def fruit_is_chosen(self, card: FruitCard) -> bool:
        """If this card is chosen and no other one. The bar covers its name, the place tells which one it is"""
        chosen = self.fruits_chosen()
        return len(chosen) == 1 and chosen[0][0] == card.x and abs(chosen[0][1] - card.y) <= 6

    def fruits_parse(self, names: Iterable[str]) -> List[FruitCard]:
        """
        The cards on the current screenshot that have one of `names` (see names_of()) and are all in view, 2.6 s on a
        slow computer. The names tell where the cards are: how many there are above them changes with the bag.
        """
        lines = [(line.box, line.ocr_text) for line in OCR_FRUIT_LIST.detect_and_ocr(self.device.image)]
        out = []
        for (x1, y1, _, y2), text in lines:
            # The name stands 15 px right of the corner of its card, its middle 24 px below
            x, y = min(CARD_X, key=lambda column: abs(column + 15 - x1)), round((y1 + y2) / 2) - 24
            if name_key(text) not in names or abs(x1 - x - 15) > 12 or not 95 <= y <= 690 - CARD_HEIGHT:
                continue
            effect = sorted((box[1], words) for box, words in lines
                            if 0 <= box[0] - x <= 60 and 36 <= (box[1] + box[3]) / 2 - y <= 76)
            out.append(FruitCard(name_key(text), x, y, ''.join(words for _, words in effect).replace(' ', '')))
        return sorted(out, key=lambda card: (card.x, card.y))

    @staticmethod
    def fruit_button(card: FruitCard) -> ClickButton:
        """On the lines of the effect: the minus is at the corner above, the count below"""
        return ClickButton((card.x + 20, card.y + 40, card.x + 90, card.y + 72), name='FRUIT_CARD')

    """
    奇波喂食
    """

    def feed_kibo_read(self, seconds=0.6):
        """
        Args:
            seconds: All of it has to stay the same for so long

        Returns:
            tuple[KiboSpecies | None, int, int]: The kibo (species by its name), level, score

        Pages:
            in: 奇波喂食
        """
        last, stable = None, Timer(seconds, count=2).start()
        species, level, score = None, 0, 0
        for _ in self.loop(timeout=8):
            species, level, score = now = self.feed_kibo_parse()
            if now != last:
                last = now
                stable.reset()
                continue
            if species is not None and stable.reached():
                break
        logger.attr('Kibo', f'{self.feed_look}{species.cn if species else None} Lv{level} score {score}')
        return species, level, score

    def feed_kibo_parse(self):
        """
        Returns:
            tuple[KiboSpecies | None, int, int]: The kibo on the current screenshot, level, score
        """
        image = self.device.image
        species, self.feed_look = self.feed_label()
        return species, OCR_FEED_LEVEL.ocr_single_line(image), OCR_FEED_SCORE.ocr_single_line(image)

    def tip_parse(self, name):
        """
        Returns:
            int: Owned count of the item tip on the current screenshot, 0 if it is not `name` or not read
        """
        image = self.device.image
        if cjk(OCR_TIP_NAME.ocr_single_line(image)) not in variants(name):
            return 0
        return OCR_TIP_COUNT.ocr_single_line(image)

    def tip_count(self, button, name):
        """
        Owned count of the material behind `button`, from its item tip, if the tip is `name`.

        Returns:
            int: 0 if it is another item or not read
        """
        return self.tip_look(button, lambda: self.tip_parse(name)) or 0

    def tip_name(self, button):
        """
        Returns:
            str: Name of the material behind `button`, from its item tip, '' if there is none or it is not read
        """
        return self.tip_look(button, lambda: cjk(OCR_TIP_NAME.ocr_single_line(self.device.image))) or ''

    def tip_look(self, button, read):
        """
        Open the item tip behind `button` and close it.

        Args:
            button (ClickButton):
            read (Callable): Reads the tip on the current screenshot

        Returns:
            What it read twice in a row, None without a tip or if it did not
        """
        count, looks, done = None, [], False
        # A tap between two icons opens nothing
        for _ in self.loop(timeout=6):
            if self.appear(ITEM_TIP):
                if not done:
                    looks.append(read())
                    # The tip fades in: what two looks in a row say
                    if looks[-2:] == [looks[-1]] * 2:
                        count = looks[-1]
                    elif len(looks) < 6:
                        continue
                    done = True
                self.click_interval(TIP_CLOSE, interval=2)
                continue
            if done:
                break
            self.click_interval(button, interval=3)
        return count

    # (row, col) of the kibo box_select() went to
    box_cell = None

    def box_shows(self, species) -> int:
        """
        Returns:
            int: The score of the kibo selected, 0 if it is not read, or if it is not a `species` in the cell
                box_select() went to
        """
        image = self.device.image
        if self.box_cell is None or not kibo_slot_is_selected(image, *self.box_cell) \
                or kibo_by_label(OCR_BOX_NAME.ocr_single_line(image)) != species:
            return 0
        return kibo_panel_score(image)

    def box_shows_still(self, species) -> int:
        """
        Returns:
            int: As box_shows(), once it stays the same: a new score counts up for a moment

        Pages:
            in: page_kibo
        """
        last, still = 0, Timer(1, count=3)
        for _ in self.loop(timeout=(6, 8)):
            now = self.box_shows(species)
            if now != last:
                last = now
                still.reset()
            elif now and still.reached():
                return now
        return 0

    def box_cell_open(self, cell, score):
        """
        Select a kibo of the house on show.

        Args:
            cell (tuple[int, int]): (row, col)
            score (int): Under its sprite

        Returns:
            KiboSpecies | None: Whose panel it is, once cell, score and name stay the same: the panel of the one before
                stays for a moment. None if not read
        """
        row, col = cell
        x, y = BOX_COLUMNS[col], BOX_ROWS[row] - 40
        button = ClickButton((x - 30, y - 30, x + 30, y + 30), name=f'BOX_CELL_{row * 6 + col}')
        last, still = None, Timer(1, count=3)
        for _ in self.loop(timeout=(10, 8)):
            image, now = self.device.image, None
            if not kibo_slot_is_selected(image, row, col):
                self.click_interval(button, interval=2)
            elif kibo_panel_score(image) == score:
                now = kibo_by_label(OCR_BOX_NAME.ocr_single_line(image))
            if now is None or now != last:
                last = now
                still.reset()
            elif still.reached():
                return now
        return None

    def box_select(self, species, score):
        """
        Select the kibo of `score` (its score under the sprite) in the box on show and check its name. Several can have
        the score: none is selected for sure if two of them are of the species, or if one of them is not read.

        Returns:
            bool: If selected
        """
        self.box_cell = None
        if not score:
            # Not read: an empty cell has no number either
            return False
        image = self.device.image
        cells = [divmod(index, 6) for index, ocr in enumerate(BOX_SCORES) if ocr.ocr_single_line(image) == score]
        shown = {cell: self.box_cell_open(cell, score) for cell in cells}
        right = [cell for cell, who in shown.items() if who == species]
        if not right:
            logger.warning(f'No kibo of score {score} in the box')
            return False
        if len(right) > 1 or None in shown.values():
            logger.warning(f'{len(cells)} kibo of score {score} in the box, not sure which one is the {species.cn}')
            return False
        if right != cells[-1:] and self.box_cell_open(right[0], score) != species:
            logger.warning(f'The {species.cn} of score {score} was not selected')
            return False
        self.box_cell = right[0]
        return True
