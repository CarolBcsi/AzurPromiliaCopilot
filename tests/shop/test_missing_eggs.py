from types import SimpleNamespace

import pytest

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.home.hatch_rows import HatchRows
from tasks.kibo.keywords import KiboSpecies
from tasks.map.route.extra import regional_explore_kibos
from tasks.shop import missing_eggs
from tasks.shop.keywords import Shop_502, ShopGoods
from tasks.shop.mall import MallShop
from tasks.shop.planner import CRISIS_FILTER_DEFAULT, Offer, plan_purchase
from tasks.shop.ui import ShopCard

SNOW, FLOWER = ShopGoods.find(502005), ShopGoods.find(502002)
SUPPLIES = (502015, 502016)


def buy(balance, sold=(), eggs=(SNOW, FLOWER), text=CRISIS_FILTER_DEFAULT, **kwargs):
    offers = [Offer(goods=g, left=0 if g.id in sold else g.limit) for g in Shop_502.goods]
    return {g.id: n for g, n in plan_purchase(offers, balance, text, missing_eggs=eggs, **kwargs)}


class TestPlan:
    def test_place(self):
        # The supplies of the week first, then one egg, then 灵粹
        assert buy(92 + 80 + 120) == {502015: 1, 502016: 4, SNOW.id: 1, 502009: 1}
        assert SNOW.id not in buy(92 + 80 + 120, eggs=())
        # Sold out this month: the next one of the list
        assert buy(80, sold=(*SUPPLIES, SNOW.id)) == {FLOWER.id: 1}

    def test_next_supplies_stay(self):
        keep = Shop_502.goods
        assert buy(171, sold=SUPPLIES, keep=keep) == {}
        assert buy(172, sold=SUPPLIES, keep=keep) == {SNOW.id: 1}
        # What is over the price of the egg is free for 灵粹
        assert buy(171 + 120, sold=SUPPLIES, keep=keep) == {SNOW.id: 1, 502010: 2, 502012: 1, 502013: 4}
        assert buy(79 + 10, sold=SUPPLIES) == {SNOW.id: 1, 502013: 4}

    def test_fillers_wait_for_the_egg(self):
        assert buy(79, sold=SUPPLIES) == {} and buy(79, sold=SUPPLIES, eggs=())

    @pytest.mark.parametrize('text, plan', [
        ('gacha', {SNOW.id: 1}), ('training', {502015: 1, 502016: 4, SNOW.id: 1}),
        # The order of the player: the eggs in front, or 灵粹 before the supplies
        ('eggs > training > materials', {SNOW.id: 1, FLOWER.id: 1, 502015: 1}),
        ('materials > training', {502009: 1, 502010: 1, 502013: 1}),
    ])
    def test_any_filter(self, text, plan):
        assert buy(92 + 80, text=text) == plan


class TestMissing:
    @pytest.fixture
    def shop(self, tmp_path, monkeypatch):
        main = MallShop(Config('template'), device=object())
        main.enabled = main.incubate = True
        monkeypatch.setattr(main.config, 'is_task_enabled', lambda task: main.enabled)
        monkeypatch.setattr(main.config, 'cross_get', lambda *args, default: main.incubate)
        main.names = ['蓝宝刺']
        monkeypatch.setattr(missing_eggs, 'open_gains',
                            lambda config: {KiboSpecies.find(name).id: 1. for name in main.names})
        main.unread = set()
        monkeypatch.setattr(missing_eggs.KiboCatchRecord, 'for_config', classmethod(
            lambda cls, config: SimpleNamespace(count=lambda s: None if s in main.unread else 5)))
        file = ConfigFile('apc', 'hatch_rows', folder=str(tmp_path))
        monkeypatch.setattr(HatchRows, 'for_config', classmethod(lambda cls, config: cls(file)))
        return main

    def test_eggs(self, shop):
        assert shop.missing_eggs(Shop_502.goods) == [SNOW]
        shop.names = []
        assert shop.missing_eggs(Shop_502.goods) == []
        # None hatches from an egg on sale
        shop.names = ['菜鸡']
        assert shop.missing_eggs(Shop_502.goods) == []

    def test_only_the_last_species(self, shop):
        few = ['蓝宝刺', '烈豹', '炎豹', '环尾猴', '粒扎德']
        shop.names = few
        assert SNOW in shop.missing_eggs(Shop_502.goods)
        shop.names = [*few, '灼加野猪']
        assert shop.missing_eggs(Shop_502.goods) == []

    def test_numbers_never_read_count_as_missing(self, shop):
        others = [s for s in regional_explore_kibos() if s != KiboSpecies.find('蓝宝刺').id]
        shop.unread = set(others[:4])
        assert shop.missing_eggs(Shop_502.goods) == [SNOW]
        shop.unread = set(others[:5])
        assert shop.missing_eggs(Shop_502.goods) == []

    def test_needs_the_hatchery(self, shop):
        shop.incubate = False
        assert shop.missing_eggs(Shop_502.goods) == []
        shop.incubate, shop.enabled = True, False
        assert shop.missing_eggs(Shop_502.goods) == []

    def test_one_until_it_is_hatched(self, shop):
        shop.missing_egg_bought(FLOWER)
        shop.missing_egg_bought(ShopGoods.find(502010))
        assert shop.missing_eggs(Shop_502.goods) == [SNOW]
        shop.missing_egg_bought(SNOW)
        assert shop.missing_eggs(Shop_502.goods) == []

    @pytest.mark.parametrize('on, cut_off', [(True, False), (False, False), (True, True)])
    def test_trade(self, shop, monkeypatch, on, cut_off):
        cards = {g: ShopCard(g, None, 0 if g.id in SUPPLIES else g.limit, g.price) for g in Shop_502.goods}
        balance = iter([211, 100, 211, 211])
        patches = dict(
            mall_goto=lambda shop: None, shop_balance=lambda read: next(balance), shop_page=lambda: None,
            shop_page_shown=lambda *args, **kwargs: True,
            shop_scan=lambda *args, **kwargs: cards, growth_needs=lambda goods: None,
            shop_buy=lambda grid, dialog, card, count, candidates, receipt: count,
            shop_find=lambda grid, goods, *args, **kwargs: cards[goods],
            _kibo_planner_shop_hints=lambda: (None, None))
        for name, value in patches.items():
            monkeypatch.setattr(shop, name, value)
        # An egg of an earlier run that was cut off is told now: no second one next to it
        notes = [{'id': SNOW.id, 'count': 1, 'time': 0}] if cut_off else []
        monkeypatch.setattr('tasks.shop.clerk.ShopReceipt', lambda *args: SimpleNamespace(
            pending=lambda: list(notes), result=lambda goods, count: notes.clear()))
        monkeypatch.setattr(shop, 'shop_settle_receipt', lambda *args, **kwargs: (1, False, True))
        shop.config.override(ShopCrisis_MissingEggs=on, ShopCrisis_Filter=CRISIS_FILTER_DEFAULT)
        bought = [shop.mall_trade(Shop_502, shop.config.ShopCrisis) for _ in range(2)]
        assert [sum(n for g, n in plan if g == SNOW) for plan in bought] == [int(on), 0]
