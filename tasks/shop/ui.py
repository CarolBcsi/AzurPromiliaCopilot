"""
The goods grids of the shops that sell for a soft currency, read the same way in every shop
(ALAS module/shop/base.py ShopBase, ShopItemGrid): the cards on screen are found by their names, the ShopGoods
keywords of the shop (matched_ocr); under each name the card shows what is left of its limit
(本周限购:1/1, 永久限购:2) and its price, a card above the 星识等级 of the account says 星识等级25级解锁.
The grid is dragged (DragList) until every card was seen.

Goods of one name are told apart by the price read and the period of the limit (追忆的丝绪 for 1000, 2000 and
4000 闪亮的硬币); goods equal in all of it (纯粹忆痕 2030101 and 2030201: 3000, 永久限购 2) are the same to the
plan, the cards of a view take them in the order of the data.
"""
import re
from dataclasses import dataclass

import cv2
import numpy as np

from alasio.logger import logger

from assets.freebies.asset import SHOP_DIALOG_CLOSE
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.shop.keywords import ShopGoods
from tasks.shop.planner import Offer

# The word before 限购 says which limit it is; 本期 is the limit of a period with its countdown on the card
LIMIT_PERIODS = {'本日': 'daily', '每日': 'daily', '本周': 'weekly', '每周': 'weekly', '本月': 'monthly',
                 '本期': 'monthly', '永久': 'permanent'}
# Texts of a card besides its name: its limit line (本周限购:1/1), 星识等级25级解锁 over the picture of goods above
# the 星识等级 of the account, 已售罄 over sold-out goods
LIMIT_TEXT = '限购'
LOCK_TEXT = '解锁'
SOLD_TEXT = '售罄'
# Views of a grid read at most: 闪亮奇珍 is the longest, 111 goods in 20 rows and 5 sections, about 17 views
SCAN_VIEWS = 24


def parse_price(text):
    """
    Args:
        text (str): '3000', '2.5万', '10万', '免费'; '3000 30万' the price and the struck-through one before the
            discount (闪亮奇珍), the first is the price

    Returns:
        int: The price, 0 if free, -1 without a number
    """
    if '免费' in text:
        return 0
    text = next((token for token in text.replace(',', '').split() if re.search(r'\d', token)), '')
    res = re.search(r'(\d+(?:\.\d+)?)(万?)', text)
    if not res:
        return -1
    value = float(res.group(1))
    return int(round(value * 10000)) if res.group(2) else int(value)


def parse_limit(text):
    """
    Args:
        text (str): '本周限购:1/1' (left / limit), '永久限购:2' (left), '已售罄'

    Returns:
        tuple[str, int]: The period of the limit ('' if not read) and the purchases left, -1 if no limit is read
    """
    text = text.replace(' ', '').replace('：', ':')
    if '售罄' in text:
        return '', 0
    if '限购' not in text:
        return '', -1
    period = next((p for word, p in LIMIT_PERIODS.items() if word in text), '')
    res = re.search(r'限购:?(\d+)', text)
    return period, int(res.group(1)) if res else -1


class PriceOcr(Ocr):
    """A price, e.g. on the buy button of a dialog: "3000" -> 3000, "2.5万" -> 25000, see parse_price()"""

    def format_result(self, result):
        return parse_price(result)


class PriceBarOcr(PriceOcr):
    """
    A price or a balance on a dark bar, white, red while the currency is short. The currency icon left of the price
    is cut off (the last column of coloured pixels that are not red: its highlights read as digits, live 80 -> 580),
    the grey struck-through price before the discount (闪亮奇珍: 3000 30万) is left out: only white and red pixels
    are read.
    """

    def pre_process(self, image):
        image = image.astype(np.int16)
        high, low = image.max(axis=2), image.min(axis=2)
        red = (image[..., 0] > 100) & (image[..., 0] - image[..., 1] > 40) & (image[..., 0] - image[..., 2] > 40)
        icon = ((high - low) > 60) & (high > 100) & ~red
        columns = np.where(icon.sum(axis=0) >= 2)[0]
        if len(columns) and int(columns.max()) + 10 < image.shape[1]:
            start = int(columns.max()) + 2
            red, low = red[:, start:], low[:, start:]
        text = (low > 170) | red
        return cv2.cvtColor(np.where(text, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2RGB)


class LimitOcr(Ocr):
    """The limit line of a card, see parse_limit()"""
    OCR_REPLACE = {'cn': [
        # 本月限购:2/2 -> 本月限胞:2/2, 本目限购:2/2 (星辉重聚, a line read 8 px too high)
        ('限胞', '限购'),
        ('本目', '本月'),
    ]}


@dataclass
class ShopCard:
    goods: ShopGoods
    # The card, a tap opens its dialog (selects it in 特殊兑换)
    button: ClickButton
    # Purchases left this period, 0 when sold out, -1 without a limit (no limit line) or when not read
    left: int
    # The price read, -1 if not read
    price: int
    # Above the 星识等级 of the account
    locked: bool = False

    def __str__(self):
        state = 'locked' if self.locked else f'left {self.left}'
        return f'{self.goods.cn}({self.goods.id}) {self.price} {state}'


class ShopGrid:
    """
    Where a shop page shows its cards: the view, a card around the box of each name, the limit line, the state
    over the picture (星识等级25级解锁, 已售罄) and the price bar of the card, and the DragList that moves the grid.
    Subclasses place the parts of a card. The OCR of the whole view finds the names; the small texts of a card are
    read line by line, a detection over the view misses some of them (4 of 6 limit lines of a row of 闪亮奇珍).
    """

    def __init__(self, name, area, drag):
        """
        Args:
            name (str):
            area (tuple[int, int, int, int]): The view of the cards, a card is read when it is whole in it
            drag (DragList):
        """
        self.name = name
        self.area = area
        self.drag = drag
        self.ocr = Ocr(area, name=f'OCR_{name}')

    def card(self, box):
        """
        Args:
            box (tuple[int, int, int, int]): The name of the card

        Returns:
            tuple[int, int, int, int]: The card
        """
        raise NotImplementedError

    def limits(self, box, card):
        """
        Returns:
            list[tuple[int, int, int, int]]: Where the limit line may be, the most common place first
        """
        raise NotImplementedError

    def state(self, box, card):
        """
        Returns:
            tuple[int, int, int, int] | None: Where a card says 星识等级25级解锁 or 已售罄, None if it never does
        """
        return None

    def price(self, box, card):
        raise NotImplementedError

    def inside(self, card):
        """If the card is whole in the view"""
        x1, y1, x2, y2 = self.area
        return card[0] >= x1 - 4 and card[1] >= y1 - 4 and card[2] <= x2 + 4 and card[3] <= y2 + 4


class CardGrid(ShopGrid):
    """
    Cards 152 px wide with the name right-aligned above the price bar (商城 exchanges, 闪亮奇珍): the picture and
    the limit line above the name, the price bar under it. The limit line sits 21 px above the name under a
    countdown (本期限购 of the monthly goods; all goods of the 商城), else 29 px.
    """

    def __init__(self, name, area, drag, countdown=True):
        """
        Args:
            countdown (bool): If most cards show a countdown
        """
        super().__init__(name, area, drag)
        self.countdown = countdown

    def card(self, box):
        x2, y1 = box[2] + 8, box[1]
        return x2 - 152, y1 - 158, x2, y1 + 70

    def limits(self, box, card):
        low = card[0] + 8, box[1] - 21, card[2] - 4, box[1]
        high = card[0] + 8, box[1] - 29, card[2] - 4, box[1] - 8
        return [low, high] if self.countdown else [high, low]

    def state(self, box, card):
        return card[0] + 4, box[1] - 72, card[2] - 4, box[1] - 38

    def price(self, box, card):
        return card[0] + 2, box[1] + 36, card[2] - 2, box[1] + 66


class PanelGrid(ShopGrid):
    """
    Cards 136 px wide with the name centred at the top (特殊兑换): the picture, the limit pill and the price bar
    under the name. A tap selects the card for the purchase panel at the side.
    """

    def card(self, box):
        x = (box[0] + box[2]) // 2
        return x - 68, box[1] - 8, x + 68, box[1] + 180

    def limits(self, box, card):
        return [(card[0] + 8, box[1] + 104, card[2] - 8, box[1] + 134)]

    def price(self, box, card):
        return card[0] + 8, box[1] + 150, card[2] - 8, box[1] + 180


def reading_order(results, tolerance=20):
    """
    Args:
        results (list[BoxedResult]):
        tolerance (int): Boxes whose tops are this close are on one row

    Returns:
        list[BoxedResult]: Row by row from the top, left to right
    """
    rows = []
    for result in sorted(results, key=lambda r: r.box[1]):
        if rows and result.box[1] - rows[-1][0].box[1] <= tolerance:
            rows[-1].append(result)
        else:
            rows.append([result])
    return [r for row in rows for r in sorted(row, key=lambda r: r.box[0])]


def match_goods(keyword, candidates, price, period, left, taken):
    """
    The goods of a card among those of its name.

    Args:
        keyword (ShopGoods): What its name matched
        candidates (list[ShopGoods]): Goods of the shop
        price (int): The price read, -1 if not read
        period (str): The period of the limit line, '' if not read
        left (int): Purchases left read, -1 without a limit line
        taken (dict[tuple, int]): Cards of the view so far by group of equal goods, the next one takes the next

    Returns:
        ShopGoods:
    """
    same = [g for g in candidates if g.cn == keyword.cn] or [keyword]
    # one after the other, each on what the one before left
    rules = []
    if price >= 0:
        rules.append(lambda g: g.price == price)
    if period:
        rules.append(lambda g: g.period == period)
    if left < 0 and not period:
        rules.append(lambda g: g.limit < 0)
    for rule in rules:
        narrow = [g for g in same if rule(g)]
        if narrow:
            same = narrow
    same = tuple(sorted(same, key=lambda g: (g.order, g.id)))
    index = taken.get(same, 0)
    taken[same] = index + 1
    return same[min(index, len(same) - 1)]


class ShopUI(UI):
    def ui_additional(self):
        if super().ui_additional():
            return True
        # the dialog of a card, left open by a run that stopped, hides the page under it
        if self.appear_then_click(SHOP_DIALOG_CLOSE, interval=2):
            return True
        return False

    def shop_cards(self, grid, candidates):
        """
        The cards whole in view.

        Args:
            grid (ShopGrid):
            candidates (list[ShopGoods]): Goods of the shop(s) of the page

        Returns:
            list[ShopCard]: Row by row from the top, left to right
        """
        image = self.device.image
        names = grid.ocr.matched_ocr(image, ShopGoods, candidates=candidates)
        cards = []
        taken = {}
        for result in reading_order(names):
            box = result.box
            card = grid.card(box)
            if not grid.inside(card):
                continue
            period, left = '', -1
            for area in grid.limits(box, card):
                text = LimitOcr(area, name='OCR_SHOP_LIMIT').ocr_single_line(image)
                if LIMIT_TEXT in text:
                    period, left = parse_limit(text)
                    break
            state = grid.state(box, card)
            state = Ocr(state, name='OCR_SHOP_STATE').ocr_single_line(image) if state is not None else ''
            if SOLD_TEXT in state:
                left = 0
            price = PriceBarOcr(grid.price(box, card), name='OCR_SHOP_PRICE').ocr_single_line(image)
            goods = match_goods(result.matched_keyword, candidates, price, period, left, taken)
            cards.append(ShopCard(goods=goods, button=ClickButton(card, name=f'SHOP_CARD_{goods.id}'),
                                  left=left, price=price, locked=LOCK_TEXT in state))
        logger.attr(grid.name, ', '.join(str(c) for c in cards) or 'no card')
        return cards

    def shop_settle(self, grid):
        """The cards fade in with the page and after a tab, read them once they stand still"""
        self.wait_until_stable(ClickButton(grid.area, name=grid.name))

    def shop_scan(self, grid, candidates, wanted=None):
        """
        Every card of the grid: read the view, drag on until the grid stops moving.

        Args:
            grid (ShopGrid):
            candidates (list[ShopGoods]):
            wanted (list[ShopGoods]): The scan ends once these were seen, e.g. the goods the filter may buy;
                None for every candidate

        Returns:
            dict[ShopGoods, ShopCard]: In the order seen

        Pages:
            in: the page of the grid
            out: the page of the grid, at its end
        """
        logger.hr(f'Shop scan {grid.name}', level=3)
        if wanted is None:
            wanted = candidates
        # a grid stays where it was left, a tab opened again does not move it back (live: a scan from the end of
        # 危机讨伐 saw only its last goods and the plan spent everything on them)
        self.shop_settle(grid)
        grid.drag.drag_to_start(self)
        seen = {}
        stays = 0
        for _ in range(SCAN_VIEWS):
            if stays == 0:
                for card in self.shop_cards(grid, candidates):
                    # a limit line misread in one view is read in the next (live: 潜能训练补给 left -1, then 5)
                    if card.goods not in seen or (seen[card.goods].left < 0 <= card.left):
                        seen[card.goods] = card
            if all(goods in seen for goods in wanted):
                logger.info('Every goods that may be bought is seen')
                break
            if grid.drag.drag(self):
                stays = 0
            else:
                # the end, or a drag the game missed
                stays += 1
                if stays >= 2:
                    break
        missing = [g for g in candidates if g not in seen]
        if missing:
            logger.info(f'Not on the page: {", ".join(f"{g.cn}({g.id})" for g in missing)}')
        return seen

    def shop_find(self, grid, goods, candidates, forward=False):
        """
        The card of some goods, dragging the grid until it is whole in view.

        Args:
            grid (ShopGrid):
            goods (ShopGoods):
            candidates (list[ShopGoods]):
            forward (bool): Where to look first, towards the end of the grid or (False) its start

        Returns:
            ShopCard | None:
        """

        def find():
            for card in self.shop_cards(grid, candidates):
                if card.goods == goods or same_goods(card.goods, goods):
                    return card
            return None

        card = find()
        if card is None:
            card = grid.drag.insight(self, find, forward=forward)
        if card is None:
            card = grid.drag.insight(self, find, forward=not forward)
        if card is None:
            logger.warning(f'{goods.cn}({goods.id}) not found')
        return card


def same_goods(a, b):
    """Goods equal for the plan: the same item for the same price under the same limit"""
    return (a.shop == b.shop and a.item == b.item and a.cost == b.cost and a.limit == b.limit
            and a.period == b.period)


def shop_offers(cards):
    """
    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()

    Returns:
        list[Offer]: The goods on sale to the account, locked ones left out
    """
    return [Offer(goods=card.goods, left=card.left) for card in cards.values() if not card.locked]
