from tasks.home.keywords import HomeOrder
from tasks.home.order_plan import OrderRecord, board_stock, order_sig, plan_orders, raw_keys, source_rates


def item(ident):
    return 'common_item', ident


def order(ident):
    return next(o for o in HomeOrder.instances.values() if o.id == ident)


def demand(ident, have):
    o = order(ident)
    return o, have, o.needs[0][2]


# The board of 2026-12-17 04:07, 15/15, nothing submitted since 12-14
BOARD = [
    demand(1103062, 0),  # 古力炉大量委托 21 古力炉
    demand(1103053, 0),  # 镜铁锭大量供应 50
    demand(1103030, 118),  # 磨损部件大批收购 133
    demand(1103030, 118),
    demand(1103053, 0),
    demand(1103032, 47),  # 元素凝质大批收购 133
    demand(1103060, 0),  # 高级镜铁工艺品 15 公正之仪摆件
    demand(1103054, 8),  # 月麻布大量供应 30
    demand(1103061, 0),  # 高级皮革工艺品 35 拼色皮革风景画
    demand(1103024, 3),  # 星质原液大批收购 133
    demand(1103030, 118),
    demand(1103060, 0),
    demand(1103060, 0),
    demand(1103059, 28),  # 轻羽冠大量委托 28, ready
    demand(1104063, 0),  # 石矿特级委托 23 彩窗装饰
]
# What the cards of the buildings showed that run
STOCK = {
    item(303001): 11780, item(305001): 670, item(307001): 4665, item(303004): 2030, item(303007): 345,
    item(350006): 440, item(313013): 8, item(305901): 78, item(301000): 35000, item(303000): 42000,
    ('currency', 700): 5100, item(302001): 14000, item(302011): 3, item(300000): 5000,
}
# The 熔炼铺 and the 制革铺 were never crafted: the 工作台 does not make them, only the 工作室
ABSENT = {2020, 2021}


class Pace:
    """The ranch goods grew on the board: 磨损部件 107 -> 118 in 3 days, the others barely"""

    def pace(self, key):
        return {item(302017): 3.7, item(302026): 1.0, item(302011): 0.0}.get(key)


def names(assessments):
    return [a.order.cn for a in assessments]


class TestPlan:
    def plan(self, absent=ABSENT, record=None, **kwargs):
        rates = source_rates(raw_keys(BOARD), record)
        return plan_orders(BOARD, STOCK, rates, absent=absent, constructible=ABSENT, reserve=100, **kwargs)

    def test_board_1217(self):
        plan = self.plan(record=Pace())
        # the ready one is submitted, not planned
        assert '轻羽冠大量委托' not in names(plan.ranked)
        assert len(plan.ranked) == 14
        # 月麻布 waits for 66 月麻 of the farm and the shops (78 in stock, 100 kept)
        assert names(plan.focus) == ['月麻布大量供应', '镜铁锭大量供应', '镜铁锭大量供应', '高级镜铁工艺品']
        assert plan.focus[0].raw == {item(305901): 66}
        # the chains of the 熔炼铺 wait a day for the building, they are not hopeless
        assert plan.focus[1].blocked == {2020}
        assert 1 <= plan.focus[1].days < 2
        assert '古力炉大量委托' in names(plan.ranked[:8]) and '石矿特级委托' in names(plan.ranked[:8])
        # the stock of 磨损部件 goes to one order, 15 short at 3.7 a day; the two others need 133 each
        first = next(a for a in plan.ranked if a.order.cn == '磨损部件大批收购')
        assert first.raw == {item(302017): 15} and first.days < 5
        # worst first, the cheaper of two that never finish first
        assert names(plan.hopeless) == [
            '星质原液大批收购', '高级皮革工艺品', '元素凝质大批收购', '磨损部件大批收购', '磨损部件大批收购']
        assert plan.hopeless[0].days == float('inf')

    def test_pace_not_known(self):
        # the first run has no pace of the ranch goods: nothing is refreshed until the board was read for 12 hours
        plan = self.plan()
        assert plan.hopeless == []
        assert all(a.unknown for a in plan.ranked if a.order.cn == '磨损部件大批收购')

    def test_building_placed(self):
        plan = self.plan(absent=set(), record=Pace())
        assert plan.focus[1].blocked == set() and plan.focus[1].days < 0.1

    def test_building_impossible(self):
        # a building the homestead can not craft makes its orders hopeless
        rates = source_rates(raw_keys(BOARD), Pace())
        plan = plan_orders(BOARD, STOCK, rates, absent=ABSENT, constructible=(), reserve=100)
        assert '古力炉大量委托' in names(plan.hopeless)

    def test_levels(self):
        # HomeProduce.Orders without the senior orders: they are planned but not made
        plan = self.plan(record=Pace(), levels=[1, 2])
        assert all(a.order.level in (1, 2) for a in plan.focus)
        assert names(plan.focus) == ['月麻布大量供应', '镜铁锭大量供应', '镜铁锭大量供应', '磨损部件大批收购']

    def test_sig(self):
        # the same order of the three factions is one kind of card
        assert order_sig(order(1103030)) == order_sig(order(1113030))
        assert board_stock(BOARD)[0][item(302017)] == 118

    def test_board_shows_no_more_than_it_asks(self):
        # live 12-26: 蜜汁海量收购 500/500 with 12,000 there; 28 轻羽冠 of 28 are no count either
        key, honey = item(360005), next(
            o for o in HomeOrder.instances.values() if [need[1] for need in o.needs] == [360005])
        need = honey.needs[0][2]
        counts, least = board_stock([*BOARD, (honey, need, need)])
        assert least == {item(BOARD[13][0].needs[0][1]): 28, key: need} and not set(least) & set(counts)
        # a second card that lacks some shows all there is
        parts = order(1103030)
        assert board_stock([(parts, 50, 50), (parts, 118, 133)]) == ({item(302017): 118}, {})
        # the 月麻 of the cards stay for the other orders when one of the board asks for 50 of them
        flax = next(o for o in HomeOrder.instances.values() if [need[1] for need in o.needs] == [305901])
        for stock, short in ((STOCK, {item(305901): 66 - 28}), ({**STOCK, item(305901): 900}, {})):
            plan = plan_orders([(flax, 50, 50), demand(1103054, 8)], stock, {}, reserve=0)
            assert [a.raw for a in plan.ranked] == [short]


class TestRecord:
    def test_pace(self, tmp_path):
        from types import SimpleNamespace
        from module.config.config_file import ConfigFile
        record = OrderRecord.__new__(OrderRecord)
        record.file = ConfigFile('test', 'orders', folder=str(tmp_path))
        record.readonly = False
        record.stock, record.seen, record.least = {}, {}, {}
        day = 86400
        record.update({item(302017): 107}, now=0)
        assert record.pace(item(302017)) is None
        record.update({item(302017): 118}, now=3 * day)
        assert abs(record.pace(item(302017)) - 11 / 3) < 0.01
        # submitted: the count went down, the pace starts again
        record.update({item(302017): 0}, now=4 * day)
        assert record.pace(item(302017)) is None
        record.update({}, {item(360005): 500}, now=5 * day)
        record.save()
        config = SimpleNamespace(config_name='test', is_template_config=False)
        import tasks.home.order_plan as plan
        old = plan.ConfigFile
        plan.ConfigFile = lambda c, name: ConfigFile(c, name, folder=str(tmp_path))
        try:
            again = OrderRecord(config)
        finally:
            plan.ConfigFile = old
        assert again.amounts() == {item(302017): 0, item(360005): 500}
        assert again.least == {item(360005): (500, 5 * day)}

    def test_at_least(self):
        record = OrderRecord.__new__(OrderRecord)
        record.stock, record.seen, record.least = {}, {}, {}
        key = item(360005)
        record.update({}, {key: 500}, now=10)
        # there are 500, how many nobody knows: no count and no pace
        assert record.amounts() == {key: 500} and record.stock == {} and record.seen == {}
        record.update({key: 12000}, now=20)
        assert record.amounts() == {key: 12000} and record.least == {}
        record.update({}, {key: 500}, now=30)
        assert record.stock == {key: (12000, 20)} and record.least == {}
        # used up in between, and more again
        record.update({key: 80}, now=40)
        record.update({}, {key: 500}, now=50)
        assert record.amounts() == {key: 500} and record.stock[key] == (80, 40)
        # the card of a building is read after the board, its rows took some
        record.update({key: 300}, {key: 500}, now=60)
        assert record.amounts() == {key: 300} and record.least == {}


class TestUnread:
    def test_material_not_read(self):
        # the cards of the buildings not read yet: a chain short of a raw material is not judged hopeless
        rates = source_rates(raw_keys(BOARD), Pace())
        stock = {k: v for k, v in STOCK.items() if k != item(301000)}
        plan = plan_orders(BOARD, stock, rates, absent=ABSENT, constructible=ABSENT, reserve=100)
        assert '古力炉大量委托' in names(plan.ranked)
        assert '古力炉大量委托' not in names(plan.hopeless)

    def test_focus_reads(self):
        # nothing of the chains read: the two judged orders, then the unread ones with the fewest raw materials
        rates = source_rates(raw_keys(BOARD), Pace())
        plan = plan_orders(BOARD, {}, rates, absent=ABSENT, constructible=ABSENT, reserve=100)
        assert names(plan.focus) == ['月麻布大量供应', '磨损部件大批收购', '古力炉大量委托', '高级皮革工艺品']
        # 古力炉 (1890 尘石) and 高级皮革工艺品 (1575 破损的兽皮) are not judged: their buildings get read
        assert plan.focus[3].days > 7 and plan.focus[3].unknown
