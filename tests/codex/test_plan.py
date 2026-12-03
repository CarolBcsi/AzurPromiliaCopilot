import json

from module.config.config_file import ConfigFile
from tasks.codex.keywords import CodexShopEgg, EggHatch
from tasks.codex.plan import (
    LABOUR_PRIORITY, egg_rank, hatch_card, labour_best, labour_order, plan_egg_purchase, shop_eggs)
from tasks.codex.record import CodexRecord
from tasks.kibo.card import CARDS
from tasks.kibo.keywords import KiboEgg

WOLF, BEAVER, CALF, FOX = (KiboEgg.find(e) for e in ('小雪狼蛋', '河狸仔蛋', '焰哞哞蛋', '小芽狐蛋'))
DAWN = KiboEgg.find('曦光之蛋')
RANDOM = KiboEgg.find(20101001)  # 普通的恩赞奇波蛋
FIRE = KiboEgg.find(30102001)  # 普通奇波蛋·火
HINT = KiboEgg.find(40003001)  # 闪耀的奇波蛋·火, 似乎含有青华幼狐的气息
SPARROW = KiboEgg.find('火花雀蛋')


def record(collected):
    r = CodexRecord(ConfigFile('apc', 'codex', folder='/nonexistent'))
    r.update(collected, now=1)
    return r


class TestData:
    def test_hatch(self):
        assert EggHatch.find(WOLF.id).species == (500020,) and EggHatch.find(WOLF.id).sure
        assert len(EggHatch.find(DAWN.id).species) == 6 and EggHatch.find(DAWN.id).sure
        assert EggHatch.find(HINT.id).species == (500609,) and not EggHatch.find(HINT.id).sure
        assert EggHatch.find(RANDOM.id).species == ()
        # 苗鸡 has a special variant of the same name, the egg hatches the plain one
        assert EggHatch.find('苗鸡蛋').species == (500023,)

    def test_shop(self):
        eggs = shop_eggs()
        assert [g.cn for g in eggs] == ['小雪狼蛋', '河狸仔蛋', '焰哞哞蛋', '小芽狐蛋']
        assert all(g.cost == ('common_item', 502002, 75) and g.limit == 2 and g.refresh == (5, '1') for g in eggs)
        assert [g.hatch.species for g in eggs] == [(500020,), (500261,), (500244,), (500258,)]

    def test_labour(self):
        # 40-60 in 伐木 / 浇水 / 燃火 / 耕作
        assert [labour_best(s) for s in (500020, 500261, 500244, 500258)] == [60, 60, 60, 60]
        assert labour_best(198003) == 0


class TestEggRank:
    def test_order(self):
        # the codex has 小芽狐 and 火花雀 but not 河狸仔 nor 小雪狼
        r = record([500258, 500156])
        eggs = [RANDOM, FIRE, HINT, SPARROW, FOX, BEAVER, WOLF, DAWN]
        ranked = sorted(eggs, key=lambda e: egg_rank(e, r))
        # missing species first: 曦光之蛋 (six species the codex lacks, labour up to 75), then 河狸仔 (浇水, the most
        # wanted work type) and 小雪狼 (伐木), both 40-60; then the strong labour one the codex has
        assert ranked[:3] == [DAWN, BEAVER, WOLF]
        assert ranked[3] == FOX
        assert ranked[4] == SPARROW
        assert ranked[5] == HINT
        assert ranked[6:] == [FIRE, RANDOM]

    def test_unknown_codex(self):
        # never read: nothing counts as missing, labour first
        r = CodexRecord(ConfigFile('apc', 'codex', folder='/nonexistent'))
        assert sorted([RANDOM, SPARROW, WOLF], key=lambda e: egg_rank(e, r)) == [WOLF, SPARROW, RANDOM]


class TestHatchCard:
    def test_cheapest_above_reserve(self):
        white, green, green2, blue = CARDS[0], CARDS[1], CARDS[2], CARDS[3]
        assert hatch_card({white: 0, green: 69, blue: 52}, reserve=20) == green
        assert hatch_card({white: 25, green: 69}, reserve=20) == white
        assert hatch_card({green: 20, green2: 30}, reserve=20) == green2

    def test_never_strong_cards(self):
        purple, gold = CARDS[5], CARDS[8]
        assert hatch_card({purple: 40, gold: 40}, reserve=0) is None
        assert hatch_card({}, reserve=0) is None


class TestPurchase:
    def offers(self, left=2):
        return [(g, left) for g in shop_eggs()]

    def test_missing_first(self):
        r = record([500258, 500020])
        plan = plan_egg_purchase(self.offers(), r, shells=400, reserve=50)
        # 350 to spend: one 河狸仔 and one 焰哞哞 (missing) first, then their second eggs: 4 x 75 = 300
        assert [(g.cn, n) for g, n in plan] == [('河狸仔蛋', 2), ('焰哞哞蛋', 2)]

    def test_one_each_first(self):
        # the account of 2026-12-03: 148 shells after one 河狸仔蛋 (not hatched yet), 河狸仔 / 小雪狼 / 焰哞哞 missing.
        # The egg bought this week covers 河狸仔; 焰哞哞 (燃火) is wanted more than 小雪狼 (伐木)
        r = record([500258])
        offers = [(g, 1 if g.cn == '河狸仔蛋' else 2) for g in shop_eggs()]
        plan = plan_egg_purchase(offers, r, shells=148, reserve=50)
        assert [(g.cn, n) for g, n in plan] == [('焰哞哞蛋', 1)]
        plan = plan_egg_purchase(offers, r, shells=300, reserve=50)
        assert [(g.cn, n) for g, n in plan] == [('焰哞哞蛋', 1), ('小雪狼蛋', 1), ('河狸仔蛋', 1)]
        # missing only: one egg of each species not covered this week
        plan = plan_egg_purchase(offers, r, shells=1000, reserve=50, policy='missing')
        assert [(g.cn, n) for g, n in plan] == [('焰哞哞蛋', 1), ('小雪狼蛋', 1)]

    def test_labour(self):
        r = record([500258, 500020, 500261, 500244])
        plan = plan_egg_purchase(self.offers(), r, shells=1000, reserve=50)
        # by the work type the homestead needs most: 浇水, 燃火, 耕作, 伐木
        assert [(g.cn, n) for g, n in plan] == [('河狸仔蛋', 2), ('焰哞哞蛋', 2), ('小芽狐蛋', 2), ('小雪狼蛋', 2)]
        assert plan_egg_purchase(self.offers(), r, shells=1000, reserve=50, policy='missing') == []
        # the codex has them all and 300 shells: 3 eggs, the most wanted work types first
        plan = plan_egg_purchase(self.offers(), r, shells=300, reserve=50)
        assert [(g.cn, n) for g, n in plan] == [('河狸仔蛋', 2), ('焰哞哞蛋', 1)]

    def test_limits_and_reserve(self):
        r = record([])
        assert plan_egg_purchase(self.offers(left=0), r, shells=1000, reserve=50) == []
        assert plan_egg_purchase(self.offers(), r, shells=124, reserve=50) == []
        plan = plan_egg_purchase(self.offers(left=1), r, shells=200, reserve=50)
        assert sum(n for _, n in plan) == 2
        assert all(isinstance(g, CodexShopEgg) for g, _ in plan)


class TestLabourOrder:
    def test_no_file(self, tmp_path):
        assert labour_order(file=ConfigFile('none', 'labour', folder=str(tmp_path))) == LABOUR_PRIORITY

    def test_short_first(self, tmp_path):
        # HomeLabour's file: 伐木 has 2 places and 0 kibo, 耕作 3 places 2 kibo; 浇水 is covered
        file = tmp_path / 'apc.labour.json'
        file.write_text(json.dumps({'version': 1, 'time': 1, 'types': {
            '6': {'name': '浇水', 'places': 1, 'pool': 2}, '3': {'name': '伐木', 'places': 2, 'pool': 0},
            '5': {'name': '耕作', 'places': 3, 'pool': 2}}}), encoding='utf-8')
        order = labour_order(file=ConfigFile('apc', 'labour', folder=str(tmp_path)))
        assert order[:2] == (3, 5) and order[2:] == tuple(t for t in LABOUR_PRIORITY if t not in (3, 5))
        # then 小雪狼 (伐木) comes first of the shop eggs
        r = record([500258, 500020, 500261, 500244])
        plan = plan_egg_purchase([(g, 2) for g in shop_eggs()], r, shells=200, reserve=50, order=order)
        assert [(g.cn, n) for g, n in plan] == [('小雪狼蛋', 2)]
