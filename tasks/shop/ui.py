"""
The goods grids of the shops that sell for a soft currency, read the same way in every shop
(ALAS module/shop/base.py ShopBase, ShopItemGrid): the cards on screen are found by their names, the ShopGoods
keywords of the shop (detect_and_ocr); under each name the card shows what is left of its limit
(本周限购:1/1, 永久限购:2) and its price, a card above the 星识等级 of the account says 星识等级25级解锁.
The grid is dragged (DragList) until every wanted card or section was seen.

Goods of one name are told apart by the price read and the period of the limit (追忆的丝绪 for 1000, 2000 and
4000 闪亮的硬币); goods equal in all of it (纯粹忆痕 2030101 and 2030201: 3000, 永久限购 2) are the same to the
plan, the cards of a view take them in the order of the data.
"""
import difflib
import re
from dataclasses import dataclass, replace

import cv2
import numpy as np

from alasio.base.image.imfile import crop
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from assets.freebies.asset import SHOP_DIALOG_CLOSE
from assets.shop.world.asset import BATCH_BUY_OFF, BATCH_BUY_ON
from module.base.button import ClickButton
from module.base.number import AMOUNT, scale
from module.ocr.ocr import Ocr, OcrResultButton, to_halfwidth
from module.ui.draggable_list import VIEW_PLAIN, view_edges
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
# A lock that names what to do without 解锁 (花会缘结之约4种结局) is told by the text of its goods, read this alike
LOCK_SIMILAR = 0.7
# Views of a grid read at most: 闪亮奇珍 is the longest, 111 goods in 20 rows and 5 sections, about 17 views
SCAN_VIEWS = 24
# px the way of a drag may be measured wrong, shop_go() ends with a card this far inside of the view
PLACE_ERROR = 20
# Goods seen where the scan saw them, that many tell where the grid is
PLACE_VOTES = 2
# Moves of shop_go(). 特殊兑换 follows the finger only half of its way and its rows look alike, so a move ends short
GO_TRIES = 4
# What two views of a grid share is this long at least, a whole row of cards, and this alike. 闪亮奇珍 recorded live
# (2026-12-23): 0.954 and more after a drag, which leaves 256 px; the rows of 星结卡, one like the other, 0.888, and
# 0.925 over half a row
VIEW_OVERLAP = 240
VIEW_OVERLAP_SIMILARITY = 0.92
# Unlocked, unsold card pictures sit over a light halo (mean >= 157, p95 >= 246); locked/sold dim below 108/203
_STATE_BRIGHT_MEAN = 135.0
_STATE_BRIGHT_P95 = 225.0


# The texts of the cards in JP, said in CN: the rest of this module reads CN. Every JP form of a limit line is there
# (the words table of the game, and 今週残り:20 of the 闪亮奇珍 cards, JP 12-18)
_SHOP_JP = (
    # with the brackets of the OCR as well, which come half-width (to_halfwidth)
    ('購入制限（通算）', '永久限购'), ('購入制限(通算)', '永久限购'), ('通算購入制限', '永久限购'),
    ('累計購入制限', '永久限购'),
    ('本日の購入制限', '本日限购'), ('今日の購入制限', '本日限购'), ('今週の購入制限', '本周限购'),
    ('毎週購入制限', '本周限购'), ('今月の購入制限', '本月限购'), ('毎月購入制限', '本月限购'),
    ('今期の購入制限', '本期限购'), ('今週残り', '本周限购'), ('週残り', '本周限购'),
    ('本日残り', '本日限购'), ('今日残り', '本日限购'), ('今月残り', '本月限购'), ('購入制限', '限购'),
    ('無料', '免费'), ('解放', '解锁'),
    ('売り切れ', '售罄'), ('完売', '售罄'), ('売切', '售罄'), ('品切れ', '售罄'),
    # the shop of an event says it this way
    ('受取済み', '售罄'), ('已领取', '售罄'),
)
# 期間限定：3 is 本期限购：3, the line of a card with the number left alone (ui_shop_monthly_refresh_first_skip2).
# Without a number the same word is a badge or a tab, 限时
_LIMITED_JP = re.compile(r'期間限定(?=\s*[:：]?\s*\d)')


def batch_buy_off(main):
    """
    Turn 批量购买 off, the switch every NPC shop has at its foot. While it is on, a card that was tapped stays selected
    and 全部购买 pays for all of them: two packs that were looked at and not bought made each one after them too
    expensive (a player's log, 12-29, 1 kind of 9 bought). Off, a tap on a card puts the last one away.

    Args:
        main (ModuleBase):

    Returns:
        bool: If it is off

    Pages:
        in: an NPC shop, it may still fade in
        out: the same
    """
    for _ in main.loop(skip_first=False, timeout=5):
        if main.appear(BATCH_BUY_OFF):
            return True
        if main.appear_then_click(BATCH_BUY_ON, interval=2):
            logger.info('Turn 批量购买 off')
    logger.warning('批量购买 is not off, cards that were tapped may stay selected')
    return False


def shop_cn(text):
    """
    Args:
        text (str): OCR text of a card of the shop, in any language of the game

    Returns:
        str: The same with the JP words of a limit, a lock, a sold out and a free price in CN
    """
    text = _LIMITED_JP.sub('本期限购', text)
    for jp, cn in _SHOP_JP:
        text = text.replace(jp, cn)
    return text


def _price_amount(text):
    """
    Returns:
        re.Match | None: The first amount of a price, see parse_price()
    """
    text = next((token for token in shop_cn(text).replace(',', '').split() if re.search(r'\d', token)), '')
    return re.search(AMOUNT, text)


def parse_price(text):
    """
    Args:
        text (str): '3000', '2.5万', '10万', '免费'; '3000 30万' the price and the struck-through one before the
            discount (闪亮奇珍), the first is the price

    Returns:
        int: The price, 0 if free, -1 without a number
    """
    if '免费' in shop_cn(text):
        return 0
    res = _price_amount(text)
    if not res:
        return -1
    return int(round(float(res.group(1)) * scale(res.group(2))))


def price_step(text):
    """
    Returns:
        int: How much a price as shown may leave out: 1000 for 2.9万, 1 (nothing) for 29700
    """
    res = _price_amount(text)
    return max(scale(res.group(2)) // 10 ** len(res.group(1).partition('.')[2]), 1) if res else 1


def parse_limit(text):
    """
    Args:
        text (str): '本周限购:1/1' (left / limit), '永久限购:2' (left), '已售罄'

    Returns:
        tuple[str, int]: The period of the limit ('' if not read) and the purchases left, -1 if no limit is read
    """
    text = shop_cn(text).replace(' ', '').replace('：', ':')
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


def _boxes_in(det_results, area, pad_x=4, pad_y=2):
    x1, y1, x2, y2 = area[0] - pad_x, area[1] - pad_y, area[2] + pad_x, area[3] + pad_y
    hits = [r for r in det_results if x1 <= (r.box[0] + r.box[2]) * 0.5 <= x2
            and y1 <= (r.box[1] + r.box[3]) * 0.5 <= y2]
    hits.sort(key=lambda r: r.box[0])
    return hits


def _apply_limit_replace(text):
    text = shop_cn(to_halfwidth(text)).strip()
    for pat, rep in LimitOcr.OCR_REPLACE['cn']:
        text = re.sub(pat, rep, text)
    return text


def _det_limit(det_results, limit_areas):
    """Try parsing a limit line from already-detected grid boxes before cropping."""
    for area in limit_areas:
        boxes = _boxes_in(det_results, area, pad_x=4, pad_y=1)
        if not boxes:
            continue
        text = _apply_limit_replace(' '.join(r.ocr_text for r in boxes))
        if LIMIT_TEXT in text:
            period, left = parse_limit(text)
            if left >= 0 and (period or SOLD_TEXT in text):
                return period, left
    return None


def _is_bright_empty(image, area):
    patch = crop(image, area, copy=False)
    if patch.size == 0:
        return False
    gray = patch.mean(axis=2)
    return float(gray.mean()) >= _STATE_BRIGHT_MEAN and float(np.percentile(gray, 95)) >= _STATE_BRIGHT_P95


def _det_state(det_results, image, state_area):
    """Reuse grid detections or bright-background check for card state, falling back to single-line OCR."""
    if state_area is None:
        return ''
    boxes = _boxes_in(det_results, state_area, pad_x=4, pad_y=4)
    if boxes:
        text = shop_cn(' '.join(r.ocr_text for r in boxes))
        if LOCK_TEXT in text or SOLD_TEXT in text:
            return text
    if _is_bright_empty(image, state_area):
        return ''
    return shop_cn(Ocr(state_area, name='OCR_SHOP_STATE').ocr_single_line(image))


def lock_read(state, goods):
    """
    Args:
        state (str): Text over the picture of a card, shop_cn()
        goods (list[ShopGoods]): What the card may be

    Returns:
        bool: If it says what unlocks the goods
    """
    if LOCK_TEXT in state:
        return True
    if SOLD_TEXT in state:
        return False
    text = state.replace(' ', '')
    return any(difflib.SequenceMatcher(None, text, shop_cn(g.unlock_text), autojunk=False).ratio() >= LOCK_SIMILAR
               for g in goods if g.unlock)


@dataclass
class ShopCard:
    goods: ShopGoods
    # The card, a tap opens its dialog (selects it in 特殊兑换)
    button: ClickButton
    # Purchases left this period, 0 when sold out, -1 without a limit (no limit line) or when not read
    left: int
    # The price read, -1 if not read
    price: int
    # Not for sale yet: above the 星识等级 of the account, or something is to be done first (ShopGoods.unlock)
    locked: bool = False
    # Locked, but the player wants it first: the plan keeps the currency for it
    held: bool = False
    # Scan view index where the card was seen, -1 if unknown
    view: int = -1
    # Its middle in px from the start of the list, along the way the list moves, None if unknown
    place: int = None
    # Goods of the same name a sold out card may be as well: it shows no price to tell them apart
    others: tuple = ()
    # 已售罄 was read on it, not only a limit of 0
    sold_out: bool = False

    def __str__(self):
        state = 'locked' if self.locked else f'left {self.left}'
        return f'{self.goods.cn}({self.goods.id}) {self.price} {state}'


class ShopGrid:
    """
    Where a shop page shows its cards: the view, a card around the box of each name, the limit line, the state
    over the picture (星识等级25级解锁, 已售罄) and the price bar of the card, and the DragList that moves the grid.
    Subclasses place the parts of a card. The OCR of the whole view finds the names; the small texts of a card are
    reused from view detection when clear and read line by line on fallback.
    """
    # If the names are the dark texts of the page: then the other lines are read for the cards that matter only
    dark_names = False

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
    countdown (本期限购 of the monthly goods; all goods of the 商城), else 29 px. Names are dark on a light bar, dimmed
    or not; discount, countdown, limit, lock and price are light on dark.
    """

    def __init__(self, name, area, drag, countdown=True, dark_names=False):
        """
        Args:
            countdown (bool): If most cards show a countdown
            dark_names (bool): If only the lines that decide something are read, see ShopGrid. Not for a page whose
                other texts are needed as well
        """
        super().__init__(name, area, drag)
        self.countdown = countdown
        self.dark_names = dark_names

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

    def state(self, box, card):
        # 售罄 and the time to the refresh over the picture of a card sold out until its refresh (the NPC shops of
        # the world, live 2026-12-17); a permanent limit sold out leaves the grid
        return card[0] + 8, box[1] + 40, card[2] - 8, box[1] + 100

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
    The goods of a card among those of its name, see match_card().
    """
    return match_card(keyword, candidates, price, period, left, taken)[0]


def match_card(keyword, candidates, price, period, left, taken):
    """
    The goods of a card among those of its name, and those it may be as well if it is sold out: 已售罄 hides the price.

    Args:
        keyword (ShopGoods): What its name matched
        candidates (list[ShopGoods]): Goods of the shop
        price (int): The price read, -1 if not read
        period (str): The period of the limit line, '' if not read
        left (int): Purchases left read, -1 without a limit line
        taken (dict[tuple, int]): Cards of the view so far by group of equal goods, the next one takes the next

    Returns:
        tuple[ShopGoods, tuple[ShopGoods, ...]]:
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
    goods = same[min(index, len(same) - 1)]
    if left == 0 and price < 0:
        return goods, tuple(g for g in same if g != goods and not same_goods(g, goods))
    return goods, ()


def views_overlap(before, after, vertical=True):
    """
    Whether nothing between two views of a grid was missed: the end of the first one is the start of the second. Rows of
    cards look alike, so the distance DragList measures is no proof: with a row skipped it finds one in every case.

    Args:
        before (np.ndarray): Crop of the grid
        after (np.ndarray): The same crop, the grid as far on as it may be
        vertical (bool): If the grid moves up and down

    Returns:
        bool: False if they share nothing, or too little to be sure
    """
    # The list rests between two pixels as well, half a pixel off sharp edges have little in common (live: 0.757 without
    # this, 0.956 with it)
    before, after = ((e[:-2] + 2 * e[1:-1] + e[2:]) / 4 for e in (view_edges(before, vertical),
                                                                 view_edges(after, vertical)))
    after = after[:-1]
    length = len(after)
    for part in (0, 0.25, 0.5, 0.75):
        moved = (1 - part) * before[:-1] + part * before[1:]
        for distance in range(length - VIEW_OVERLAP + 1):
            a, b = moved[distance:], after[:length - distance]
            power = np.sqrt(np.vdot(a, a) * np.vdot(b, b))
            if power > VIEW_PLAIN ** 2 * a.size and np.vdot(a, b) >= VIEW_OVERLAP_SIMILARITY * power:
                return True
    return False


def shop_place(grid, card):
    """
    Args:
        grid (ShopGrid):
        card (ShopCard): Whole in view

    Returns:
        int | None: ShopCard.place, None if nobody knows where the view is
    """
    if grid.drag.offset is None or card.button is None:
        return None
    axis = 1 if grid.drag.vertical else 0
    area = card.button.area
    return grid.drag.offset + (area[axis] + area[axis + 2]) // 2 - grid.area[axis]


def grid_offset(view, known, offset=None):
    """
    Where a grid is, by the names of the goods in view: rows of one height look alike, their goods do not.

    Args:
        view (list[tuple[str, int, int]]): ShopUI._shop_view, the names in view and the middles of their cards in the
            grid, across the way it moves and along it
        known (list[tuple[str, int, int]]): The same of goods seen before, along the way from the start of the grid
        offset (int | None): Where it is by the way of the finger. It stands if two names agree, and tells one place
            from another that as many names tell

    Returns:
        int | None: DragList.offset, None if the names do not tell
    """
    # The same name may be there twice (涌动的灵粹 for two currencies), so one name is not enough
    pairs = [(place - along, index) for index, (name, across, along) in enumerate(view)
             for name_, across_, place in known if name == name_ and abs(across - across_) <= PLACE_ERROR]

    def voters(at):
        return len({index for shift, index in pairs if abs(shift - at) <= PLACE_ERROR})

    if offset is not None and voters(offset) >= PLACE_VOTES:
        return offset
    votes = {shift: voters(shift) for shift, _ in pairs}
    best = max(votes.values(), default=0)
    if best < PLACE_VOTES:
        return None
    places = [shift for shift, count in votes.items() if count == best]
    if offset is not None:
        return max(min(places, key=lambda shift: abs(shift - offset)), 0)
    if max(places) - min(places) > 2 * PLACE_ERROR:
        return None
    return max(sorted(places)[len(places) // 2], 0)


class ShopUI(UI):
    # The last view that was read: its screenshot, the grid, and the names in it with their cards. Cut cards count as
    # well: a view of 特殊兑换 is two rows high, after a drag it often shares no whole one with the view before
    _shop_view = (None, None, ())
    # The goods of the last shop_scan() and where they are, `known` of grid_offset()
    _shop_map = ()
    # Of the last shop_scan(): the goods in each view, and how many views may not go on where the one before ended
    _shop_scan_views = ()
    _shop_scan_gaps = 0
    # DragList.offset where it ended, the furthest the grid is known to go. None if not known
    _shop_scan_reach = None

    def ui_additional(self):
        if super().ui_additional():
            return True
        # the dialog of a card, left open by a run that stopped, hides the page under it
        if self.appear_then_click(SHOP_DIALOG_CLOSE, interval=2):
            return True
        return False

    def _read_cards(self, grid, candidates, wanted_names=None, skip_goods=None, read_unique_price=True):
        """
        Read cards whole in view, optionally skipping non-wanted names, already-seen unique cards,
        and PriceBarOcr on unique-name cards.

        Returns:
            tuple[list[ShopCard], list[ShopGoods]]: (cards, matched keywords inside view)
        """
        image = self.device.image
        lines = None
        cache = getattr(self, '_shop_det_cache', None)
        if cache is None or cache[0] != grid.name or cache[1] is not image:
            found = grid.ocr.text_lines(image) if grid.dark_names else grid.ocr.detect_and_ocr(image)
            cache = self._shop_det_cache = (grid.name, image, found)
        if grid.dark_names:
            lines = cache[2]
            det_results = lines.read(lambda line: line.dark)
        else:
            det_results = cache[2]
        names = []
        for result in det_results:
            keyword = grid.ocr._match_result(result.ocr_text, [ShopGoods], candidates=candidates)
            if keyword is not None:
                names.append(OcrResultButton(result, keyword))
        logger.attr(f'{grid.ocr.name} matched', [str(r.matched_keyword) for r in names])

        by_name = {}
        for g in candidates:
            by_name.setdefault(g.cn, []).append(g)

        def seen_before(keyword):
            same = by_name.get(keyword.cn, [])
            if skip_goods is None or len(same) != 1:
                return None
            prev = skip_goods.get(same[0])
            return prev if prev is not None and prev.left >= 0 else None

        inside = [result for result in reading_order(names) if grid.inside(grid.card(result.box))]
        matched_keywords = [result.matched_keyword for result in inside]
        self._shop_view = (image, grid, [(result.matched_keyword.cn, grid.card(result.box)) for result in names])
        wanted = [result for result in inside if wanted_names is None or result.matched_keyword.cn in wanted_names]
        if lines is not None:
            # The limit and the state of the cards that matter
            areas = []
            for result in wanted:
                if seen_before(result.matched_keyword) is None:
                    card = grid.card(result.box)
                    areas += [*grid.limits(result.box, card), grid.state(result.box, card)]
            det_results = lines.read(lambda line: any(_boxes_in([line], area, pad_y=4) for area in areas if area))

        cards = []
        settled = []
        taken = {}
        for result in wanted:
            box = result.box
            card = grid.card(box)
            keyword = result.matched_keyword
            same = by_name.get(keyword.cn, [])
            prev = seen_before(keyword)
            if prev is not None:
                cand = same[0]
                cards.append(ShopCard(goods=cand, button=ClickButton(card, name=f'SHOP_CARD_{cand.id}'),
                                      left=prev.left, price=prev.price, locked=prev.locked, view=prev.view,
                                      sold_out=prev.sold_out))
                continue

            limit_areas = grid.limits(box, card)
            det_limit = _det_limit(det_results, limit_areas)
            if det_limit is not None:
                period, left = det_limit
            else:
                period, left = '', -1
                for area in limit_areas:
                    text = shop_cn(LimitOcr(area, name='OCR_SHOP_LIMIT').ocr_single_line(image))
                    if LIMIT_TEXT in text:
                        period, left = parse_limit(text)
                        break

            state = _det_state(det_results, image, grid.state(box, card))
            sold_out = SOLD_TEXT in state
            if sold_out:
                left = 0
            locked = lock_read(state, same or [keyword])
            if sold_out and len(same) > 1:
                # 已售罄 hides the price, a number read there would tell the wrong one of the name
                price = -1
            elif not read_unique_price and (len(same) == 1 or locked):
                price = -1 if locked else same[0].price
            else:
                price = PriceBarOcr(grid.price(box, card), name='OCR_SHOP_PRICE').ocr_single_line(image)
            goods, others = match_card(keyword, candidates, price, period, left, taken)
            cards.append(ShopCard(goods=goods, button=ClickButton(card, name=f'SHOP_CARD_{goods.id}'),
                                  left=left, price=price, locked=locked, others=others, sold_out=sold_out))
        for card in [card for card in cards if card.others]:
            # both tiers of a name sold out, side by side: no doubt is left which one is. A name found twice on one card
            # is one card
            same = {card.goods, *card.others}
            group = [c for c in cards if c.left == 0 and {c.goods, *c.others} == same]
            places = []
            for c in group:
                x1, y1, x2, y2 = c.button.area
                x, y = (x1 + x2) / 2, (y1 + y2) / 2
                if not any(a[0] < x < a[2] and a[1] < y < a[3] for a in places):
                    places.append(c.button.area)
            if same <= {c.goods for c in group} and len(places) >= len(same):
                settled.append(card)
        for card in settled:
            card.others = ()
        logger.attr(grid.name, ', '.join(str(c) for c in cards) or 'no card')
        return cards, matched_keywords

    def shop_cards(self, grid, candidates, wanted_names=None, skip_goods=None, read_unique_price=True):
        """
        The cards whole in view.

        Args:
            grid (ShopGrid):
            candidates (list[ShopGoods]): Goods of the shop(s) of the page
            wanted_names (set[str] | None): If set, skip limit/state/price OCR for other card names
            skip_goods (dict[ShopGoods, ShopCard] | None): Reuse unique-name cards already read with left >= 0
            read_unique_price (bool): If False, skip PriceBarOcr for cards whose cn is unique in candidates

        Returns:
            list[ShopCard]: Row by row from the top, left to right
        """
        cards, _ = self._read_cards(grid, candidates, wanted_names=wanted_names, skip_goods=skip_goods,
                                    read_unique_price=read_unique_price)
        return cards

    def shop_settle(self, grid):
        """The cards fade in with the page and after a tab, read them once they stand still"""
        self.wait_until_stable(ClickButton(grid.area, name=grid.name))

    def shop_drag_to_start(self, grid):
        """Drag backward until the grid does not move."""
        logger.info(f'{grid.drag} drag to start')
        for _ in range(SCAN_VIEWS):
            if not grid.drag.drag(self, forward=False):
                break

    def shop_insight(self, grid, find, forward=True):
        """Drag in `forward` direction and check `find()` after each view of the grid; stop at its end."""
        logger.info(f'Insight {grid.drag}, forward={forward}')
        for _ in range(SCAN_VIEWS):
            if not grid.drag.next_view(self, forward=forward):
                logger.info(f'{grid.drag} ended without a find')
                return None
            card = find()
            if card is not None:
                return card
        return None

    def shop_view(self):
        """
        Returns:
            list[tuple[str, int, int]]: The names in view as grid_offset() takes them, empty if the screenshot was not
                read
        """
        image, grid, cards = self._shop_view
        if not cards or image is not self.device.image:
            return []
        view = []
        for name, area in cards:
            x, y = ((area[axis] + area[axis + 2]) // 2 - grid.area[axis] for axis in (0, 1))
            view.append((name, x, y) if grid.drag.vertical else (name, y, x))
        return view

    def shop_locate(self, grid):
        """
        Take the place of the grid from the goods in view, if the scan saw them.

        Args:
            grid (ShopGrid): DragList.offset of it is set, and stays if the goods do not tell

        Returns:
            bool: If they tell

        Pages:
            in: the page of the grid, standing still
        """
        if not self._shop_map:
            return False
        view = self.shop_view()
        if not view:
            self.shop_names(grid)
            view = self.shop_view()
        drag = grid.drag
        offset = grid_offset(view, self._shop_map, drag.offset)
        if offset is None:
            return False
        if offset != drag.offset:
            logger.info(f'{grid.name} is at {offset} by its goods, not {drag.offset}')
            drag.offset = offset
        return True

    def shop_names(self, grid):
        """
        Returns:
            set[str]: Names of all goods whose cards are whole in view, of whatever section
        """
        everything = list(ShopGoods.instances.values())
        return {goods.cn for goods in self._read_cards(grid, everything, wanted_names=set())[1]}

    def shop_scan_start(self, grid):
        """
        Hook of shop_scan() at the start of the grid, before the first view is read
        """

    def shop_scan(self, grid, candidates, wanted=None, sections=None, until=None):
        """
        Every card of the grid: read the view, drag on until every wanted item/section is seen or the grid stops.

        Args:
            grid (ShopGrid):
            candidates (list[ShopGoods]):
            wanted (list[ShopGoods]): The scan ends once these were seen, e.g. the goods the filter may buy;
                None for every candidate
            sections (tuple[int, ...] | list[int] | None): Ordered shop section IDs; stops once a later section
                past the last wanted section enters view
            until (callable | None): (cards seen so far) -> bool, ends the scan as well

        Returns:
            dict[ShopGoods, ShopCard]: In the order seen

        Pages:
            in: the page of the grid
            out: the page of the grid, where the scan ended
        """
        logger.hr(f'Shop scan {grid.name}', level=3)
        if wanted is None:
            wanted = candidates
        wanted_names = {g.cn for g in wanted}
        section_idx = {shop_id: i for i, shop_id in enumerate(sections)} if sections else {}
        wanted_secs = [section_idx[g.shop] for g in wanted if g.shop in section_idx]
        last_section = max(wanted_secs) if wanted_secs else None

        # a grid stays where it was left, a tab opened again does not move it back (live: a scan from the end of
        # 危机讨伐 saw only its last goods and the plan spent everything on them)
        self.shop_settle(grid)
        self.shop_drag_to_start(grid)
        grid.drag.offset = 0
        self._shop_scan_reach = None
        seen = {}
        view_idx = 0
        self._shop_scan_views = views = []
        self._shop_scan_gaps = 0
        last_view = None
        self._shop_map = places = []
        last_places = []
        self.shop_scan_start(grid)
        for _ in range(SCAN_VIEWS):
            past_wanted = False
            cards, matched_keywords = self._read_cards(
                grid, candidates, wanted_names=wanted_names, skip_goods=seen, read_unique_price=False)
            in_view = self.shop_view()
            offset = grid_offset(in_view, last_places, grid.drag.offset)
            # A drag is measured one row wrong at most. Further off are the same names in the next section (星结卡)
            half = (grid.area[3] - grid.area[1] if grid.drag.vertical else grid.area[2] - grid.area[0]) // 2
            if (offset is not None and offset != grid.drag.offset
                    and (grid.drag.offset is None or abs(offset - grid.drag.offset) <= half)):
                logger.info(f'{grid.name} is at {offset} by its goods, not {grid.drag.offset}')
                grid.drag.offset = offset
            last_places = [] if grid.drag.offset is None else [
                (name, across, grid.drag.offset + along) for name, across, along in in_view]
            places += last_places
            for card in cards:
                card.place = shop_place(grid, card)
                if card.others:
                    # sold out, it is one of these: the ones not seen on sale
                    for goods in (card.goods, *card.others):
                        if goods not in seen:
                            seen[goods] = replace(card, goods=goods, view=view_idx)
                    continue
                if card.goods in seen and seen[card.goods].others:
                    # on sale after all, another one of its name was sold out
                    del seen[card.goods]
                # a limit line misread in one view is read in the next (live: 潜能训练补给 left -1, then 5)
                if card.goods not in seen or (seen[card.goods].left < 0 <= card.left):
                    card.view = view_idx
                    seen[card.goods] = card
            views.append(set(matched_keywords))
            view = self.image_crop(grid.area)
            if last_view is not None and not views_overlap(last_view, view, vertical=grid.drag.vertical):
                self._shop_scan_gaps += 1
                logger.info(f'View {view_idx} may not go on where the one before ended')
            last_view = view
            if last_section is not None:
                past_wanted = any(section_idx.get(kw.shop, -1) > last_section for kw in matched_keywords)
            if all(goods in seen and not seen[goods].others for goods in wanted):
                logger.info('Every goods that may be bought is seen')
                break
            if until is not None and until(seen):
                logger.info('The goods the plan buys and saves for are seen, stop scan')
                self._shop_scan_view = view_idx
                self._shop_scan_reach = grid.drag.offset
                return seen
            if past_wanted:
                logger.info('Reached section past wanted goods, stop scan')
                break
            if not grid.drag.next_view(self):
                break
            view_idx += 1
        self._shop_scan_view = view_idx
        self._shop_scan_reach = grid.drag.offset
        missing = [g for g in wanted if g not in seen]
        if missing:
            logger.info(f'Not on the page: {", ".join(f"{g.cn}({g.id})" for g in missing)}')
        return seen

    def shop_go(self, grid, card):
        """
        Move the grid to where the scan saw a card. Only where a move ends is read, not the way there, that takes 3 s a
        view: shop_find() looks view by view if the card is not there.

        Args:
            grid (ShopGrid):
            card (ShopCard): Of shop_scan()

        Returns:
            bool | None: If the card is further on than the middle of the view, None if it is not known

        Pages:
            in: the page of the grid
            out: the page of the grid
        """
        reach = self._shop_scan_reach
        if card.place is None or reach is None:
            return None
        drag = grid.drag
        if drag.offset is None:
            # Lost by a drag, or the page came back elsewhere after a purchase
            self.shop_late_reward()
            if not self.shop_locate(grid):
                return None
        axis = 1 if drag.vertical else 0
        length = grid.area[axis + 2] - grid.area[axis]
        # The middle of the card may be this far from the middle of the view with the card whole in it
        room = (length - (card.button.area[axis + 2] - card.button.area[axis])) // 2
        middle = card.place - length // 2
        for _ in range(GO_TRIES):
            if abs(middle - drag.offset) <= room:
                break
            self.shop_late_reward()
            # The grid ends before a card of its first or last row is in the middle, a drag on from there is one in vain
            target = min(max(middle, 0), reach)
            start = drag.offset
            logger.info(f'Go to {card.goods.cn}({card.goods.id}), from {start} to {target}')
            drag.move(self, target - start, near=room - PLACE_ERROR - abs(middle - target))
            if not self.shop_locate(grid) or drag.offset == start:
                break
        return None if drag.offset is None else middle > drag.offset

    def shop_late_reward(self):
        """The 获得 of the purchase before, come late"""
        for _ in self.loop(timeout=5):
            if not self.handle_reward() and not self.appear(GET_REWARD):
                break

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
        wanted_names = {goods.cn}

        def find():
            for card in self.shop_cards(grid, candidates, wanted_names=wanted_names, read_unique_price=False):
                # a sold out namesake is not the goods looked for (live 12-22: 清莹的星脉结晶*10 for 3000 was sold out,
                # the one for 1000 with 40 left was given up for it)
                if not card.others and (card.goods == goods or same_goods(card.goods, goods)):
                    return card
            return None

        self.shop_late_reward()
        card = find()
        if card is None:
            card = self.shop_insight(grid, find, forward=forward)
        if card is None:
            card = self.shop_insight(grid, find, forward=not forward)
        if card is None:
            logger.warning(f'{goods.cn}({goods.id}) not found')
        return card


def same_goods(a, b):
    """Goods equal for the plan: the same item for the same price under the same limit"""
    return (a.shop == b.shop and a.item == b.item and a.cost == b.cost and a.limit == b.limit
            and a.period == b.period)


def shop_offers(cards, buyable=None):
    """
    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        buyable (list[ShopGoods] | None): The goods the plan may buy, None for every card

    Returns:
        list[Offer]: The goods on sale to the account, locked ones left out unless the currency is kept for them
    """
    return [Offer(goods=card.goods, left=card.goods.limit if card.held and card.left < 0 else card.left)
            for card in cards.values()
            if (not card.locked or card.held) and (buyable is None or card.goods in buyable)]
