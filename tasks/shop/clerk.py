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

from assets.base.popup.asset import GET_REWARD
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from module.ocr.ocr import Digit, Ocr
from tasks.codex.plan import labour_order
from tasks.codex.record import CodexRecord
from tasks.shop.keywords import ShopGoods
from tasks.shop.planner import (
    FILTER_DEFAULT, GACHA, NextStock, Offer, filter_wanted, goods_class, plan_purchase, plan_reasons, still_short)
from tasks.shop.ui import PriceOcr, ShopUI, parse_price, same_goods, shop_offers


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


# A shop that was not reached or not read is tried again after this many minutes, and after this many failures of a
# day the next day only: the village may not be open to the account yet
RETRY_MINUTES = 120
RETRY_TRIES = 3


class ShopClerk(ShopUI):
    # Locked goods the last shop_trade() kept the currency for, over all its scans
    shop_held = ()

    def shop_balance(self, read, timeout=4):
        """
        A balance as two frames in a row show it: the bar fades in with the page and one frame may be misread, and a
        balance not read is a shop without purchases until the next run.

        Args:
            read: Callable, the balance on the current frame, -1 if not read

        Returns:
            int: -1 if not read
        """
        last = -1
        for _ in self.loop(timeout=timeout):
            balance = read()
            if balance >= 0 and balance == last:
                break
            last = balance
        return last

    def shop_retry(self, name):
        """
        Call the current task again later today, or the next day if it failed RETRY_TRIES times today.

        Args:
            name (str): The shop that was not reached or not read
        """
        record = ConfigFile(self.config, 'shop_retry')
        data = record.load() if record.exists() else {}
        day = server_day()
        tries = data.get(name, {})
        count = tries.get('count', 0) + 1 if tries.get('day') == day else 1
        data[name] = {'day': day, 'count': count}
        record.save(data)
        if count >= RETRY_TRIES:
            logger.warning(f'{name}: failed {count} times today, next try tomorrow')
            self.config.task_delay(server_update=True)
        else:
            logger.info(f'{name}: failed {count} of {RETRY_TRIES} times today, next try in {RETRY_MINUTES} minutes')
            self.config.task_delay(minute=RETRY_MINUTES)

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
                if shown is None:
                    # the name fades in with the dialog
                    continue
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
            # A dialog slow to fade in takes a second tap on its item picture, which opens the item's detail over it
            # (JP 12-18, load 13: 2 s after the tap the 闪亮奇珍 dialog was still coming)
            self.click_interval(card.button, interval=3.5)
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

    def shop_dialog_price(self, dialog):
        """
        Returns:
            int: The price on the buy button, -1 if not read. The texts of the button from the left: the currency
                icon reads as nothing or a leading 0 / O, a discount adds the struck-through price after the price
                (闪亮奇珍: [coin] 3000 30万 | 购买), the first number is the price
        """
        results = sorted(dialog.price.detect_and_ocr(self.device.image), key=lambda r: r.box[0])
        return parse_price(' '.join(r.ocr_text for r in results))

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
            price = self.shop_dialog_price(dialog)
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
        # the purchase is made once the game takes the dialog away or shows what was bought: 获得, or the showcase
        # of a 灵子 (live: 耕种之时, no 获得 popup); a dialog still open after it did not buy
        done = False
        back = Timer(2, count=4)
        for _ in self.loop(timeout=15):
            if self.handle_reward():
                done = True
                back.clear()
                continue
            if self.appear(GET_REWARD):
                # the popup closes a moment after its tap (live: still up on the next screenshot)
                back.clear()
                continue
            if self.appear(dialog.check):
                back.clear()
                if done:
                    if dialog.close is None:
                        # the panel of 特殊兑换 stays
                        break
                    # a dialog that stays open after its purchase
                    self.click_interval(dialog.close, interval=2)
                continue
            done = True
            if not back.started():
                back.start()
            if back.reached():
                break
            self.ui_additional()
        else:
            logger.warning(f'{goods.cn}: the purchase did not end')
            self.shop_dialog_close(dialog)
        self.shop_settle(grid)
        return self.shop_bought(grid, card, quantity if done else 0, candidates)

    def shop_bought(self, grid, card, quantity, candidates):
        """
        Read the card again after a purchase.

        Returns:
            int: Bought, what is left on the card went down by
        """
        goods = card.goods
        after = None
        # goods with an equal twin (纯粹忆痕 2030101 and 2030201) are not told apart once one sold out and moved to the
        # end of its section: the purchase counts as made (live: the twin read 2 -> 2 at the place of the one bought)
        twins = [g for g in candidates if g != goods and same_goods(g, goods)]
        if not twins:
            for other in self.shop_cards(grid, candidates, wanted_names={goods.cn}, read_unique_price=False):
                if other.goods == goods and not other.others:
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

    def _kibo_planner_shop_hints(self):
        from tasks.kibo_planner.model import kibo_plan_hints

        data = kibo_plan_hints(self.config)
        wants = {int(k): int(v) for k, v in (data.get('shop_wants') or {}).items() if int(v) > 0}
        eggs = {int(k): float(v) for k, v in (data.get('egg_priority') or {}).items() if float(v) > 0}
        return wants or None, eggs or None

    def shop_trade(self, grid, dialog, candidates, balance, sections=None, buyable=None, hold=(), **plan_kwargs):
        """
        Read the grid, plan, buy, check (ALAS GeneralShop.run).

        Args:
            grid (ShopGrid):
            dialog (ShopDialog):
            candidates (list[ShopGoods]): Every goods of the shop(s) of the page: a card is told from its namesakes by
                price and period, so a narrowed list puts a card on the wrong goods (live 12-21: 清莹的星脉结晶*10 for
                300 taken for the weekly one for 1000)
            balance (int): The currency owned
            buyable (list[ShopGoods] | None): The goods the plan may buy, None for every candidate
            sections (tuple[int, ...] | list[int] | None): Ordered shop sections for early-stop scanning
            hold (list[ShopGoods]): Goods the currency is kept for while they are locked, see shop_hold()
            **plan_kwargs: plan_purchase()

        Returns:
            list[tuple[ShopGoods, int]]: What was bought

        Pages:
            in: the page of the grid
            out: the page of the grid
        """
        self.shop_held = []
        if 'kibo_wants' not in plan_kwargs or 'egg_priority' not in plan_kwargs:
            wants, eggs = self._kibo_planner_shop_hints()
            plan_kwargs.setdefault('kibo_wants', wants)
            plan_kwargs.setdefault('egg_priority', eggs)
        filter_text = plan_kwargs.get('filter_text', FILTER_DEFAULT)
        if buyable is None:
            buyable = candidates
        needs, enough = plan_kwargs.get('needs', ()), plan_kwargs.get('enough')
        wanted = filter_wanted(buyable, filter_text, kibo_wants=plan_kwargs.get('kibo_wants'), needs=needs)
        reserve = plan_kwargs.get('reserve', 0)
        budget = plan_kwargs.get('budget', None)
        spendable = max(balance - reserve, 0)
        stock = NextStock(plan_kwargs.get('keep'), filter_text, enough=enough)
        growth = {item for item, _ in needs} if stock.filter.growth is not None else ()

        def kept(goods):
            cost = stock.kept(stock.filter.rank(goods))
            return min(cost, stock.kept((1, stock.filter.growth))) if tuple(goods.item[:2]) in growth else cost
        affordable = [
            g for g in wanted
            if g.price <= spendable - kept(g) and (budget is None or goods_class(g) == GACHA or g.price <= budget)
        ]
        if not affordable:
            logger.info(f'Skip grid scan: balance {balance} (reserve {reserve}, budget {budget}) affords nothing')
            logger.attr('ShopPlan', 'nothing')
            logger.attr('ShopPlanned', 'nothing')
            logger.attr('ShopBought', 'nothing')
            return []
        # What is saved for has to be seen too, or the plan spends the balance on what comes after it
        save = plan_kwargs.get('save', False)
        looked = wanted if save else affordable

        def missed():
            if save:
                return unseen_before(cards, looked, balance, buyable=buyable, **plan_kwargs)
            return unseen_first(cards, looked, balance, buyable=buyable, **plan_kwargs)

        cards = self.shop_scan(grid, candidates, wanted=looked, sections=sections)
        self.shop_held = shop_hold(cards, hold)
        if stock.goods:
            # Nothing is kept for goods the account cannot buy yet
            plan_kwargs['keep'] = [g for g in plan_kwargs['keep'] if goods_open(g, cards)]
            stock = NextStock(plan_kwargs['keep'], filter_text,
                              enough=still_short(shop_offers(cards, buyable), enough))
            logger.attr('ShopKeep', f'{stock.cost} for the next stock of {plan_text(stock.goods)}')
        cur_view = getattr(self, '_shop_scan_view', 0)
        first = missed()
        if first is not None:
            # a scan that missed a part of the grid plans the wrong goods (live: 危机讨伐 read from its end)
            logger.warning(f'{first.cn}({first.id}) would come first and was not seen or its limit not read, '
                           f'scan again')
            again = self.shop_scan(grid, candidates, wanted=looked, sections=sections)
            cur_view = getattr(self, '_shop_scan_view', cur_view)
            for goods, card in again.items():
                old = cards.get(goods)
                if old is None or old.left < 0 <= card.left or (old.others and not card.others):
                    cards[goods] = card
            self.shop_held = shop_hold(cards, hold)
            first = missed()
            if first is not None:
                logger.info(f'{first.cn}({first.id}) is not on the page, or its limit is not readable')
        plan = plan_purchase(shop_offers(cards, buyable), balance, **plan_kwargs)
        if save and first is not None:
            logger.warning(f'Buy nothing that comes after {first.cn}({first.id}) today')
            order = purchase_order(cards, looked, buyable=buyable, **plan_kwargs)
            missing = missed_goods(cards, order)
            plan = plan_purchase(offers_with(cards, missing, buyable), balance, **plan_kwargs)
            plan = [(g, n) for g, n in plan if g not in missing and order.index(g) < order.index(first)]
        plan = plan_unlocked(plan, cards)
        if needs or enough is not None:
            for line in plan_reasons(shop_offers(cards, buyable), plan, needs, enough):
                logger.info(line)
        logger.attr('ShopPlan', plan_text(plan))
        bought = []
        # the grid is where the scan stopped, buy from the end back
        order = list(cards)
        plan.sort(key=lambda p: -order.index(p[0]) if p[0] in order else 0)
        for goods, count in plan:
            target = cards[goods].view if goods in cards and cards[goods].view >= 0 else -1
            forward = target > cur_view if target >= 0 else False
            card = self.shop_find(grid, goods, candidates, forward=forward)
            if card is None or card.locked or card.left == 0:
                bought.append((goods, 0))
                continue
            if target >= 0:
                cur_view = target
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


def shop_hold(cards, hold):
    """
    Mark the locked cards of goods the player wants first: the plan counts them as on sale, so their price is not spent
    on what comes after them, and plan_unlocked() takes them out before anything is bought.

    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        hold (list[ShopGoods]):

    Returns:
        list[ShopGoods]: Locked goods the currency is kept for
    """
    for card in cards.values():
        card.held = card.locked and card.left != 0 and card.goods in hold
    return [goods for goods, card in cards.items() if card.held]


def plan_unlocked(plan, cards):
    """
    Returns:
        list[tuple[ShopGoods, int]]: The plan without the locked goods the currency is kept for
    """
    kept = [(goods, count) for goods, count in plan if goods in cards and cards[goods].locked]
    if kept:
        logger.info(f'Kept {spent(kept)} for locked goods: {plan_text(kept)}')
    return [(goods, count) for goods, count in plan if (goods, count) not in kept]


def goods_open(goods, cards):
    """
    Args:
        goods (ShopGoods):
        cards (dict[ShopGoods, ShopCard]): shop_scan()

    Returns:
        bool: If the account can buy these goods, as far as the cards tell: a locked card shows a 星识等级 the account
            lacks, the game leaves goods far above the level out of the grid
    """
    locked = [card.goods.player_level for card in cards.values() if card.locked and card.goods.player_level]
    if locked and goods.player_level >= min(locked):
        return False
    return goods not in cards or not cards[goods].locked


def unseen_first(cards, wanted, balance, buyable=None, **plan_kwargs):
    """
    What a full view of the grid would buy first, if the scan did not see it. Every goods with a periodic limit
    that the filter may buy and that was not seen counts as on sale with its whole limit, unless it needs a 星识等级
    that a locked card shows the account lacks (the game leaves goods far above the level out of the grid). Goods
    of a permanent limit leave the grid once sold out (live: 纯粹忆痕 after both were bought), a periodic one stays
    with 0 left until its refresh. Only those the growth plan is short of (`needs`) are worth a second look then.

    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        wanted (list[ShopGoods]):
        balance (int):
        buyable (list[ShopGoods] | None): shop_trade()
        **plan_kwargs: plan_purchase()

    Returns:
        ShopGoods | None:
    """
    needed = {item for item, _ in plan_kwargs.get('needs', ())}
    unseen = [Offer(goods=g, left=g.limit) for g in wanted if g not in cards and g.limit > 0
              and (g.period in ('daily', 'weekly', 'monthly') or tuple(g.item[:2]) in needed) and goods_open(g, cards)]
    if not unseen:
        return None
    ideal = plan_purchase(shop_offers(cards, buyable) + unseen, balance, **plan_kwargs)
    if ideal and ideal[0][0] not in cards:
        return ideal[0][0]
    return None


def limit_read(card, cards):
    """
    Args:
        card (ShopCard):
        cards (dict[ShopGoods, ShopCard]): shop_scan()

    Returns:
        bool: Whether the card tells the purchases left of its goods. It does not with a limit line that was not read,
            nor sold out when a namesake not seen may be the sold out one (青华幼狐的回响 is there twice)
    """
    if any(goods not in cards or cards[goods].others for goods in card.others):
        return False
    return card.locked or card.left >= 0 or card.goods.limit < 0


def purchase_order(cards, wanted, buyable=None, **plan_kwargs):
    """
    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        wanted (list[ShopGoods]): What the filter may buy, goods without a card or a limit read (limit_read()) count as
            on sale with their whole limit
        buyable (list[ShopGoods] | None): shop_trade()
        **plan_kwargs: plan_purchase()

    Returns:
        list[ShopGoods]: Everything the plan would buy with money enough, in its order
    """
    cards = {goods: card for goods, card in cards.items() if limit_read(card, cards)}
    unseen = [Offer(goods=g, left=g.limit) for g in wanted if g not in cards and g.limit > 0]
    offers = shop_offers(cards, buyable) + unseen
    plan_kwargs = {**plan_kwargs, 'save': False, 'budget': None}
    price = sum(o.goods.price * max(o.left, 0) for o in offers) + plan_kwargs.get('reserve', 0)
    return [goods for goods, _ in plan_purchase(offers, price, **plan_kwargs)]


def missed_goods(cards, order):
    """
    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        order (list[ShopGoods]): purchase_order()

    Returns:
        list[ShopGoods]: Those of the order without a card or without a limit read
    """
    return [goods for goods in order if goods not in cards or not limit_read(cards[goods], cards)]


def offers_with(cards, missed, buyable=None):
    """
    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        missed (list[ShopGoods]): missed_goods()
        buyable (list[ShopGoods] | None): shop_trade()

    Returns:
        list[Offer]: shop_offers() with the whole limit of `missed` on sale. Goods can have two places in the order
            (`needs` of plan_purchase(), eggs): what the missed goods cost is kept from the later one this way
    """
    return [offer for offer in shop_offers(cards, buyable) if offer.goods not in missed] + [
        Offer(goods=goods, left=goods.limit) for goods in missed]


def unseen_before(cards, wanted, balance, buyable=None, **plan_kwargs):
    """
    For a shop that is saved for (`save` of plan_purchase()): its sold out goods stay on the page, so goods without a
    card were missed by the scan, whatever their limit. So were goods whose card does not tell what is left of them.

    Args:
        cards (dict[ShopGoods, ShopCard]): shop_scan()
        wanted (list[ShopGoods]):
        balance (int):
        buyable (list[ShopGoods] | None): shop_trade()
        **plan_kwargs: plan_purchase()

    Returns:
        ShopGoods | None: The first goods missed, if the plan would buy something that comes after them
    """
    order = purchase_order(cards, wanted, buyable=buyable, **plan_kwargs)
    missed = missed_goods(cards, order)
    if not missed:
        return None
    before = order[:order.index(missed[0])]
    plan = plan_purchase(shop_offers(cards, buyable), balance, **plan_kwargs)
    whole = dict(plan_purchase(offers_with(cards, missed, buyable), balance, **plan_kwargs))
    # Goods can be in the plan and not in the order: a twin that was missed takes the need of both (`needs`)
    return missed[0] if any(
        goods not in before or count > whole.get(goods, 0) for goods, count in plan) else None


def spent(bought):
    """
    Returns:
        int: The currency spent on what was bought
    """
    return sum(goods.price * n for goods, n in bought)
