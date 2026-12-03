"""
Buying what the plan asks for (ALAS module/shop/clerk.py ShopClerk): the card is found, its dialog (its panel in
特殊兑换) must show the goods, the quantity is set with ui_ensure_index, and the price on the button must be the
price of the data times the quantity; only then the button is tapped. After the 获得 popup the card is read again:
what is left of its limit went down by what was bought. Planned and bought are logged for every shop.
"""
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.ocr.ocr import Digit, Ocr
from tasks.codex.plan import labour_order
from tasks.codex.record import CodexRecord
from tasks.shop.keywords import ShopGoods
from tasks.shop.planner import FILTER_DEFAULT, GACHA, goods_class, parse_filter, plan_purchase
from tasks.shop.ui import PriceOcr, ShopUI, same_goods, shop_offers


@dataclass
class ShopDialog:
    """The dialog (or panel) a card opens: where it shows the goods, the quantity and the price"""
    name: str
    # Shows while the dialog is open (its X; the buy button of a panel)
    check: object
    # The goods
    title: Ocr
    # The quantity and its + / -
    quantity: Digit
    plus: object
    minus: object
    # The price on the buy button, the quantity times the price of one
    price: PriceOcr
    # The buy button
    confirm: object
    # Closes the dialog, None for a panel
    close: object = None


def plan_text(plan):
    return ', '.join(f'{g.cn}({g.id}) x{n}' for g, n in plan) or 'nothing'


class ShopClerk(ShopUI):
    @cached_property
    def shop_codex(self):
        """
        Returns:
            CodexRecord: What the kibo codex lacks, for the order of the eggs
        """
        return CodexRecord.for_config(self.config.config_name)

    @cached_property
    def shop_labour(self):
        """
        Returns:
            tuple[int, ...]: Work types by need, for the order of the eggs
        """
        return labour_order(self.config.config_name)

    def shop_dialog_goods(self, dialog, candidates):
        """
        Returns:
            ShopGoods | None: The goods the dialog shows, by its name among the goods of the shop
        """
        text = dialog.title.ocr_single_line(self.device.image)
        return ShopGoods.find_ocr(text, candidates=candidates)

    def shop_dialog_open(self, dialog, card, candidates):
        """
        Tap the card until its dialog shows its goods.

        Returns:
            bool:

        Pages:
            in: the page of the grid
            out: the dialog of the card
        """
        goods = card.goods
        for _ in self.loop(timeout=10):
            if self.appear(dialog.check):
                shown = self.shop_dialog_goods(dialog, candidates)
                if shown is not None and shown.cn == goods.cn:
                    return True
                if dialog.close is None:
                    # a panel shows the card selected before, select this one
                    self.click_interval(card.button, interval=2)
                    continue
                # another dialog, close it
                logger.info(f'{dialog.name} shows {shown}, not {goods.cn}')
                self.click_interval(dialog.close, interval=2)
                continue
            if self.handle_reward():
                continue
            self.click_interval(card.button, interval=2)
        logger.warning(f'{dialog.name}: the dialog of {goods.cn} did not open')
        return False

    def shop_dialog_close(self, dialog):
        """
        Pages:
            in: the dialog
            out: the page of the grid
        """
        if dialog.close is None:
            return
        for _ in self.loop(timeout=10):
            if not self.appear(dialog.check):
                return
            self.click_interval(dialog.close, interval=2)

    def shop_dialog_quantity(self, dialog, goods, count):
        """
        Set the quantity and read it with the price on the button, once both stand.

        Returns:
            int: The quantity to buy, 0 if the dialog shows another quantity or another price than the data says

        Pages:
            in: the dialog of the goods
        """
        self.ui_ensure_index(count, letter=dialog.quantity, next_button=dialog.plus, prev_button=dialog.minus,
                             skip_first_screenshot=True)
        quantity = price = 0
        for _ in self.loop(skip_first=False, timeout=(2, 4)):
            quantity = dialog.quantity.ocr_single_line(self.device.image)
            price = dialog.price.ocr_single_line(self.device.image)
            if 0 < quantity <= count and price == goods.price * quantity:
                if quantity < count:
                    # the game allows less: the limit or the currency is lower than read
                    logger.warning(f'{goods.cn}: x{quantity} allowed of x{count}')
                return quantity
        logger.warning(f'{dialog.name} shows {goods.cn} x{quantity} for {price}, '
                       f'not x{count} for {goods.price * count}, buy nothing')
        return 0

    def shop_buy(self, grid, dialog, card, count, candidates):
        """
        Buy `count` of the goods of a card. The buy button is tapped once: no second tap while the game is
        slow to answer, what was bought is read on the card after.

        Args:
            grid (ShopGrid):
            dialog (ShopDialog):
            card (ShopCard):
            count (int):
            candidates (list[ShopGoods]): Goods of the shop

        Returns:
            int: How many were bought, read on the card after

        Pages:
            in: the page of the grid, the card in view
            out: the page of the grid
        """
        goods = card.goods
        logger.hr(f'Buy {goods.cn}({goods.id}) x{count}', level=3)
        if not self.shop_dialog_open(dialog, card, candidates):
            return 0
        quantity = self.shop_dialog_quantity(dialog, goods, count)
        if not quantity:
            self.shop_dialog_close(dialog)
            return 0
        logger.info(f'Buy {goods.cn} x{quantity} for {goods.price * quantity}')
        self.device.click(dialog.confirm)
        rewarded = False
        # a purchase without a 获得 popup is over once the page stays without the dialog
        back = Timer(2, count=4)
        for _ in self.loop(timeout=15):
            if self.handle_reward():
                rewarded = True
                back.clear()
                continue
            if self.appear(dialog.check):
                back.clear()
                if rewarded:
                    if dialog.close is None:
                        # the panel of 特殊兑换 stays
                        break
                    # a dialog that stays open after its purchase
                    self.click_interval(dialog.close, interval=2)
                continue
            if rewarded:
                break
            if not back.started():
                back.start()
            if back.reached():
                break
        else:
            logger.warning(f'{goods.cn}: the purchase did not end')
            self.shop_dialog_close(dialog)
        self.shop_settle(grid)
        return self.shop_bought(grid, card, quantity if rewarded else 0, candidates)

    def shop_bought(self, grid, card, quantity, candidates):
        """
        Read the card again after a purchase.

        Returns:
            int: Bought, what is left on the card went down by
        """
        goods = card.goods
        after = None
        for other in self.shop_cards(grid, candidates):
            if other.goods == goods or (same_goods(other.goods, goods) and other.button.area == card.button.area):
                after = other
                break
        if after is None or card.left < 0 or after.left < 0:
            logger.attr('Bought', f'{goods.cn} x{quantity}, left not read again')
            return quantity
        bought = card.left - after.left
        logger.attr('Bought', f'{goods.cn} x{bought}, left {card.left} -> {after.left}')
        if bought != quantity:
            logger.warning(f'{goods.cn}: bought x{quantity}, the card says x{bought}')
        return bought

    def shop_trade(self, grid, dialog, candidates, balance, **plan_kwargs):
        """
        Read the grid, plan, buy, check (ALAS GeneralShop.run).

        Args:
            grid (ShopGrid):
            dialog (ShopDialog):
            candidates (list[ShopGoods]): Goods of the shop(s) of the page
            balance (int): The currency owned
            **plan_kwargs: plan_purchase()

        Returns:
            list[tuple[ShopGoods, int]]: What was bought

        Pages:
            in: the page of the grid, at its start
            out: the page of the grid
        """
        classes = parse_filter(plan_kwargs.get('filter_text', FILTER_DEFAULT))
        wanted = [g for g in candidates if goods_class(g) == GACHA or goods_class(g) in classes]
        cards = self.shop_scan(grid, candidates, wanted=wanted)
        plan = plan_purchase(shop_offers(cards), balance, **plan_kwargs)
        logger.attr('ShopPlan', plan_text(plan))
        bought = []
        # the grid is at its end after the scan, buy from the end back
        order = list(cards)
        plan.sort(key=lambda p: -order.index(p[0]) if p[0] in order else 0)
        for goods, count in plan:
            card = self.shop_find(grid, goods, candidates, forward=False)
            if card is None or card.locked or card.left == 0:
                bought.append((goods, 0))
                continue
            if card.left > 0:
                count = min(count, card.left)
            bought.append((goods, self.shop_buy(grid, dialog, card, count, candidates)))
        planned = {g: n for g, n in plan}
        logger.attr('ShopPlanned', plan_text(plan))
        logger.attr('ShopBought', plan_text(bought))
        for goods, n in bought:
            if n != planned.get(goods, 0):
                logger.warning(f'{goods.cn}({goods.id}): planned x{planned.get(goods, 0)}, bought x{n}')
        return [(g, n) for g, n in bought if n > 0]


def spent(bought):
    """
    Returns:
        int: The currency spent on what was bought
    """
    return sum(goods.price * n for goods, n in bought)
