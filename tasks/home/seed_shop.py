"""
Seeds from 栗栗花小铺, the seed shop of the homestead, for 闪亮的硬币 (currency 103).

The coordinator's rules (2026-12-03): only seeds the farm plan needs for the next runs, within the daily limits
of the shop, never below HomeFarm.CoinReserve, at most HomeFarm.DailySpend a day; the price shown must be
闪亮的硬币 and the goods the intended seed, else nothing is bought.

The shop is an NPC in the homestead scene (plane 701001), not a page of the hub: the trip to her is the World
part of this chore.
"""
import math
import re
import time

import msgspec
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.home.scene.asset import SEED_SHOP_CHECK, SHOP_BUY, SHOP_COIN, TALK_SHOP_ROW
from module.base.button import ClickButton, get_button
from module.base.lang import game_lang
from module.base.number import REGEX_AMOUNT, scale
from module.config.config_file import ConfigFile
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Digit, Ocr
from module.ui.draggable_list import DragList
from tasks.home.keywords import HomeSeed, HomeShopGoods
from tasks.home.scene import HomeScene
from tasks.shop.ui import PriceBarOcr, parse_limit


class SeedBalanceOcr(PriceBarOcr):
    def format_result(self, result):
        """Return a lower bound on the balance and whether the display is exact."""
        match = REGEX_AMOUNT.fullmatch(result.replace(',', '').strip())
        if not match:
            return 0, False
        text, unit = match.groups()
        if not unit:
            return (int(text), True) if text.isdecimal() else (0, False)
        # Leave one unit of the displayed precision in reserve in case the UI rounded up.
        coins = super().format_result(result)
        precision = max(1, scale(unit) // 10 ** len(text.partition('.')[2]))
        return max(0, coins - precision), False

# The talk menu of 栗栗花: 家园扩建, 栗栗花小铺, 栗栗花
OCR_TALK = Ocr((735, 295, 1030, 440), name='OCR_TALK')
TALK_SHOP = '栗栗花小铺'
# The shop page: 闪亮的硬币 owned, the grid of packs (3 columns), the panel of the selected pack
OCR_SHOP_COINS = Digit((1090, 25, 1185, 52), name='OCR_SHOP_COINS')
OCR_SHOP_BALANCE = SeedBalanceOcr(OCR_SHOP_COINS.area, name='OCR_SEED_SHOP_BALANCE')
SHOP_GRID = (75, 180, 515, 610)
OCR_SHOP_GRID = Ocr(SHOP_GRID, name='OCR_SHOP_GRID')
OCR_PACK_NAME = Ocr((800, 436, 960, 462), name='OCR_PACK_NAME')
OCR_PACK_QUANTITY = Digit((990, 572, 1055, 597), name='OCR_PACK_QUANTITY')
OCR_PACK_COST = Digit((712, 648, 790, 670), name='OCR_PACK_COST')
PACK_PLUS = ClickButton((1115, 568, 1158, 600), name='PACK_PLUS')
# the interval of the taps on a card while the panel does not show its pack
SHOP_GRID_TIMER = ClickButton(SHOP_GRID, name='SHOP_GRID')
# The grid dragged by about two rows of packs, from the gap between the second and the third column: a drag that
# starts on a card does not always move it (live 2026-12-03)
SHOP_LIST = DragList('SHOP_LIST', SHOP_GRID, drag_vector=(0.6, 0.7), drag_area=(358, 240, 372, 560))
# - of the panel; "本日限购: 5", what is left to buy today
PACK_MINUS = ClickButton((888, 568, 930, 600), name='PACK_MINUS')
# (the JP badge 本日の購入制限：N is wider, it starts at x=1115)
OCR_PACK_LIMIT = Digit((1100, 435, 1245, 461), name='OCR_PACK_LIMIT')
OCR_PACK_LIMIT_TEXT = Ocr((1100, 435, 1245, 461), name='OCR_PACK_LIMIT')

SEED_SHOP = 200001
SHOP_CURRENCY = ('currency', 103)
# 栗栗花小铺 on the map of the homestead (world_markers 701301)
SEED_SHOP_PLANE = 701001
SEED_SHOP_POSITION = (-69.33, -2.98)
SEED_PURCHASE_TIMEOUT = 10


class SeedPurchase(msgspec.Struct):
    goods: int
    left: int
    packs: int
    cost: int
    started: float


class SeedShopRecord(msgspec.Struct):
    day: str
    spent: int
    pending: SeedPurchase | None = None
    exhausted: list[int] = msgspec.field(default_factory=list)


def pack_named(text, goods):
    """
    Args:
        text (str): The name of a pack as the shop shows it, normalised
        goods (HomeShopGoods):

    Returns:
        bool: If it is this pack, in the language of the game. A JP name is cut with … when long.
    """
    names = names_of(goods.cn)
    if text in names:
        return True
    if game_lang() != 'jp' or len(text) < 6:
        return False
    # cut with … in a card, or one glyph misread (…10個 as …101)
    # (the last glyph only: 金麦の種10個 is not 金麦の種1個)
    return any(name.startswith(text) or (len(text) == len(name) and text[:-1] == name[:-1])
               for name in names[1:])


def seed_packs(level=999):
    """
    Returns:
        dict[int, HomeShopGoods]: Seed item id -> the daily pack of the shop the player level unlocks
    """
    out = {}
    for goods in HomeShopGoods.instances.values():
        if goods.shop != SEED_SHOP or tuple(goods.cost[:2]) != SHOP_CURRENCY:
            continue
        if goods.refresh[:1] != (4,) or goods.item[2] <= 1 or goods.player_level > level:
            continue
        out[goods.item[1]] = goods
    return out


def plan_seed_purchase(wanted, coins, spent, reserve, cap, level=999, bought=None):
    """
    Packs to buy for the seeds the farm plan misses.

    Args:
        wanted (list[tuple[HomeSeed, int]]): Seeds the plan would plant beyond the stock, most needed first
        coins (int): 闪亮的硬币 owned
        spent (int): Coins spent on seeds today
        reserve (int): Coins never spent
        cap (int): Coins spent on seeds a day at most
        level (int): Player level, packs unlock with it
        bought (dict[int, int]): Goods id -> packs bought today, the shop shows what is left

    Returns:
        list[tuple[HomeShopGoods, int]]: (goods, packs)
    """
    bought = bought or {}
    budget = min(coins - reserve, cap - spent)
    packs = seed_packs(level)
    out = []
    for seed, amount in wanted:
        goods = packs.get(seed.seed_item)
        if goods is None or amount <= 0 or budget <= 0:
            continue
        price = goods.cost[2]
        count = min(math.ceil(amount / goods.item[2]), goods.limit - bought.get(goods.id, 0), budget // price)
        if count > 0:
            out.append((goods, count))
            budget -= count * price
    return out


def shop_seed(goods):
    """
    Returns:
        HomeSeed | None: The seed of a pack, the plain star the shop sells
    """
    return next((s for s in HomeSeed.all() if s.seed_item == goods.item[1]), None)


def seeds_wanted(plan_with_shop, stock, reserve):
    """
    Seeds a plan made as if the shop's packs were in stock would plant beyond the real stock.

    Args:
        plan_with_shop (list[tuple[HomeSeed, int]]): plan_seeds() with the stock and the daily packs of the shop
        stock (dict[HomeSeed, int]): Seeds in the warehouse
        reserve (int): Seeds kept of every kind

    Returns:
        list[tuple[HomeSeed, int]]: (seed, amount) in the order of the plan
    """
    left = {seed: max(count - reserve, 0) for seed, count in stock.items()}
    out = []
    for seed, amount in plan_with_shop:
        short = amount - left.get(seed, 0)
        left[seed] = max(left.get(seed, 0) - amount, 0)
        if short > 0:
            out.append((seed, short))
    return out


def stock_with_shop(stock, reserve, level=999):
    """
    Returns:
        dict[HomeSeed, int]: The stock plus the daily packs of the shop, the plain star the shop sells
    """
    out = dict(stock)
    for goods in seed_packs(level).values():
        seed = shop_seed(goods)
        if seed is not None:
            out[seed] = max(out.get(seed, 0), reserve) + goods.limit * goods.item[2]
    return out


class HomeSeedShop(HomeScene):
    def seed_shop_day(self):
        server = self.config.servertime
        update = self.config.HomeSeedSpend.ServerUpdate
        return server.get_last_update(update).astimezone(server.tz).date().isoformat()

    def seed_shop_record(self):
        # The dashboard includes purchases from versions before receipt accounting.
        dashboard = self.config.HomeSeedSpend
        dashboard.update()
        day = self.seed_shop_day()
        file = ConfigFile(self.config, 'seed_shop')
        if file.exists():
            try:
                record = msgspec.convert(file.load(), type=SeedShopRecord)
            except msgspec.ValidationError as error:
                logger.error(f'Cannot read seed purchase record: {error}')
                return None
            if record.spent < 0:
                logger.error('Seed purchase record has negative spending')
                return None
            if record.day == day:
                record.spent = max(record.spent, dashboard.Value)
                return record
        return SeedShopRecord(day, dashboard.Value)

    def seed_shop_save(self, record, spent, pending, exhausted_goods=None):
        # Persist the receipt and its spending together. A restart sees either the intent or the applied debit.
        exhausted = record.exhausted
        if exhausted_goods is not None and exhausted_goods not in exhausted:
            exhausted = [*exhausted, exhausted_goods]
        updated = SeedShopRecord(record.day, spent, pending, exhausted)
        try:
            ConfigFile(self.config, 'seed_shop').save(msgspec.to_builtins(updated))
        except OSError as error:
            logger.error(f'Cannot save seed purchase record: {error}')
            return False
        record.spent = spent
        record.pending = pending
        record.exhausted = exhausted
        if pending is None and record.day == self.seed_shop_day():
            self.config.HomeSeedSpend.set(spent)
        return True

    def seed_shop_open(self):
        """
        Walk to 栗栗花 and open her shop. She walks about, and her talk menu goes away when she does: a tap on it that
        opens nothing (seen live) is followed by another walk to her.

        Returns:
            bool: If the shop is open

        Pages:
            in: the homestead scene
            out: SEED_SHOP_CHECK
        """
        logger.hr('Seed shop open', level=2)
        for attempt in range(3):
            if not self.world_goto(SEED_SHOP_PLANE, SEED_SHOP_POSITION, threshold=1.5):
                logger.warning('Did not reach 栗栗花')
                continue
            tapped = None
            for _ in self.loop(skip_first=False, timeout=12):
                if self.appear(SEED_SHOP_CHECK):
                    return True
                # the shop opens about 2 s after the tap
                if tapped is not None and time.time() - tapped < 4:
                    continue
                # the row of the talk menu by its icon: her nameplate above her head reads 栗栗花小铺 too
                if self.appear(TALK_SHOP_ROW):
                    # the whole row, from where its icon matched this time
                    x1, y1, x2, y2 = get_button(TALK_SHOP_ROW).button
                    self.device.click(ClickButton((x1, y1, x1 + 280, y2), name='TALK_SHOP'))
                    tapped = time.time()
                    continue
                if tapped is not None:
                    # neither the menu nor the shop: she walked off, walk to her again
                    break
            logger.info(f'The shop did not open, try {attempt + 1}')
        logger.error('Bug: the seed shop did not open')
        self.bug_capture('seed_shop_open')
        return False

    def seed_shop_close(self):
        """
        Pages:
            in: SEED_SHOP_CHECK, maybe under a 获得 popup
            out: the homestead scene
        """
        for _ in self.loop(skip_first=False, timeout=15):
            if self.is_in_scene():
                break
            if self.handle_reward():
                continue
            if self.appear(SEED_SHOP_CHECK):
                if self.get_interval_timer(MENU_CLOSE, interval=3).reached():
                    self.device.click(MENU_CLOSE)
                    self.get_interval_timer(MENU_CLOSE, interval=3).reset()

    def seed_shop_card(self, goods):
        """
        Returns:
            ClickButton | None: The card of a pack in view, by its title (long ones end with ...)

        Pages:
            in: SEED_SHOP_CHECK
        """
        names = names_of(goods.cn)
        for result in OCR_SHOP_GRID.detect_and_ocr(self.device.image):
            raw = result.ocr_text.strip()
            truncated = raw.endswith(('.', '…'))
            text = normalize(raw.rstrip('.…'))
            # Only allow prefix matching when the title is genuinely ellipsized ('丰盈玉米种子*1...');
            # exact match otherwise so '金麦种子' (1x) never false-matches '金麦种子*10' (10x).
            if not (len(text) >= 3 and any(name.startswith(text) for name in names) if truncated else text in names):
                continue
            x1, y1, x2, y2 = result.box
            # the picture under the title; a card cut by the bottom of the grid does not count, a tap there
            # misses it (seen live)
            if y1 + 110 > SHOP_GRID[3]:
                continue
            return ClickButton((x1, y1 + 30, x2, y1 + 110), name=f'PACK_{goods.id}')
        return None

    def seed_shop_find(self, goods):
        """
        Returns:
            ClickButton | None: The card of a pack, dragged into view

        Pages:
            in: SEED_SHOP_CHECK
        """
        # down from where the grid is to its end, then back up; the drags start between two columns, so a drag that
        # does not move the grid is its end (2026-12-04 09:36: two drags down did not reach 水灵瓜 in its third row)
        for forward in (True, False):
            card = SHOP_LIST.insight(self, find=lambda: self.seed_shop_card(goods), forward=forward,
                                     skip_first_screenshot=False)
            if card is not None:
                return card
        return None

    def seed_shop_panel(self):
        """
        Returns:
            tuple[str, int, int, int]: Name, packs, cost and coins as the panel of the selected pack shows them
        """
        image = self.device.image
        return (normalize(OCR_PACK_NAME.ocr_single_line(image)), OCR_PACK_QUANTITY.ocr_single_line(image),
                OCR_PACK_COST.ocr_single_line(image), OCR_SHOP_COINS.ocr_single_line(image))

    def seed_shop_settle(self, goods, packs, timeout=6):
        """
        Read the panel until it is still and shows what the game data says it should: the name of the pack, `packs`
        of them for packs x its price. The panel slides in and counts up, a frame in between reads wrong
        ("20" as "201"), so only two equal reads in a row count; a card that is not selected yet is tapped again.

        Returns:
            tuple[str, int, int, int] | None: The settled read, None if it still disagrees after `timeout`
        """
        expected = (normalize(goods.cn), packs, packs * goods.cost[2])
        # Stepping 1 -> 19 packs at ~1s/step exceeds 6s; scale timeout cleanly with requested packs
        eff_timeout = max(timeout, 6 + packs * 1.6)
        last = None
        still = Timer(3, count=6)
        for _ in self.loop(skip_first=False, timeout=eff_timeout):
            read = self.seed_shop_panel()
            if pack_named(read[0], goods):
                # the name in the language of the game is the pack
                read = (expected[0], *read[1:])
            same = (read == last)
            if same:
                if read[:3] == expected:
                    return read
                # still, but not what was asked: the wrong card or an amount to set
                if not still.started():
                    still.start()
            else:
                still.clear()
            last = read
            if still.started() and still.reached():
                break
            if read[0] != expected[0]:
                # not selected yet: tap its card again, bringing it into view if it is not
                if self.get_interval_timer(SHOP_GRID_TIMER, interval=2).reached():
                    card = self.seed_shop_card(goods) or self.seed_shop_find(goods)
                    if card is not None:
                        self.device.click(card)
                    self.get_interval_timer(SHOP_GRID_TIMER, interval=2).reset()
            elif same and read[1] != packs:
                # still at another count: one step, then read again (a slow read took two + for one and went past)
                button = PACK_PLUS if read[1] < packs else PACK_MINUS
                if self.get_interval_timer(button, interval=0.6).reached():
                    self.device.click(button)
                    self.device.click_record_remove(button)
                    self.get_interval_timer(button, interval=0.6).reset()
        logger.error(f'Bug: the panel of {goods.cn} reads {last}, expected {expected} (name, packs, cost)')
        self.bug_capture('seed_pack')
        return None

    def seed_shop_left(self, goods, packs):
        """
        The packs of the plan, at most what the panel says is left to buy today (本日限购): the plan counts the limit
        of the data less what this config bought today, another config or the player may have bought some.

        Returns:
            int: Packs to buy

        Pages:
            in: SEED_SHOP_CHECK, the card of the pack tapped
        """
        for _ in self.loop(skip_first=False, timeout=4):
            if not pack_named(normalize(OCR_PACK_NAME.ocr_single_line(self.device.image)), goods):
                continue
            # "本日限购: 5"; none of it read keeps the plan
            text = OCR_PACK_LIMIT_TEXT.ocr_single_line(self.device.image)
            digits = re.sub(r'\D', '', text.split(':')[-1].split('：')[-1])
            if not digits:
                return packs
            left = int(digits)
            if left < packs:
                logger.info(f'{goods.cn}: {left} left to buy today, {packs} planned')
                return left
            return packs
        return packs

    def seed_shop_daily_limit(self, goods):
        if not pack_named(normalize(OCR_PACK_NAME.ocr_single_line(self.device.image)), goods):
            return None
        period, left = parse_limit(OCR_PACK_LIMIT_TEXT.ocr_single_line(self.device.image))
        if left == 0 or (period == 'daily' and 0 < left <= goods.limit):
            return left
        return None

    def seed_shop_select_limit(self, goods, card):
        badge = ''.join(r.ocr_text for r in Ocr(card.area, name='OCR_PACK_SOLD_OUT').detect_and_ocr(self.device.image))
        if '售罄' in badge or '売り切れ' in badge:
            return 0
        self.device.click(card)
        self.interval_reset(card, interval=2)
        previous = None
        for _ in self.loop(skip_first=False, timeout=4):
            left = self.seed_shop_daily_limit(goods)
            if left is not None and left == previous:
                return left
            previous = left
        logger.warning(f'Daily seed limit unreadable for {goods.cn}')
        return None

    def seed_shop_reconcile(self, record):
        purchase = record.pending
        if purchase is None:
            return True
        goods = HomeShopGoods.find_or_none(purchase.goods)
        if goods is None or not 0 < purchase.packs <= purchase.left <= goods.limit or purchase.cost <= 0:
            logger.error('Invalid pending seed purchase record')
            return False
        card = self.seed_shop_find(goods)
        left = self.seed_shop_select_limit(goods, card) if card is not None else None
        if left == purchase.left - purchase.packs:
            logger.info(f'Verified pending seed purchase of {goods.cn}')
            exhausted = goods.id if left == 0 else None
            return self.seed_shop_save(record, record.spent + purchase.cost, None, exhausted_goods=exhausted)
        if left == purchase.left and time.time() - purchase.started >= SEED_PURCHASE_TIMEOUT:
            logger.info(f'Seed shop still has all {left} packs of {goods.cn}, purchase was not applied')
            return self.seed_shop_save(record, record.spent, None)
        logger.warning(f'Seed purchase of {goods.cn} still awaits confirmation')
        return False

    def seed_shop_buy(self, goods, packs, reserve, budget=None, record=None):
        """
        Buy the verified packs, within the live balance, pack limit and daily budget.

        Returns:
            tuple[int, int] | None: Available packs requested and coins paid, or None if the trip must stop.

        Pages:
            in: SEED_SHOP_CHECK
            out: SEED_SHOP_CHECK
        """
        card = self.seed_shop_find(goods)
        if card is None:
            logger.warning(f'No {goods.cn} in the shop')
            return packs, 0
        left = None
        if budget is None:
            self.device.click(card)
            self.interval_reset(card, interval=2)
            packs = expected = self.seed_shop_left(goods, packs)
        else:
            left = self.seed_shop_select_limit(goods, card)
            if left is None:
                return packs, 0
            expected = min(packs, left)
            if expected <= 0:
                if not self.seed_shop_save(record, record.spent, None, exhausted_goods=goods.id):
                    return None
                return 0, 0
            balance, _ = OCR_SHOP_BALANCE.ocr_single_line(self.device.image)
            affordable = min(budget, balance - reserve)
            packs = min(expected, affordable // goods.cost[2])
        if packs <= 0:
            return expected, 0
        read = self.seed_shop_settle(goods, packs)
        if read is None:
            return expected, 0
        _, _, cost, coins = read
        exact = True
        if budget is not None:
            if cost > budget:
                return expected, 0
            # A lower bound keeps the reserve safe when the balance is shown in 万.
            coins, exact = OCR_SHOP_BALANCE.ocr_single_line(self.device.image)
        if not self.appear(SHOP_COIN):
            logger.error(f'Bug: {goods.cn} does not show the 闪亮的硬币 icon, buy nothing')
            self.bug_capture('seed_pack_coin')
            return expected, 0
        if coins <= 0 or coins - cost < reserve:
            logger.info(f'Coins {coins} - {cost} would go below the reserve {reserve}')
            return expected, 0
        logger.info(f'Buy {packs} x {goods.cn} for {cost} 闪亮的硬币')
        timeout = Timer(SEED_PURCHASE_TIMEOUT, count=20).start()
        clicked = False
        for _ in self.loop(skip_first=False):
            if timeout.reached():
                logger.error(f'Bug: the purchase of {goods.cn} did not finish')
                self.bug_capture('seed_pack_buy')
                break
            if self.handle_reward():
                continue
            if self.appear(SEED_SHOP_CHECK):
                if budget is None:
                    after = OCR_SHOP_COINS.ocr_single_line(self.device.image)
                    confirmed = 0 < after < coins
                else:
                    after, after_exact = OCR_SHOP_BALANCE.ocr_single_line(self.device.image)
                    confirmed = clicked and ((exact and after_exact and after == coins - cost)
                                             or self.seed_shop_daily_limit(goods) == left - packs)
                if confirmed:
                    paid = coins - after if budget is None else cost
                    if budget is not None:
                        exhausted = goods.id if left == packs else None
                        if not self.seed_shop_save(record, record.spent + paid, None, exhausted_goods=exhausted):
                            return None
                    logger.info(f'Seed purchase confirmed: {packs} x {goods.cn}, spent {paid} coins')
                    for _ in self.loop(skip_first=False, timeout=3):
                        if self.handle_reward():
                            break
                    return expected, paid
                if not clicked and self.appear(SHOP_BUY, interval=3):
                    if budget is not None:
                        server = self.config.servertime
                        update = self.config.HomeSeedSpend.ServerUpdate
                        until_reset = (server.get_next_update(update) - server.now()).total_seconds()
                        if record.day != self.seed_shop_day() or until_reset <= SEED_PURCHASE_TIMEOUT:
                            return None
                        if cost > self.config.HomeFarm.DailySpend - record.spent:
                            return expected, 0
                        if self.seed_shop_daily_limit(goods) != left:
                            return expected, 0
                        purchase = SeedPurchase(goods.id, left, packs, cost, time.time())
                        if not self.seed_shop_save(record, record.spent, purchase):
                            return None
                    self.device.click(SHOP_BUY)
                    clicked = True
        if clicked and budget is not None:
            logger.warning(f'Unconfirmed seed purchase: {goods.cn}, {packs} packs, expected cost {cost}')
            return None
        return expected, 0

    def seed_shop_trip(self, purchases, reserve, budget=None):
        """
        Visit the shop and reconcile any previous receipt before buying again.

        Returns:
            int | tuple[int, bool]: Coins spent and, with a budget, whether all packs were bought or sold out.

        Pages:
            in: Any
            out: page_main in the open world
        """
        record = self.seed_shop_record()
        if record is None:
            return 0 if budget is None else (0, False)
        logger.hr('Seed shop', level=1)
        spent = 0
        results = []
        had_pending = record.pending is not None
        self.scene_enter()
        if self.seed_shop_open():
            # The ordinary farm planned from the old balance. If it recovered a receipt, plan again next visit.
            if self.seed_shop_reconcile(record) and (budget is not None or not had_pending):
                for goods, packs in purchases:
                    remaining = None
                    if budget is not None:
                        if goods.id in record.exhausted:
                            results.append((goods.cn, 0, 0))
                            continue
                        remaining = min(budget - spent, self.config.HomeFarm.DailySpend - record.spent)
                    result = self.seed_shop_buy(goods, packs, reserve, budget=remaining, record=record)
                    if result is None:
                        break
                    planned, cost = result
                    spent += cost
                    bought = (planned if cost else 0) if remaining is None else cost // goods.cost[2]
                    results.append((goods.cn, planned, bought))
            self.seed_shop_close()
        self.scene_leave()
        logger.attr('SeedPacks', ', '.join(f'{name} {bought}/{planned}' for name, planned, bought in results))
        complete = (
            record.pending is None and len(results) == len(purchases)
            and all(bought == planned for _, planned, bought in results)
        )
        if not complete:
            logger.info('Some seed packs are still outstanding')
        logger.attr('SeedCoinsSpent', spent)
        return spent if budget is None else (spent, complete)
