"""What a shop remembers between two runs, on a grid of views in place of the game"""
import os
import random
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from module.base import lang
from module.base.server_day import SERVER_TZ
from module.config.config import Config
from tasks.base import account
from tasks.event import shop as event
from tasks.shop import memory as mod
from tasks.shop import shiny
from tasks.shop.clerk import UNTOLD, ShopReceipt, plan_decided, shop_hold
from tasks.shop.keywords import Shop as Shops
from tasks.shop.keywords import ShopGoods
from tasks.shop.planner import SHINY_FILTER_DEFAULT, filter_wanted, goods_class, plan_purchase
from tasks.shop.shop import Shop
from tasks.shop.ui import ShopCard, shop_offers

SHINY = [g for s in shiny.SHINY_SHOPS for g in s.goods]
GOODS = [g for s in sorted((s for s in Shops.all() if s.id in (100101, 100102, 100103)), key=lambda s: s.id)
         for g in s.goods]
WEDNESDAY = datetime(2026, 12, 23, 8, tzinfo=SERVER_TZ)


@pytest.fixture
def day(monkeypatch, tmp_path):
    """The clock of the memory, its file, and no other setting of an account than the ones of a test"""
    now = SimpleNamespace(time=WEDNESDAY, level=45, today=None, code='a', file={})
    at = SimpleNamespace(time=lambda: now.time.timestamp())
    monkeypatch.setattr(mod, 'time', at)
    monkeypatch.setattr(event, 'time', at)
    monkeypatch.setattr(mod, 'server_date', lambda t=None, f=mod.server_date: f(at.time() if t is None else t))
    monkeypatch.setattr(mod, 'server_week', lambda t=None, f=mod.server_week: f(at.time() if t is None else t))
    monkeypatch.setattr(mod, 'fingerprint', lambda code=(), templates=(), lang=None: now.code)
    monkeypatch.setattr(mod.ShopMemory, '_file', lambda self: SimpleNamespace(
        exists=lambda: bool(now.file), load=lambda: now.file, save=lambda data: now.file.update(data)))
    monkeypatch.setattr(shiny, 'known_player_level', lambda config, default=0: now.level or default)
    monkeypatch.setattr(shiny, 'player_level_today', lambda config: now.level if now.today is None else now.today)
    monkeypatch.setattr(shiny, 'home_coin_guide', lambda config: now.guide)
    now.guide = True
    yield now
    lang.set_game_lang('cn')


class PagedShop(Shop):
    """
    Args:
        goods (list[ShopGoods]): On the page
        left (dict[int, int]): Goods id to the purchases left, default the whole limit
    """
    # Cards in a view, and how many of them a drag moves out of it
    ROWS = 8
    STEP = 6

    def __init__(self, monkeypatch, goods, grid, left=None, balance=900000):
        super().__init__(Config('template'), device=SimpleNamespace(click=lambda *a, **k: None, image=None))
        self.config = SimpleNamespace(
            is_template_config=False, config_name='x',
            ShopShinySpent=SimpleNamespace(Value=0, update=lambda: None, add=lambda n: None))
        self.goods, self.left, self.balance = goods, dict(left or {}), balance
        self.locked = set()
        self.reads = 0
        self.index = 0
        self.bought = {}
        # tasks/home/purse.py: what the dashboard is told of the balance and the purchases
        self.told = []
        monkeypatch.setattr(shiny, 'coins_counted', lambda config, coins: self.told.append(coins))
        monkeypatch.setattr(shiny, 'coins_spent', lambda config, amount: self.told.append(-amount))
        monkeypatch.setattr(type(grid.drag), 'drag', lambda drag, main, forward=True, far=False: main.move(forward))

    def move(self, forward):
        index = min(max(self.index + (1 if forward else -1), 0), self.view_of(len(self.page()) - 1))
        moved, self.index = index != self.index, index
        return moved

    @classmethod
    def view_of(cls, index):
        """The first view that shows the card of this index"""
        return max(-(-(index + 1 - cls.ROWS) // cls.STEP), 0)

    def shop_scan_start(self, grid):
        self.shiny_top = self.index == 0

    def page(self):
        # A permanent goods leaves the grid of 闪亮奇珍 once it is sold out
        return [g for g in self.goods
                if self.left.get(g.id, g.limit) != 0 or g.period != 'permanent' or self.goods is GOODS]

    def _read_cards(self, grid, candidates, wanted_names=None, skip_goods=None, read_unique_price=True):
        self.reads += 1
        view = self.page()[self.index * self.STEP:][:self.ROWS]
        return [ShopCard(goods=g, button=None, left=self.left.get(g.id, g.limit), price=g.price,
                         locked=g.id in self.locked, sold_out=self.left.get(g.id) == 0)
                for g in view if wanted_names is None or g.cn in wanted_names], view

    def image_crop(self, area, copy=True):
        # A picture per goods, 128 px of the view
        view = np.zeros((128 * self.ROWS, 64, 3), dtype=np.uint8)
        for row, g in enumerate(self.page()[self.index * self.STEP:][:self.ROWS]):
            view[128 * row:128 * row + 128] = np.random.default_rng(g.id).integers(0, 255, (128, 64, 3))
        return view

    def shop_settle(self, grid):
        pass

    def shop_balance(self, read, timeout=4):
        return self.balance

    def shiny_goto(self):
        pass

    def appear(self, *args, **kwargs):
        return False

    def handle_reward(self, *args, **kwargs):
        return False

    def shop_page(self):
        return None

    def shop_page_shown(self, grid, page=None, others=()):
        return True

    def shop_buy(self, grid, dialog, card, count, candidates, **kwargs):
        self.left[card.goods.id] = card.left - count
        self.balance -= count * card.goods.price
        self.bought[card.goods.id] = self.bought.get(card.goods.id, 0) + count
        return count

    def _kibo_planner_shop_hints(self):
        return None, None

    shop_codex = None
    shop_labour = ()

    def reads_of(self, func, *args):
        self.reads = 0
        func(*args)
        return self.reads


CONF = SimpleNamespace(Filter=('gacha', 'materials'), WeeklySpend=500000, CoinReserve=0, FreeAbove=0)


class TestShiny:
    @pytest.fixture
    def main(self, day, monkeypatch):
        # everything the coin guide may buy is sold out
        return PagedShop(monkeypatch, SHINY, shiny.SHINY_GRID, left={g.id: 0 for g in shiny.guide_shiny_goods()})

    def test_week(self, main, day):
        assert main.reads_of(main.shiny_trade, CONF) > 3
        # the permanent ones left the grid: once more without them, then nothing is read until Monday
        day.time = day.time.replace(day=24)
        assert main.reads_of(main.shiny_trade, CONF) > 3
        for date in (24, 25, 27):
            day.time = day.time.replace(day=date)
            assert main.reads_of(main.shiny_trade, CONF) == 0
        # 03:00 is still Sunday
        day.time = day.time.replace(day=28, hour=3)
        assert main.reads_of(main.shiny_trade, CONF) == 0
        day.time = day.time.replace(hour=8)
        weekly = [g for g in shiny.guide_shiny_goods() if g.period == 'weekly']
        main.left.update({g.id: g.limit for g in weekly})
        assert main.reads_of(main.shiny_trade, CONF) > 0
        assert main.bought and set(main.bought) <= {g.id for g in weekly}

    def test_everything_is_read_again_once_a_week(self, main, day):
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            full = main.reads_of(main.shiny_trade, CONF)
        ticket = ShopGoods.find(2030101)
        assert ticket.id in day.file['shops']['shiny']['cn']['gone']
        day.time = day.time.replace(day=28)
        assert main.reads_of(main.shiny_trade, CONF) >= full
        # still not there: one scan is enough this time
        assert ticket.id in day.file['shops']['shiny']['cn']['gone']
        assert main.reads_of(main.shiny_trade, CONF) == 0
        # and if it was there all along, the next week finds it
        main.left[ticket.id] = 2
        day.time = day.time.replace(month=12, day=31)
        assert main.reads_of(main.shiny_trade, CONF) == 0
        day.time = datetime(2027, 1, 4, 8, tzinfo=SERVER_TZ)
        main.shiny_trade(CONF)
        assert main.bought == {ticket.id: 2}

    @staticmethod
    def zero(main, goods):
        """The limit of a goods is misread as 0, 已售罄 is not on its card"""
        def misread(*args, **kwargs):
            cards, view = PagedShop._read_cards(main, *args, **kwargs)
            for card in cards:
                if card.goods == goods:
                    card.left, card.sold_out = 0, False
            return cards, view
        main._read_cards = misread

    @pytest.mark.parametrize('ident', [2030301, 2030409])
    def test_zero_misread(self, main, day, ident):
        # audit-code-b: the ticket for 30000 was read as sold out once, and never bought again. So was a weekly goods
        goods = ShopGoods.find(ident)
        main.left[goods.id] = 2
        self.zero(main, goods)
        for _ in range(2):
            main.shiny_trade(CONF)
        assert not main.bought
        del main._read_cards
        day.time = day.time.replace(day=24)
        main.shiny_trade(CONF)
        assert main.bought == {goods.id: 2}

    def test_zero_on_two_days(self, main, day):
        ticket = ShopGoods.find(2030301)
        main.left[ticket.id] = 2
        self.zero(main, ticket)
        for date in (23, 24):
            assert ticket.id not in day.file.get('shops', {}).get('shiny', {}).get('cn', {}).get('gone', ())
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
        assert ticket.id in day.file['shops']['shiny']['cn']['gone']

    def test_limit_not_read(self, main, day):
        # Nothing read is nothing remembered
        goods = ShopGoods.find(2030409)
        main.left[goods.id] = -1
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
            data = day.file['shops']['shiny']['cn']
            assert str(goods.id) not in {*data['sold'], *data['missed']}

    @pytest.mark.parametrize('fault', ['stuck', 'jump', 'top', 'end'])
    def test_scan_that_proves_nothing(self, main, day, fault):
        # audit-code-b: the drags of two runs were missed after the first view, 9 of 14 goods were never bought again
        ticket = ShopGoods.find(2030101)
        main.left[ticket.id] = 2
        shown, move, start = main.page, main.move, main.shop_scan_start
        main.page = lambda: [g for g in shown() if g != ticket]

        def faulty(forward):
            if not forward:
                return move(forward)
            if fault == 'stuck' or fault == 'end' and main.index > 8:
                return False
            if fault == 'jump' and main.index == 2:
                move(forward)
            return move(forward)
        main.move = faulty
        if fault == 'top':
            main.shop_scan_start = lambda grid: setattr(main, 'shiny_top', False)
        for date in (23, 24, 25):
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
            data = day.file['shops']['shiny']['cn']
            assert not data['gone'] and not data['missed'] and not data['above']
        main.page, main.move, main.shop_scan_start = shown, move, start
        main.shiny_trade(CONF)
        assert main.bought == {ticket.id: 2}

    def test_old_level(self, main, day):
        # audit-code-b: Grow is off, the file says 36, the account is 40 by now and the ticket for 150000 is on sale
        day.level = 36
        ticket = ShopGoods.find(2030401)
        main.shiny_trade(CONF)
        assert ticket.id in day.file['shops']['shiny']['cn']['above']
        # read today: it is above the level, no scan for it
        day.time = day.time.replace(day=24)
        main.shiny_trade(CONF)
        assert main.reads_of(main.shiny_trade, CONF) == 0
        main.left[ticket.id], day.today = 2, 0
        main.shiny_trade(CONF)
        assert main.bought == {ticket.id: 2}

    @pytest.mark.parametrize('period, same, after', [
        ('daily', (23, 23), (24, 8)), ('weekly', (27, 23), (28, 4)), ('monthly', (31, 23), (32, 4))])
    def test_period(self, day, period, same, after):
        goods = next(g for g in SHINY if g.period == period)
        if period == 'monthly':
            # 01-01 is a Friday: the same week
            day.time = day.time.replace(day=29)
        memory = mod.SoldOut(SimpleNamespace(is_template_config=False), 'shiny', level=45)
        memory.learn({goods: ShopCard(goods=goods, button=None, left=0, price=-1, sold_out=True)}, [])

        def known(date, hour):
            day.time = (datetime(2027, 1, date - 31, hour, tzinfo=SERVER_TZ) if date > 31
                        else datetime(2026, 12, date, hour, tzinfo=SERVER_TZ))
            return goods in mod.SoldOut(SimpleNamespace(is_template_config=False), 'shiny', level=45).goods()
        assert known(*same) and not known(*after)

    def test_language(self, main, day):
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
        lang.set_game_lang('jp')
        assert main.reads_of(main.shiny_trade, CONF) > 3
        lang.set_game_lang('cn')
        assert main.reads_of(main.shiny_trade, CONF) == 0

    @pytest.mark.parametrize('change', ['WeeklySpend', 'CoinReserve', 'FreeAbove', 'Filter', 'guide', 'code'])
    def test_change(self, main, day, change):
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            full = main.reads_of(main.shiny_trade, CONF)
        conf = SimpleNamespace(**vars(CONF))
        if change == 'guide':
            day.guide = False
            conf.Filter = ('gacha', 'stamina', 'runes', 'materials', 'exp')
        elif change == 'code':
            day.code = 'b'
        else:
            setattr(conf, change, {'WeeklySpend': 400000, 'CoinReserve': 1000, 'FreeAbove': 10**9,
                                   'Filter': ('gacha',)}[change])
        assert main.reads_of(main.shiny_trade, conf) >= full

    def test_one_scan_without_it_is_no_proof(self, main, day):
        ticket = ShopGoods.find(2030101)
        main.shiny_trade(CONF)
        # nor are two on one day
        assert main.reads_of(main.shiny_trade, CONF) > 3
        assert str(ticket.id) in day.file['shops']['shiny']['cn']['missed']
        # it was only not read
        main.left[ticket.id] = 2
        main.shiny_trade(CONF)
        assert main.bought == {ticket.id: 2}
        assert ticket.id not in day.file['shops']['shiny']['cn']['gone']

    def test_level(self, main, day):
        # Goods above the level are not in the grid, or locked: neither sold out nor to be looked for at this level
        day.level = 30
        above = [g for g in shiny.guide_shiny_goods() if g.player_level > 30]
        locked = next(g for g in above if g.period == 'weekly')
        main.goods = [g for g in SHINY if g.player_level <= 30 or g == locked]
        main.left[locked.id], main.locked = locked.limit, {locked.id}
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
        data = day.file['shops']['shiny']['cn']
        assert set(data['above']) == {g.id for g in above} and not set(data['above']) & set(data['gone'])
        assert main.reads_of(main.shiny_trade, CONF) == 0
        day.level, main.goods, main.locked = 40, SHINY, set()
        main.shiny_trade(CONF)
        assert locked.id in main.bought

    def test_level_not_known(self, main, day):
        # Then nobody can tell why a goods is not there, the ones with 已售罄 on the card are remembered
        day.level = 0
        main.shiny_trade(CONF)
        data = day.file['shops']['shiny']['cn']
        assert data['sold'] and not data['above'] and not data['missed']

    def test_doubt(self, day):
        # Sold out, but which of the two: not remembered
        one, two = ShopGoods.find(2030307), ShopGoods.find(2030408)
        memory = mod.SoldOut(SimpleNamespace(is_template_config=False), 'shiny', level=45)
        memory.learn({one: ShopCard(goods=one, button=None, left=0, price=-1, others=(two,), sold_out=True)}, [])
        assert memory.goods() == []

    def test_cheaper_tier_sold_out(self, day, monkeypatch):
        # Without the coin guide the dear tier (3000) is not bought because the cheap one (600) is sold out
        day.guide = False
        cheap, dear = ShopGoods.find(2030309), ShopGoods.find(2030406)
        sold = {g.id: 0 for g in SHINY if g.period != 'permanent' and g != dear}
        main = PagedShop(monkeypatch, SHINY, shiny.SHINY_GRID, left=sold)
        conf = SimpleNamespace(**{**vars(CONF), 'Filter': ('materials',)})
        for _ in range(3):
            main.shiny_trade(conf)
            assert cheap.id not in main.bought and dear.id not in main.bought
        # nor is it scanned for twice when it is not on the page
        single = main.reads_of(main.shiny_trade, conf)
        main.goods = [g for g in SHINY if g != dear]
        assert main.reads_of(main.shiny_trade, conf) <= single + 1

    def test_cut_purchase_is_looked_up(self, main, day, cut):
        for date in (23, 24):
            day.time = day.time.replace(day=date)
            main.shiny_trade(CONF)
        assert main.reads_of(main.shiny_trade, CONF) == 0
        goods = next(g for g in shiny.guide_shiny_goods() if g.period == 'weekly')
        cut('shiny', goods, 1)
        main.reads = 0
        assert main.shiny_trade(CONF) == [(goods, 1)] and main.reads > 0

    def test_other_callers(self, main, day):
        # Totems and gifts look for what they need, whatever 闪亮奇珍 remembers
        for _ in range(2):
            main.shiny_trade(CONF)
        goods = next(g for g in shiny.guide_shiny_goods() if g.period == 'weekly')
        main.left[goods.id] = 3
        main.shop_trade(shiny.SHINY_GRID, None, SHINY, 900000, buyable=[goods], filter_text=(goods_class(goods),))
        assert main.bought == {goods.id: 3}


class TestGuideRest:
    """Live 12-27: the coin guide had bought all its goods, 192300 of 1000000 coins were left of the week and expired"""
    CONF = SimpleNamespace(Filter=tuple(SHINY_FILTER_DEFAULT.split(' > ')), WeeklySpend=1000000, CoinReserve=300000,
                           FreeAbove=0)
    GUIDE = shiny.guide_shiny_goods()
    # What the logs of December show of the owner's page, the rest of the permanent goods is bought
    LEFT = {2030402: 8, 2030403: 1, 2030404: 1, 2030405: 1, 2030304: 1, 2030305: 2, 2030306: 2, 2030105: 4, 2040101: 3,
            2040103: 2, 2040202: 3, 2040401: 1, 2040307: 1, 2040303: 30, 2040402: 30}

    @pytest.fixture
    def main(self, day, monkeypatch):
        day.level = 60
        left = {g.id: 0 for g in SHINY if g.period == 'permanent' and goods_class(g) != 'cards'}
        main = PagedShop(monkeypatch, SHINY, shiny.SHINY_GRID, left={**left, **self.LEFT}, balance=8212000)
        week = main.config.ShopShinySpent
        week.add = lambda n: setattr(week, 'Value', week.Value + n)
        return main

    def sell_out(self, main):
        main.left.update({g.id: 0 for g in self.GUIDE})
        main.config.ShopShinySpent.Value = 807700

    def others(self, main):
        return [ShopGoods.find(ident) for ident in main.bought if ShopGoods.find(ident) not in self.GUIDE]

    def test_rest_of_the_week(self, main):
        self.sell_out(main)
        main.shiny_trade(self.CONF)
        assert main.bought and not set(main.bought) & {g.id for g in self.GUIDE}
        # The class order: gear before kibo, eggs and cards, 500000 for 织造图谱 are more than what is left
        assert {2030404, 2030304, 2040307, 2040103, 2040202} <= set(main.bought) and 2030402 not in main.bought
        assert 990000 < main.config.ShopShinySpent.Value <= 1000000

    def test_guide_first(self, main):
        main.shiny_trade(self.CONF)
        weekly = {g.id: g.limit for g in self.GUIDE if g.period == 'weekly'}
        assert {ident: main.bought.get(ident) for ident in weekly} == weekly
        assert self.others(main)
        assert main.config.ShopShinySpent.Value <= 1000000

    def test_default_budget(self, main, day):
        # Nothing changes for a player with 50000 a week: it does not pay all goods of the guide
        conf = SimpleNamespace(**{**vars(self.CONF), 'WeeklySpend': 50000, 'CoinReserve': 20000})
        for date in (23, 24, 25):
            day.time = day.time.replace(day=date)
            main.shiny_trade(conf)
        assert main.bought and not self.others(main)
        # nor is the list read for the rest
        main.config.ShopShinySpent.Value = 50000
        assert main.reads_of(main.shiny_trade, conf) == 0

    def test_default_budget_at_a_low_level(self, main, day):
        # Wanted (12-27): below level 25 the guide has 2000 a week and a few permanent goods, the classes of the player
        # get the rest of the 50000
        day.level = 20
        main.locked = {g.id for g in SHINY if g.player_level > day.level}
        conf = SimpleNamespace(**{**vars(self.CONF), 'WeeklySpend': 50000, 'CoinReserve': 20000})
        main.shiny_trade(conf)
        others = shiny.counted([(g, main.bought[g.id]) for g in self.others(main)])
        assert main.bought[2030102] == 1 and 0 < others <= 48000
        assert {'eggs', 'cards'} <= {goods_class(g) for g in self.others(main)}
        assert main.config.ShopShinySpent.Value <= 50000

    @pytest.mark.parametrize('sign', ['limit not read', 'not found'])
    def test_goods_of_the_guide_in_doubt(self, main, sign):
        # Its price stays: it may be on sale tomorrow
        self.sell_out(main)
        goods = ShopGoods.find(2030409)
        if sign == 'limit not read':
            main.left[goods.id] = -1
        else:
            main.goods = [g for g in SHINY if g != goods]
        main.shiny_trade(self.CONF)
        assert goods.id not in main.bought
        assert main.config.ShopShinySpent.Value <= 1000000 - goods.price * goods.limit

    def test_permanent_goods_not_found(self, main):
        # The scan does not prove that they are gone (live 12-27): bought long ago, or on sale next week as well
        self.sell_out(main)
        main.shop_scan_start = lambda grid: setattr(main, 'shiny_top', False)
        main.shiny_trade(self.CONF)
        assert not main.shop_whole and main.config.ShopShinySpent.Value > 990000

    def test_list_that_does_not_move(self, main):
        # Most weekly goods of the guide were not read: what they cost with their whole limit stays
        main.move = lambda forward: False
        main.shiny_trade(self.CONF)
        weekly = shiny.counted([(g, g.limit) for g in self.GUIDE if g.period == 'weekly'])
        assert weekly == 781000
        assert shiny.counted([(g, main.bought[g.id]) for g in self.others(main)]) <= 1000000 - weekly

    @pytest.mark.parametrize('sign', ['limit not read', 'not found'])
    def test_gacha_tickets_in_doubt(self, main, sign):
        # They do not count for the week, the coins for them stay all the same
        self.sell_out(main)
        ticket = ShopGoods.find(2030401)
        if sign == 'limit not read':
            main.left[ticket.id] = -1
        else:
            main.shop_scan_start = lambda grid: setattr(main, 'shiny_top', False)
        main.balance = 300000 + 2 * ticket.price + 20000
        main.shiny_trade(self.CONF)
        assert main.balance >= 300000 + 2 * ticket.price

    @pytest.mark.parametrize('before', [0, 3])
    def test_monday_in_the_middle_of_the_run(self, main, before):
        # The sum of last week is not carried into the new one, what is bought after 04:00 is of the new one
        self.sell_out(main)
        week, buy = main.config.ShopShinySpent, main.shop_buy
        costs = []

        def update():
            if len(costs) == before + 1 and week.Value > 0 and not week.new:
                week.Value, week.new = 0, True

        def bought(grid, dialog, card, count, candidates, **kwargs):
            costs.append(card.goods.price * count)
            return buy(grid, dialog, card, count, candidates, **kwargs)

        week.new, week.update, main.shop_buy = False, update, bought
        main.shiny_trade(self.CONF)
        assert len(costs) > before + 1 and week.Value == sum(costs[before:])

    def test_coin_reserve(self, main):
        self.sell_out(main)
        main.balance = 340000
        main.shiny_trade(self.CONF)
        assert main.bought and main.balance >= 300000

    def test_other_days(self, main, day):
        self.sell_out(main)
        for date in (23, 24, 25):
            day.time = day.time.replace(day=date)
            main.shiny_trade(self.CONF)
        assert main.config.ShopShinySpent.Value <= 1000000
        # Nothing is on sale for what is left
        assert main.reads_of(main.shiny_trade, self.CONF) == 0

    def test_open_purchase(self, main, day, cut):
        # Cut off right after 购买 and nothing tells how it ended: not bought a second time
        self.sell_out(main)
        goods = ShopGoods.find(2030403)
        cut('shiny', goods, 1)
        main.shop_settle_receipt = lambda note, cards, candidates, page_shown: (UNTOLD, False, False)
        main.shiny_trade(self.CONF)
        assert main.bought and goods.id not in main.bought

    def test_without_the_guide(self, main, day):
        day.guide = False
        seen = []
        main.shop_trade = lambda *args, **kwargs: seen.append(kwargs) or []
        main.shiny_trade(self.CONF)
        assert not seen[0]['also'] and seen[0]['filter_text'] == self.CONF.Filter and seen[0]['buyable'] is None


    def test_what_is_left_is_less_than_a_goods_of_the_guide(self, main):
        # Live 12-29: the goods of the guide cost more than what was left, were not read and counted as on sale: 869680
        # stayed for them, all bought the day before
        self.sell_out(main)
        main.config.ShopShinySpent.Value = 995000
        main.shiny_trade(self.CONF)
        assert main.bought and not set(main.bought) & {g.id for g in self.GUIDE}
        assert 995000 < main.config.ShopShinySpent.Value <= 1000000

    def test_bought_to_the_limit_is_known(self, main, day):
        weekly = {g.id for g in self.GUIDE if g.period == 'weekly'}
        others = main.goods
        main.goods = self.GUIDE
        main.shiny_trade(self.CONF)
        assert weekly <= set(main.bought)
        # 已售罄 was not read on any card yet, the purchases tell it
        assert weekly <= {int(ident) for ident in day.file['shops']['shiny']['cn']['sold']}
        main.goods = others
        day.time = day.time.replace(day=24)
        main.config.ShopShinySpent.Value = 990000
        main.shiny_trade(self.CONF)
        assert self.others(main) and 990000 < main.config.ShopShinySpent.Value <= 1000000

    @pytest.mark.parametrize('whole', [True, False])
    def test_sold_namesakes_in_two_views(self, main, whole):
        one, two = ShopGoods.find(2030307), ShopGoods.find(2030408)
        main.shop_whole = whole
        cards = {one: ShopCard(goods=one, button=None, left=0, price=-1, others=(two,), sold_out=True)}
        unpaid = {g for g, _ in main.shiny_unpaid([], cards)}
        assert ({one, two} & unpaid) == (set() if whole else {one, two})
        # One of them is on sale: that one is still to be bought
        cards[two] = ShopCard(goods=two, button=None, left=40, price=3000)
        assert two in {g for g, _ in main.shiny_unpaid([], cards)}

    def above(self, main, conf, spent=1000000):
        self.sell_out(main)
        main.config.ShopShinySpent.Value = spent
        main.shiny_trade(SimpleNamespace(**{**vars(self.CONF), **conf}))
        return [ShopGoods.find(ident) for ident in main.bought]

    def test_coins_above(self, main):
        # The week is spent, 1212000 of 8212000 coins are above
        bought = self.above(main, dict(FreeAbove=7000000))
        assert bought and all(g.period == 'permanent' for g in bought)
        assert main.config.ShopShinySpent.Value == 1000000 and 7000000 <= main.balance < 7100000
        assert main.told[0] == 8212000 and main.told[1] == main.balance - 8212000

    def test_coins_above_off(self, main):
        assert not self.above(main, {})

    def test_coins_above_reserve(self, main):
        self.above(main, dict(FreeAbove=100000, CoinReserve=8000000))
        assert main.bought and main.balance >= 8000000 and main.config.ShopShinySpent.Value == 1000000

    @pytest.mark.parametrize('guide', [True, False])
    def test_coins_above_and_the_week(self, main, day, guide):
        # 100000 are left of the week: they are there for the goods that come back, once the others are paid
        day.guide = guide
        bought = self.above(main, dict(FreeAbove=7000000), spent=900000)
        once = shiny.spent([(g, main.bought[g.id]) for g in bought if g.period == 'permanent'])
        again = shiny.spent([(g, main.bought[g.id]) for g in bought if g.period != 'permanent'])
        value = main.config.ShopShinySpent.Value - 900000
        assert once > 1100000 and value == max(once - 1212000, 0) + again or value <= 100000
        assert value <= 100000 and main.balance == 8212000 - once - again
        assert main.balance >= 7000000 - 100000


class TestFingerprint:
    MEMORIES = [shiny.ShinyMemory, event.EventShopMemory]

    @pytest.fixture
    def root(self, monkeypatch, tmp_path):
        """The files of both shops alone, and some that are none of theirs"""
        files = {*mod.SHOP_CODE, 'deploy/VERSION', 'tasks/combat/combat.py'}
        for memory in self.MEMORIES:
            files.update(memory.code, *(mod.template_files(t, lang) for t in memory.templates for lang in ('cn', 'jp')))
        for file in files:
            (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / file).write_bytes(file.encode())
        monkeypatch.setattr(mod, 'ROOT', str(tmp_path))
        return tmp_path

    @staticmethod
    def both(lang='cn'):
        return [mod.fingerprint(m.code, m.templates, lang=lang) for m in TestFingerprint.MEMORIES]

    @pytest.mark.parametrize('memory', MEMORIES)
    def test_files_are_there(self, memory):
        # A file that was moved would leave the fingerprint without a word
        for file in (*mod.SHOP_CODE, *memory.code):
            assert os.path.isfile(os.path.join(mod.ROOT, file)), file
        for template in memory.templates:
            for name in ('cn', 'jp'):
                assert mod.template_files(template, name), template

    @pytest.mark.parametrize('file, shiny_changed, event_changed', [
        ('deploy/VERSION', False, False), ('tasks/combat/combat.py', False, False),
        ('tasks/shop/clerk.py', True, True), ('tasks/shop/keywords/goods.py', True, True),
        ('module/ocr/ocr.py', True, True), ('tasks/shop/shiny.py', True, False), ('tasks/event/shop.py', False, True),
        ('assets/event/shop/EVENT_SHOP_CHECK.webp', False, True),
        ('assets/event/shop/EVENT_SHOP_CHECK.jp.webp', False, False)])
    def test_change(self, root, file, shiny_changed, event_changed):
        before = self.both()
        assert self.both() == before
        (root / file).write_bytes(b'changed')
        assert [a != b for a, b in zip(self.both(), before)] == [shiny_changed, event_changed]

    def test_language(self, root):
        cn, jp = self.both('cn'), self.both('jp')
        (root / 'assets/event/shop/EVENT_SHOP_CHECK.jp.webp').write_bytes(b'changed')
        assert self.both('cn') == cn
        assert [a != b for a, b in zip(self.both('jp'), jp)] == [False, True]

    def test_ocr_models(self, root, monkeypatch):
        before = self.both()
        assert mod.ocr_version()
        monkeypatch.setattr(mod, 'ocr_version', lambda: '0')
        assert not set(self.both()) & set(before)

    def test_template_without_its_own_language(self):
        name = 'assets/freebies/SHOP_DIALOG_CLOSE'
        assert mod.template_files(name, 'jp') == mod.template_files(name, 'cn') == [f'{name}.webp']


@pytest.mark.parametrize('second, doubt', [(100, 0), (5, 1)])
def test_both_tiers_sold_out(monkeypatch, second, doubt):
    """
    Two cards of one name side by side, both sold out, are the two tiers: 闪亮奇珍 on 12-23. A name read twice on one
    card is not.
    """
    from tests.shop.test_shiny import ShinyShop
    names = ['萦光的灵粹', '萦光的灵粹', '涌动的灵粹']
    results = [SimpleNamespace(ocr_text=n, box=(x, 0, x + 90, 20)) for x, n in zip((0, second, 300), names)]
    grid = SimpleNamespace(
        name='X', inside=lambda card: True, card=lambda box: box, limits=lambda box, card: [], state=lambda b, c: b,
        price=lambda b, c: b, dark_names=False, ocr=SimpleNamespace(
            name='X', detect_and_ocr=lambda image: results,
            _match_result=lambda text, kw, candidates: next(g for g in candidates if g.cn == text)))
    from tasks.shop import ui
    monkeypatch.setattr(ui, 'OcrResultButton', lambda r, k: SimpleNamespace(box=r.box, matched_keyword=k))
    monkeypatch.setattr(ui, 'reading_order', list)
    monkeypatch.setattr(ui, '_det_limit', lambda *a: ('weekly', 0))
    monkeypatch.setattr(ui, '_det_state', lambda *a: '已售罄')
    monkeypatch.setattr(ui, 'PriceBarOcr', lambda *a, **k: SimpleNamespace(ocr_single_line=lambda image: -1))
    main = ShinyShop.__new__(ShinyShop)
    main.device = SimpleNamespace(image=None)
    cards, _ = main._read_cards(grid, SHINY)
    assert [(c.goods.id, len(c.others)) for c in cards] == [
        (2030310, doubt), (2030407, doubt), (2030309, 1)]


@pytest.fixture
def cut(monkeypatch):
    """A purchase of one that was cut off, by the counter of its shop"""
    notes = []
    monkeypatch.setattr(ShopReceipt, 'pending', lambda self: [n for n in notes if n['counter'] == self.counter])
    monkeypatch.setattr(ShopReceipt, 'result', lambda self, goods, bought: notes.clear())

    def note(counter, goods, left):
        notes.append({'counter': counter, 'id': goods.id, 'count': 1, 'left': left,
                      'time': int(WEDNESDAY.timestamp())})
    monkeypatch.setattr('tasks.shop.clerk.is_refreshed', lambda goods, since: False)
    return note


def test_level_of_today(monkeypatch):
    saved = {}
    monkeypatch.setattr(account, 'ConfigFile', lambda config, name: SimpleNamespace(
        exists=lambda: bool(saved), load=lambda: dict(saved), save=saved.update))
    config = SimpleNamespace(is_template_config=False)
    assert account.player_level_today(config) == 0
    account.player_level_save(config, 40)
    assert account.player_level_today(config) == account.player_level_load(config) == 40
    saved['player_level_time'] -= 24 * 3600
    assert account.player_level_today(config) == 0 and account.player_level_load(config) == 40


@pytest.mark.parametrize('frame, top', [
    ('shiny_top', True), ('shiny_top_bought', True), ('shiny_cards', False), ('shiny_kibo', False),
    ('shiny_end', False)])
def test_top_of_the_list(frame, top):
    main = shiny.ShinyShop.__new__(shiny.ShinyShop)
    main.device = SimpleNamespace(image=image_load(os.path.join(mod.ROOT, 'collection', 'shop', f'{frame}.webp')))
    main.shop_scan_start(shiny.SHINY_GRID)
    assert main.shiny_top is top


ECHO = '青华幼狐的回响'
EVENT = SimpleNamespace(id=10001, cn='祖灵战歌', points=None)


class TestEvent:
    CONF = SimpleNamespace(First=(ECHO,), Filter=Config('template').ShopEvent.Filter)

    @pytest.fixture
    def main(self, day, monkeypatch):
        main = PagedShop(monkeypatch, GOODS, event.EVENT_SHOP_GRID, balance=1035)
        self.records = {'10001': {'shop_seen': '2026-12-01'}}
        self.days = 13
        monkeypatch.setattr(event, 'event_records', lambda config: self.records)
        monkeypatch.setattr(event, 'event_record_set', lambda config, ident, **values: None)
        monkeypatch.setattr(event, 'event_window', lambda config, ident: (
            None, event.getnow() + event.timedelta(days=self.days)))
        for name, value in dict(event_shop_open=EVENT, event_stage_enter=True, event_read_left=None, ui_goto=None,
                                event_shops=[s for s in Shops.all() if s.id in (100101, 100102, 100103)]).items():
            monkeypatch.setattr(PagedShop, name, lambda self, *a, value=value: value, raising=False)
        return main

    def full(self):
        wanted = filter_wanted(GOODS, (*self.CONF.First, *self.CONF.Filter))
        return 1 + PagedShop.view_of(max(GOODS.index(g) for g in wanted))

    def test_saves(self, main):
        echoes = [g for g in GOODS if g.cn == ECHO]
        price = echoes[0].price
        main.left[echoes[0].id] = 0
        # the first run reads all of it and buys what the points pay
        assert main.reads_of(main.event_shop_trade, self.CONF) >= self.full()
        assert main.bought == {echoes[1].id: 1035 // price}
        # after a purchase it is read again, up to the goods saved for
        last = main.view_of(max(GOODS.index(g) for g in echoes)) + 1
        assert main.balance < price
        assert main.reads_of(main.event_shop_trade, self.CONF) == last < self.full()
        # nothing it could pay: no scan while the points rise, until they pay one
        main.balance = price - 100
        main.reads_of(main.event_shop_trade, self.CONF)
        main.balance = price - 1
        assert main.reads_of(main.event_shop_trade, self.CONF) == 0
        main.balance = price
        main.bought = {}
        assert 0 < main.reads_of(main.event_shop_trade, self.CONF) and main.bought == {echoes[1].id: 1}

    def waiting(self, main):
        main.balance = 300
        main.event_shop_trade(self.CONF)
        assert main.reads_of(main.event_shop_trade, self.CONF) == 0

    def test_cut_purchase_is_looked_up(self, main, cut):
        # The last goods of the plan: the scan goes past the goods saved for
        self.waiting(main)
        goods = filter_wanted(GOODS, (*self.CONF.First, *self.CONF.Filter))
        goods = max(goods, key=GOODS.index)
        cut('shop_100101', goods, 2)
        main.left[goods.id] = 1
        main.reads = 0
        assert main.event_shop_trade(self.CONF) == [(goods, 1)] and main.reads >= self.full()

    def test_second_locked_goods_stays_in_the_record(self, main, monkeypatch):
        # The scan stops at the first one, too expensive, before the second one, locked: its points are still kept
        last = max(filter_wanted(GOODS, self.CONF.Filter), key=GOODS.index)
        conf = SimpleNamespace(First=(ECHO, last.cn), Filter=self.CONF.Filter)
        monkeypatch.setattr(event, 'event_record_set', lambda config, ident, **values: self.records[
            str(ident)].update(values))
        main.locked, main.balance = {last.id}, 300
        main.event_shop_trade(conf)
        assert self.records['10001']['shop_locked'] == [last.id]
        # points spent by hand: read again, up to the first one
        main.balance = 290
        assert 0 < main.reads_of(main.event_shop_trade, conf) < self.full()
        assert self.records['10001']['shop_locked'] == [last.id]
        # not named any more
        main.event_shop_trade(self.CONF)
        assert self.records['10001']['shop_locked'] == []

    def test_reading_gets_old(self, main, day):
        self.waiting(main)
        reads = []
        for date in range(24, 30):
            day.time = day.time.replace(day=date)
            main.balance += 10
            reads.append(main.reads_of(main.event_shop_trade, self.CONF))
        # read again on the third day, the skips before do not make it younger
        assert [n > 0 for n in reads] == [False, False, True, False, False, True]

    @pytest.mark.parametrize('first, balance, locked, bought, rest', [
        ((ECHO,), 1035, False, 2, 235), ((ECHO,), 1035, True, 0, 1035), ((ECHO,), 300, False, 0, 300),
        ((), 1035, False, 0, 1035)])
    def test_first_visit(self, main, monkeypatch, first, balance, locked, bought, rest):
        echoes = [g for g in GOODS if g.cn == ECHO]
        main.left[echoes[0].id] = 0
        main.balance, main.locked = balance, {echoes[1].id} if locked else set()
        del self.records['10001']
        monkeypatch.setattr(event, 'event_record_set', lambda config, ident, **values: self.records.setdefault(
            str(ident), {}).update(values))
        conf = SimpleNamespace(First=first, Filter=self.CONF.Filter)
        assert main.event_shop_trade(conf) == ([(echoes[1], bought)] if bought else [])
        # nothing but the goods named, and the rest is listed with the points left
        assert main.bought == ({echoes[1].id: bought} if bought else {}) and main.balance == rest
        record = self.records['10001']
        assert record['shop_seen'] == event.server_day() and record['shop_plan']
        assert record['shop_locked'] == ([echoes[1].id] if locked else [])
        # called again on that day: nothing
        assert main.reads_of(main.event_shop_trade, conf) == 0
        record['shop_seen'] = '2026-12-01'
        main.event_shop_trade(conf)
        others = set(main.bought) - {echoes[1].id}
        assert bool(others) is (not first or balance - 400 * echoes[1].limit >= 0)

    @pytest.fixture
    def growth(self, monkeypatch):
        """What the growth plan is short of, and what was counted for it"""
        out = SimpleNamespace(needs=[], fed=[])
        monkeypatch.setattr(PagedShop, 'growth_needs', lambda self, goods: out.needs)
        monkeypatch.setattr(PagedShop, 'growth_fed', lambda self, bought, needs: out.fed.append((bought, needs)))
        return out

    def test_first_visit_and_the_growth_plan(self, main, growth):
        # What stands behind `growth` comes after the tickets: not on the first day
        echoes = [g for g in GOODS if g.cn == ECHO]
        main.left[echoes[0].id] = 0
        del self.records['10001']
        growth.needs = [(('common_item', 1600034), 5)]
        conf = SimpleNamespace(First=(ECHO, 'growth', '特级星赐启辉礼盒'), Filter=self.CONF.Filter)
        assert main.event_shop_trade(conf) == [(echoes[1], 2)] and main.balance == 235
        assert growth.fed == [([(echoes[1], 2)], growth.needs)]

    def test_the_growth_plan_needs_more(self, main, growth):
        # The last reading holds, the needs are those of today
        main.left[1001501] = 0
        main.balance = 40
        conf = SimpleNamespace(First=('growth',), Filter=self.CONF.Filter)
        main.event_shop_trade(conf)
        assert main.reads_of(main.event_shop_trade, conf) == 0
        # 50 each: saved for
        growth.needs = [(('common_item', 1600035), 3)]
        assert main.reads_of(main.event_shop_trade, conf) == 0 and not main.bought
        growth.needs = [(('common_item', 1600034), 5)]
        assert main.reads_of(main.event_shop_trade, conf) > 0
        assert main.bought == {1001610: 2} and len(growth.fed) == 1
        # Not known what it needs: only what comes before it and tickets
        growth.needs, main.balance = None, 1035
        assert main.event_shop_trade(conf) == []

    def test_first_visit_cut_off(self, main, cut):
        # The run before ended in the middle of the purchase, the shop was not listed yet
        echo = [g for g in GOODS if g.cn == ECHO][1]
        del self.records['10001']
        cut('shop_100101', echo, echo.limit)
        main.left[echo.id], main.balance = echo.limit - 1, 300
        assert main.event_shop_trade(self.CONF) == [(echo, 1)] and not main.bought

    def test_points_spent_by_hand(self, main):
        self.waiting(main)
        main.balance = 330
        assert main.reads_of(main.event_shop_trade, self.CONF) == 0
        main.balance = 310
        assert main.reads_of(main.event_shop_trade, self.CONF) > 0

    @pytest.mark.parametrize('change', ['First', 'Filter', 'code', 'lang'])
    def test_change(self, main, day, change):
        self.waiting(main)
        conf = SimpleNamespace(**vars(self.CONF))
        if change == 'code':
            day.code = 'b'
        elif change == 'lang':
            lang.set_game_lang('jp')
        else:
            setattr(conf, change, {'First': (), 'Filter': self.CONF.Filter[::-1]}[change])
        assert main.reads_of(main.event_shop_trade, conf) >= self.full() > 3

    def test_last_days(self, main):
        self.waiting(main)
        self.days = 1
        assert main.reads_of(main.event_shop_trade, self.CONF) >= self.full()
        assert main.bought

    def test_locked(self, main):
        # Locked and named: its points are kept, and once they are there the page tells if it is on sale by now
        echoes = [g for g in GOODS if g.cn == ECHO]
        main.locked, main.left = {echoes[1].id}, {echoes[0].id: 0}
        self.waiting(main)
        main.balance = echoes[1].price
        assert main.reads_of(main.event_shop_trade, self.CONF) > 0 and not main.bought
        assert main.reads_of(main.event_shop_trade, self.CONF) > 0 and not main.bought
        main.locked = set()
        main.event_shop_trade(self.CONF)
        assert main.bought == {echoes[1].id: 1}

    def test_limit_not_read(self, main):
        # Nobody knows if it is sold out: no reading to wait on
        for goods in GOODS:
            if goods.cn == ECHO:
                main.left[goods.id] = -1
        main.balance = 300
        for _ in range(2):
            assert main.reads_of(main.event_shop_trade, self.CONF) >= self.full()

    @pytest.mark.parametrize('growth', [False, True])
    def test_early_plan_is_the_whole_plan(self, growth):
        rng = random.Random(4)
        early = 0
        for _ in range(400):
            order = tuple(rng.sample(sorted({g.cn for g in GOODS}), 4)) + ('gacha',)
            needs = []
            if growth:
                order = (*order[:rng.randrange(3)], 'growth', *order)
                needs = [(tuple(rng.choice(GOODS).item[:2]), rng.randrange(1, 40)) for _ in range(4)]
            left = {g: rng.choice([0, 0, 1, g.limit, -1]) for g in GOODS}
            locked = {g for g in GOODS if rng.random() < 0.1}
            cards = {g: ShopCard(goods=g, button=None, left=left[g], price=g.price, locked=g in locked) for g in GOODS}
            hold = [g for g in GOODS if g.cn == order[0]]
            wanted = filter_wanted(GOODS, order, needs=needs)
            balance = rng.randrange(0, 5000)
            shop_hold(cards, hold)
            # what was not read counts as on sale, the plan of the whole page only where all of it was read
            if any(left[g] < 0 and g not in locked for g in wanted):
                continue
            whole = plan_purchase(shop_offers(cards), balance, filter_text=order, save=True, stop=[], needs=needs)
            for n in range(1, len(GOODS)):
                seen = dict(list(cards.items())[:n])
                plan, decided = plan_decided(seen, wanted, balance, filter_text=order, save=True, needs=needs)
                if decided:
                    early += n < len(GOODS) - 10
                    assert plan == whole
                    assert whole == plan_purchase(
                        shop_offers(seen), balance, filter_text=order, save=True, stop=[], needs=needs)
        assert early > 50
