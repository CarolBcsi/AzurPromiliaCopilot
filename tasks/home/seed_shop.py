"""
Seeds from 栗栗花小铺, the seed shop of the homestead, for 闪亮的硬币 (currency 103).

The coordinator's rules (2026-12-03): only seeds the farm plan needs for the next runs, within the daily limits
of the shop, never below HomeFarm.CoinReserve, at most HomeFarm.DailySpend a day; the price shown must be
闪亮的硬币 and the goods the intended seed, else nothing is bought.

The shop is an NPC in the homestead scene (plane 701001), not a page of the hub: the trip to her is the World
part of this chore.
"""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import GET_REWARD
from assets.home.scene.asset import SEED_SHOP_CHECK, SHOP_BUY, SHOP_COIN
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Digit, Ocr
from tasks.home.keywords import HomeSeed, HomeShopGoods
from tasks.home.scene import HomeScene

# The talk menu of 栗栗花: 家园扩建, 栗栗花小铺, 栗栗花
OCR_TALK = Ocr((735, 295, 1030, 440), name='OCR_TALK')
TALK_SHOP = '栗栗花小铺'
# The shop page: 闪亮的硬币 owned, the grid of packs (3 columns), the panel of the selected pack
OCR_SHOP_COINS = Digit((1090, 25, 1185, 52), name='OCR_SHOP_COINS')
SHOP_GRID = (75, 180, 515, 610)
OCR_SHOP_GRID = Ocr(SHOP_GRID, name='OCR_SHOP_GRID')
OCR_PACK_NAME = Ocr((800, 436, 960, 462), name='OCR_PACK_NAME')
OCR_PACK_QUANTITY = Digit((990, 572, 1055, 597), name='OCR_PACK_QUANTITY')
OCR_PACK_COST = Digit((712, 648, 790, 670), name='OCR_PACK_COST')
PACK_PLUS = ClickButton((1115, 568, 1158, 600), name='PACK_PLUS')

SEED_SHOP = 200001
SHOP_CURRENCY = ('currency', 103)
# 栗栗花小铺 on the map of the homestead (world_markers 701301)
SEED_SHOP_PLANE = 701001
SEED_SHOP_POSITION = (-69.33, -2.98)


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
    def seed_shop_open(self):
        """
        Walk to 栗栗花 and open her shop.

        Returns:
            bool: If the shop is open

        Pages:
            in: the homestead scene
            out: SEED_SHOP_CHECK
        """
        logger.hr('Seed shop open', level=2)
        if not self.world_goto(SEED_SHOP_PLANE, SEED_SHOP_POSITION, threshold=1.5):
            logger.warning('Did not reach 栗栗花')
            return False
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear(SEED_SHOP_CHECK):
                return True
            for result in OCR_TALK.detect_and_ocr(self.device.image):
                if TALK_SHOP in result.ocr_text:
                    button = ClickButton(result.box, name='TALK_SHOP')
                    if self.get_interval_timer(button, interval=3).reached():
                        self.device.click(button)
                        self.get_interval_timer(button, interval=3).reset()
                    break
        logger.warning('The shop did not open')
        return False

    def seed_shop_close(self):
        for _ in self.loop(skip_first=False, timeout=10):
            if not self.appear(SEED_SHOP_CHECK) and not self.appear(GET_REWARD):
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
        target = normalize(goods.cn)
        for result in OCR_SHOP_GRID.detect_and_ocr(self.device.image):
            text = normalize(result.ocr_text.rstrip('.…'))
            if len(text) >= 3 and target.startswith(text):
                x1, y1, x2, y2 = result.box
                return ClickButton((x1, y1 + 30, x2, y1 + 110), name=f'PACK_{goods.id}')
        return None

    def seed_shop_find(self, goods):
        """
        Returns:
            ClickButton | None: The card of a pack, dragged into view

        Pages:
            in: SEED_SHOP_CHECK
        """
        for down in (None, True, True, False, False):
            if down is not None:
                start, end = ((293, 540), (293, 260)) if down else ((293, 260), (293, 540))
                self.device.drag(start, end, name='SHOP_DRAG')
                for _ in self.loop(skip_first=False, timeout=1.5):
                    pass
            card = self.seed_shop_card(goods)
            if card is not None:
                return card
        return None

    def seed_shop_buy(self, goods, packs, reserve):
        """
        Buy packs of seeds, if the panel shows that pack paid with 闪亮的硬币 and the coins stay above the reserve.

        Returns:
            int: Coins spent

        Pages:
            in: SEED_SHOP_CHECK
            out: SEED_SHOP_CHECK
        """
        card = self.seed_shop_find(goods)
        if card is None:
            logger.info(f'No {goods.cn} in the shop')
            return 0
        for _ in self.loop(skip_first=False, timeout=6):
            if normalize(OCR_PACK_NAME.ocr_single_line(self.device.image)) == normalize(goods.cn):
                break
            if self.get_interval_timer(card, interval=2).reached():
                self.device.click(card)
                self.get_interval_timer(card, interval=2).reset()
        else:
            logger.warning(f'The panel does not show {goods.cn}, buy nothing')
            return 0
        for _ in range(packs + 3):
            quantity = OCR_PACK_QUANTITY.ocr_single_line(self.device.image)
            if quantity >= packs:
                break
            self.device.click(PACK_PLUS)
            self.device.click_record_remove(PACK_PLUS)
            for _ in self.loop(skip_first=False, timeout=0.6):
                pass
        quantity = OCR_PACK_QUANTITY.ocr_single_line(self.device.image)
        cost = OCR_PACK_COST.ocr_single_line(self.device.image)
        coins = OCR_SHOP_COINS.ocr_single_line(self.device.image)
        price = goods.cost[2]
        # the guards: the home coin, the intended amount, the reserve
        if not self.appear(SHOP_COIN):
            logger.warning(f'{goods.cn} is not paid with 闪亮的硬币 here, buy nothing')
            return 0
        if quantity != packs or cost != packs * price:
            logger.warning(f'{goods.cn}: {quantity} packs for {cost}, expected {packs} for {packs * price}, '
                           f'buy nothing')
            return 0
        if coins - cost < reserve:
            logger.info(f'Coins {coins} - {cost} would go below the reserve {reserve}')
            return 0
        logger.info(f'Buy {packs} x {goods.cn} for {cost} 闪亮的硬币')
        bought = False
        timeout = Timer(10, count=20).start()
        for _ in self.loop(skip_first=False):
            if timeout.reached():
                logger.warning('The purchase did not finish')
                break
            if self.handle_reward():
                bought = True
                continue
            if self.appear(SEED_SHOP_CHECK):
                after = OCR_SHOP_COINS.ocr_single_line(self.device.image)
                if 0 < after < coins:
                    logger.info(f'Coins {coins} -> {after}')
                    return coins - after
                if not bought and self.appear_then_click(SHOP_BUY, interval=3):
                    continue
        return 0

    def seed_shop_trip(self, purchases, reserve):
        """
        Args:
            purchases (list[tuple[HomeShopGoods, int]]): See plan_seed_purchase()
            reserve (int): Coins never spent

        Returns:
            int: Coins spent

        Pages:
            in: Any
            out: page_main in the open world
        """
        logger.hr('Seed shop', level=1)
        spent = 0
        self.scene_enter()
        if self.seed_shop_open():
            for goods, packs in purchases:
                spent += self.seed_shop_buy(goods, packs, reserve)
            self.seed_shop_close()
        self.scene_leave()
        logger.attr('SeedCoinsSpent', spent)
        return spent
