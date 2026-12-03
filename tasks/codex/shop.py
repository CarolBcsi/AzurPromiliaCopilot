"""
特殊兑换, the shop of the 村长 of 夏露露村: kibo eggs of four species for 精致的贝壳.

The shop has no menu entry. The 村长 stands on the porch of his house (村长的好东西 on the big map), a part of the
navigation mesh of its own: the walk goes to the path in front of the porch first, then straight onto it. Within
2 m the interaction column right of the character lists 特殊兑换 and 村长 (talk); 特殊兑换 opens the shop panel:
the 精致的贝壳 balance at the top right, a grid of goods (name, 本周限购：n, price), a purchase panel for the card
tapped (name, quantity, 消耗 [shell] price, 全部购买), and 全部购买 gives the 获得 popup at once.

精致的贝壳 come from exploring 夏露露村 (a finite stock); the eggs refill every Monday 04:00, 2 of each a week.
What to buy is plan_egg_purchase(): one egg of each species the codex lacks, their second eggs, then eggs of
species with a strong labour score; never below KiboEggShop.ShellReserve. Before each purchase the panel must show
the intended egg, the quantity, the price and the 精致的贝壳 icon, else nothing is bought.
"""
import re

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from assets.codex.shop.asset import SHOP_BUY, SHOP_COST_SHELL, SHOP_SHELL
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Digit, Ocr
from tasks.base.page import page_codex_shop, page_main
from tasks.codex.codex import KiboCodexUI
from tasks.codex.keywords import CodexShopEgg
from tasks.codex.plan import labour_order, plan_egg_purchase, shop_eggs
from tasks.codex.record import CodexRecord
from tasks.map.world.world import World

# 村长的好东西 on the map of 夏露露村 (world_markers 2005002): the 村长, object 400026 of worldmap_200, whose
# interaction 1011 特殊兑换 (range 2 m) opens shop 130100. He stands at (11.25, -77.15) on the porch of his house
SHOP_PLANE = 200000
# The path in front of the porch, north of it; then onto the porch, 0.85 m north of him (live 2026-12-03:
# arrived 0.8 m away; walking at him from the field stops 3.9 m short, under the house)
SHOP_APPROACH = (11.25, -71.0)
SHOP_POSITION = (11.25, -76.3)
SHOP_ROW = '兑换'
# Interactions in range, one row each right of the character, 49 px apart around y 364 (tasks/gather/interact.py);
# the first character of 特殊兑换 is sometimes not read
OCR_INTERACT_ROWS = Ocr((720, 250, 1010, 480), name='OCR_INTERACT_ROWS')
# Goods grid of the shop panel: 3 columns 150 px apart, the name at the top of each card
OCR_GOODS = Ocr((60, 170, 530, 610), name='OCR_GOODS')
GOODS_BOTTOM = 610
# Balance of 精致的贝壳 at the top right, the icon is SHOP_SHELL
OCR_SHELLS = Digit((1090, 22, 1185, 52), name='OCR_SHELLS')
# Purchase panel of the selected card
OCR_PANEL_NAME = Ocr((795, 432, 1010, 464), name='OCR_PANEL_NAME')
OCR_PANEL_QUANTITY = Digit((990, 570, 1055, 598), name='OCR_PANEL_QUANTITY')
OCR_PANEL_COST = Digit((712, 646, 790, 674), name='OCR_PANEL_COST')
SHOP_PLUS = ClickButton((1116, 568, 1158, 602), name='SHOP_PLUS')
# A drag of the grid shows the third row of goods (焰哞哞蛋, 小芽狐蛋) whole. It starts between two columns of cards:
# a drag that starts on a card does not move the grid (live)
GOODS_DRAG = ((368, 560), (368, 280))
WEEK = 7 * 24 * 3600


def goods_left(text):
    """
    Args:
        text (str): OCR of the limit of a card, e.g. 本周限购:2

    Returns:
        int: Purchases left, 0 if not readable (sold out)
    """
    found = re.search(r'(\d+)', text.replace(' ', ''))
    return int(found.group(1)) if found else 0


class CodexEggShopUI(World):
    def shop_row(self):
        """
        Returns:
            ClickButton | None: The 特殊兑换 row of the 村长, None if he is not in range

        Pages:
            in: page_main
        """
        for result in OCR_INTERACT_ROWS.matched_ocr(self.device.image, SHOP_ROW):
            return result.button
        return None

    def shop_walk(self):
        """
        Returns:
            bool: If arrived next to the 村长

        Pages:
            in: Any
            out: page_main
        """
        logger.hr('Special exchange: to the village chief', level=2)
        if not self.world_goto(SHOP_PLANE, SHOP_APPROACH, threshold=1.5):
            logger.warning('Special exchange: the path in front of the porch was not reached')
        return self.world_goto(SHOP_PLANE, SHOP_POSITION, threshold=1.0)

    def shop_open(self):
        """
        Returns:
            bool: If the shop panel is open

        Pages:
            in: Any
            out: page_codex_shop, or page_main if the 村长 was not reached
        """
        if self.ui_get_current_page() == page_codex_shop:
            return True
        self.ui_goto(page_main)
        if self.shop_row() is None and not self.shop_walk():
            logger.warning('Special exchange: the village chief was not reached')
            return False
        for _ in self.loop(timeout=15):
            if self.ui_page_appear(page_codex_shop):
                return True
            if not self.is_in_main():
                self.ui_additional()
                continue
            row = self.shop_row()
            if row is not None:
                timer = self.get_interval_timer(row, interval=3)
                if timer.reached():
                    self.device.click(row)
                    timer.reset()
        logger.warning('Special exchange: no 特殊兑换 row next to the village chief')
        return False

    def shop_shells(self):
        """
        Returns:
            int: 精致的贝壳 owned, -1 if the balance is not the one of 精致的贝壳
        """
        if not self.appear(SHOP_SHELL):
            logger.warning('Special exchange: the balance is not 精致的贝壳')
            return -1
        return OCR_SHELLS.ocr_single_line(self.device.image)

    def shop_offers(self):
        """
        The eggs whose cards are whole in view.

        Returns:
            dict[CodexShopEgg, tuple[int, ClickButton]]: Purchases left this week and the card to tap

        Pages:
            in: page_codex_shop
        """
        eggs = shop_eggs()
        out = {}
        for result in OCR_GOODS.detect_and_ocr(self.device.image):
            # 焰哞哞蛋 can read 焰哞哗蛋; 焰哞哞的回响 is no egg
            goods = CodexShopEgg.find_ocr(result.ocr_text, candidates=eggs)
            if goods is None or goods in out:
                continue
            x1, y1, x2, y2 = result.box
            limit = (x1 - 20, y1 + 100, x2 + 20, y1 + 134)
            if limit[3] > GOODS_BOTTOM:
                # the card is cut by the end of the view, whole after a drag
                continue
            left = goods_left(Ocr(limit, name='OCR_GOODS_LIMIT').ocr_single_line(self.device.image))
            out[goods] = (left, ClickButton((x1 - 30, y1 + 24, x2 + 30, y1 + 96), name=f'SHOP_{goods.name}'))
        return out

    def shop_settle(self):
        """The goods fade in with the panel and after a drag, read them once they stand still"""
        self.wait_until_stable(ClickButton((60, 170, 530, 610), name='SHOP_GOODS'))

    def shop_drag(self, down=True):
        """
        Drag the goods grid by a row, `down` shows the goods further down. A drag holds at its end: a swipe flings
        the grid past the eggs (live: from the books to the equipment)
        """
        start, end = GOODS_DRAG
        if not down:
            start, end = end, start
        self.device.drag(start, end, point_random=(-5, -5, 5, 5), name='SHOP_GOODS_DRAG')
        self.shop_settle()

    def shop_read(self):
        """
        Returns:
            dict[CodexShopEgg, int]: Purchases left this week of every egg of the shop

        Pages:
            in: page_codex_shop
            out: page_codex_shop, the grid at the top
        """
        self.shop_settle()
        offers = {goods: left for goods, (left, _) in self.shop_offers().items()}
        if len(offers) < len(shop_eggs()):
            self.shop_drag(down=True)
            for goods, (left, _) in self.shop_offers().items():
                offers.setdefault(goods, left)
            self.shop_drag(down=False)
        logger.attr('ShopEggs', ', '.join(f'{g.cn} {left}' for g, left in offers.items()))
        return offers

    def shop_find(self, goods):
        """
        Returns:
            ClickButton | None: The card of the egg, dragging the grid until it is whole in view
        """
        for down in (None, True, False):
            if down is not None:
                self.shop_drag(down=down)
            found = self.shop_offers().get(goods)
            if found is not None:
                return found[1]
        return None

    def shop_panel_check(self, goods, count):
        """
        The purchase panel of the selected card, against what is to be bought.

        Returns:
            str: 'select' if it shows other goods, 'more' if the quantity is lower, 'buy' if the name, the
                quantity, the price and the 精致的贝壳 icon are right, 'wrong' otherwise (nothing is bought then)

        Pages:
            in: page_codex_shop
        """
        if normalize(OCR_PANEL_NAME.ocr_single_line(self.device.image)) != normalize(goods.cn):
            return 'select'
        quantity = OCR_PANEL_QUANTITY.ocr_single_line(self.device.image)
        if quantity < count:
            return 'more'
        price = goods.cost[2] * count
        cost = OCR_PANEL_COST.ocr_single_line(self.device.image)
        if quantity != count or cost != price or not self.appear(SHOP_COST_SHELL):
            logger.warning(f'Special exchange: the panel shows {goods.cn} x{quantity} for {cost}, '
                           f'not x{count} for {price} 精致的贝壳')
            return 'wrong'
        return 'buy'

    def shop_buy(self, goods, count):
        """
        Buy `count` of an egg, after shop_panel_check() said so.

        Returns:
            int: Eggs bought

        Pages:
            in: page_codex_shop
            out: page_codex_shop
        """
        logger.hr(f'Special exchange: buy {goods.cn} x{count}', level=2)
        card = self.shop_find(goods)
        if card is None:
            logger.warning(f'Special exchange: {goods.cn} not found in the shop')
            return 0
        clicked = rewarded = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                rewarded = True
                continue
            if not self.ui_page_appear(page_codex_shop):
                continue
            if rewarded:
                logger.info(f'Special exchange: bought {goods.cn} x{count} for {goods.cost[2] * count} 精致的贝壳')
                return count
            if clicked:
                continue
            state = self.shop_panel_check(goods, count)
            if state == 'select':
                timer = self.get_interval_timer(card, interval=2)
                if timer.reached():
                    self.device.click(card)
                    timer.reset()
            elif state == 'more':
                timer = self.get_interval_timer(SHOP_PLUS, interval=1.5)
                if timer.reached():
                    self.device.click(SHOP_PLUS)
                    timer.reset()
            elif state == 'wrong':
                return 0
            elif self.appear_then_click(SHOP_BUY, interval=3):
                clicked = True
        logger.warning(f'Special exchange: {goods.cn} not bought')
        return 0

    def egg_shop(self, record):
        """
        Buy the eggs the plan asks for.

        Args:
            record (CodexRecord):

        Returns:
            int: Eggs bought, -1 if the shop was not reached

        Pages:
            in: Any
            out: page_main
        """
        logger.hr('Special exchange', level=1)
        if not self.shop_open():
            return -1
        shells = self.shop_shells()
        bought = 0
        if shells >= 0:
            offers = self.shop_read()
            plan = plan_egg_purchase(list(offers.items()), record, shells, reserve=self.config.KiboEggShop.ShellReserve,
                                     policy=self.config.KiboEggShop.Buy, order=labour_order(self.config.config_name))
            logger.attr('ShopPlan', ', '.join(f'{g.cn} x{n}' for g, n in plan) or 'nothing')
            for goods, count in plan:
                bought += self.shop_buy(goods, count)
            shells = self.shop_shells()
            with self.config.batch_set():
                if shells >= 0:
                    self.config.KiboShell.set(shells)
                self.config.KiboEggWeek.update()
                if bought:
                    self.config.KiboEggWeek.add(bought)
        logger.attr('ShopBought', bought)
        self.ui_goto(page_main)
        return bought


class KiboEggShop(CodexEggShopUI, KiboCodexUI):
    @alasio_task('KiboEggShop')
    def run(self):
        record = CodexRecord.for_config(self.config.config_name)
        if record.age() > WEEK:
            # what the codex lacks decides the eggs
            record = self.codex_read()
        if self.egg_shop(record) < 0:
            # the village chief was not reached, try again later today
            self.config.task_delay(minute=120)
            return
        self.config.task_delay(server_update='weekday1-04:00')
