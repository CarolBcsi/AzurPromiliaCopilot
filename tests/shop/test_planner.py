from module.config.config_file import ConfigFile
from tasks.codex.record import CodexRecord
from tasks.shop.keywords import Shop, ShopGoods
from tasks.shop.planner import Offer, goods_class, parse_filter, plan_purchase

SHINY = (200022, 200023, 200024, 200025, 200026)


def offers(*shops, left=None):
    return [Offer(goods=g, left=g.limit if left is None else left) for s in shops for g in Shop.find(s).goods]


def names(plan):
    return [(g.cn, n) for g, n in plan]


def spent(plan, gacha=None):
    return sum(g.price * n for g, n in plan if gacha is None or (goods_class(g) == 'gacha') == gacha)


def record(collected):
    r = CodexRecord(ConfigFile('apc', 'codex', folder='/nonexistent'))
    r.update(collected, now=1)
    return r


class TestClasses:
    def test_classes(self):
        cls = {g.cn: goods_class(g) for g in ShopGoods.instances.values()}
        assert cls['纯粹忆痕'] == 'gacha'
        assert cls['高级星赐启辉礼盒'] == 'runes' and cls['追忆的丝绪'] == 'runes' and cls['耕种之时'] == 'runes'
        assert cls['织造图谱'] == 'gear' and cls['未竟的征途'] == 'gear'
        assert cls['潜能训练补给*100'] == 'kibo' and cls['恒光之蛋·自选'] == 'kibo' and cls['小雪狼的回响'] == 'kibo'
        assert cls['萦光的灵粹'] == 'materials' and cls['纯澈的星脉结晶'] == 'exp'
        assert cls['小雪狼蛋'] == 'eggs' and cls['闪耀的奇波蛋·火'] == 'eggs'
        assert cls['惊雷锐冠'] == 'evolution' and cls['苗鸡玩偶'] == 'gifts' and cls['炽烈图腾'] == 'buildings'
        # never: stamina, the permit, vehicles, the 幻彩 card, premium prices
        for never in ('原初水滴', '家园扩建许可', '轻盈的初次邂逅', '幻彩的星结卡', '星空奇蛋·载具'):
            assert cls[never] == 'never', never
        assert all(goods_class(g) == 'never' for g in Shop.find(403).goods)

    def test_filter(self):
        assert parse_filter('gacha > runes\n> eggs > nonsense') == ['gacha', 'runes', 'eggs']
        # the value of a filter-order arg
        assert parse_filter(('runes', 'eggs', 'nonsense')) == ['runes', 'eggs']


class TestShiny:
    def test_week(self):
        # a fresh week at 星识 25: coins 389000, reserve 20000, 50000 a week for all but the tickets
        plan = plan_purchase(offers(*SHINY), balance=389000, level=25, reserve=20000, budget=50000)
        bought = dict(names(plan))
        # the three ticket tiers open at 星识 10 / 15 / 25, 72000 in all, outside the cap
        tickets = [(g.id, n) for g, n in plan if goods_class(g) == 'gacha']
        assert tickets == [(2030101, 2), (2030201, 2), (2030301, 2)]
        assert spent(plan, gacha=True) == 72000
        assert spent(plan, gacha=False) <= 50000
        for never in ('原初水滴', '家园扩建许可', '惊雷锐冠', '苗鸡玩偶', '炽烈图腾', '幻彩的星结卡'):
            assert never not in bought
        # expensive repeat tiers stay: 追忆的丝绪 weekly at 4000 (its cheapest tier is 1000), 恩赞蛋 at 6000
        ids = {g.id for g, _ in plan}
        assert 2030311 not in ids and 2040305 not in ids and 2040306 not in ids
        # steady income: the goods of the week come before the permanent ones
        periods = [g.period for g, _ in plan if goods_class(g) != 'gacha']
        assert periods[0] in ('daily', 'weekly', 'monthly')
        first_permanent = periods.index('permanent')
        assert all(p == 'permanent' for p in periods[first_permanent:])

    def test_tickets_outside_cap(self):
        plan = plan_purchase(offers(200022), balance=389000, level=25, reserve=20000, budget=0)
        assert [g.id for g, _ in plan] == [2030101, 2030201, 2030301]

    def test_reserve(self):
        # 10000 to spend above the reserve: two tickets at 3000 and one more
        plan = plan_purchase(offers(200022), balance=30000, level=25, reserve=20000, budget=0)
        assert [(g.id, n) for g, n in plan] == [(2030101, 2), (2030201, 1)]

    def test_bought_before(self):
        # the cheap tiers bought last week (none left): the 星识 25 tier only
        o = [Offer(goods=g, left=0 if g.id in (2030101, 2030201) else g.limit) for g in Shop.find(200022).goods]
        plan = plan_purchase(o, balance=389000, level=25, reserve=20000, budget=0)
        assert [(g.id, n) for g, n in plan] == [(2030301, 2)]


class TestSpecialExchange:
    def test_finite_shells(self):
        # 73 精致的贝壳, a finite currency: the value class alone decides, the best box first
        plan = plan_purchase(offers(130100), balance=73, steady=False, level=25)
        assert names(plan) == [('高级星赐启辉礼盒', 2), ('中级星赐启辉礼盒', 1), ('初级星赐启辉礼盒', 2)]
        assert spent(plan) <= 73

    def test_eggs_by_codex(self):
        # eggs only: one egg of each missing species first, the codex has 小芽狐 and 小雪狼; the rest of the 400
        # buys a labour egg, 小芽狐 (耕作) before 小雪狼 (伐木)
        plan = plan_purchase(offers(130100), balance=400, steady=False, filter_text='eggs',
                             record=record([500258, 500020]))
        assert names(plan) == [('河狸仔蛋', 2), ('焰哞哞蛋', 2), ('小芽狐蛋', 1)]
        # one 河狸仔蛋 bought this week covers its species until it hatches
        o = [Offer(goods=g, left=1 if g.cn == '河狸仔蛋' else g.limit) for g in Shop.find(130100).goods]
        plan = plan_purchase(o, balance=148, steady=False, filter_text='eggs', record=record([500258]))
        assert names(plan) == [('焰哞哞蛋', 1)]


class TestCrisis:
    def test_month(self):
        # 500 钥晶片: the weekly 潜能训练补给 first, eggs last
        plan = plan_purchase(offers(502), balance=500, level=25)
        assert plan[0][0].cn == '潜能训练补给*100' and plan[0][1] == 1
        assert all(goods_class(g) != 'eggs' for g, _ in plan)
        assert spent(plan) <= 500
        # locked above 星识 25: 无瑕的星结卡 (45), 冰鳞之蛋 (30), the second 潜能 good (40)
        ids = {g.id for g, _ in plan}
        assert not ids & {502008, 502017, 502016}
