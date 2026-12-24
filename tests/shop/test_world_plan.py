import datetime

from tasks.planner.model import EXP, FRUIT, UNI, CharacterState, GearState, Need, Plan, Targets
from tasks.shop.keywords import ShopGoods
from tasks.shop.planner import WORLD_FILTER_DEFAULT, goods_class
from tasks.shop.world import WORLD_NPCS
from tasks.shop.world_plan import (
    exp_caps, gear_uni_most, goods_left, held_back, plan_week_uni, unread_uni, world_plan)

NOON = datetime.datetime(2026, 12, 16, 12, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))


class ServerTime:
    """Reset 04:00 today, Monday 04:00 this week"""

    def now(self):
        return NOON

    def get_last_update(self, cond):
        if cond.startswith('weekday'):
            return NOON.replace(day=14, hour=4)
        return NOON.replace(hour=4)


def goods(shop, name):
    return next(g for g in ShopGoods.instances.values() if g.shop == shop and g.cn == name)


def npc(name):
    return next(n for n in WORLD_NPCS if n.name == name)


def names(plan):
    return {n.name: sorted((g.cn, c) for g, c in got) for n, got in plan.items()}


def test_unread_gear_keeps_its_uni():
    # Gear the Planner could not read is in no need of the plan: its 尤尼 is kept, not spent
    read, unread = GearState(slot=1, gear=1469011, level=12), GearState(slot=2, gear=0)
    plan = Plan(characters=[CharacterState(name='末音', level=70, exp=0, gear=(read, unread)),
                            CharacterState(name='莉莉', level=70, exp=0, gear=(unread, unread))],
                targets=[Targets(), Targets(gear=False)])
    assert unread_uni(plan) == gear_uni_most() >= 50000
    plan.characters[0].gear = (read,)
    assert unread_uni(plan) == 0
    # In no plan at all, and one of the plan before
    plan.unread = ['team row 3', '末音']
    assert unread_uni(plan) == 5 * gear_uni_most()


def test_classes():
    assert goods_class(goods(1110, '特级星赐启辉礼盒')) == 'runes'
    assert goods_class(goods(1110, '萦光的灵粹')) == 'materials'
    assert goods_class(goods(1212, '青涩的源脉果')) == 'kibo'
    assert goods_class(goods(1120, '丝绒的回响')) == 'kibo'
    assert goods_class(goods(1212, '清莹的星脉结晶')) == 'exp'
    assert goods_class(goods(1110, '珍贵的星结卡')) == 'cards'
    assert goods_class(goods(1212, '破晓序曲')) == 'gear'
    assert goods_class(goods(130200, '圣域王者')) == 'books'
    for name in ('软木', '风铜矿', '白糖', '细碎的星结之辉'):
        assert goods_class(goods(1110, name)) == 'home'
    assert goods_class(goods(1211, '月麻')) == 'home'
    assert goods_class(goods(1000, '红果')) == 'home'


def test_npc_positions():
    # the objects of the scene tables (to 0.1 m), the same spots as the big map markers
    expect = {'SproutTown': (-209.14, -573.379), 'SproutTraveller': (-126.992, -375.682),
              'FrisTown': (271.59, 814.05), 'FrisBooks': (286.779, 759.941), 'FrisTraveller': (615.484, 874.918),
              'VillageFruit': (20.274, -1.127)}
    for name, (x, z) in expect.items():
        px, pz = npc(name).position
        assert abs(px - x) < 0.1 and abs(pz - z) < 0.1


def test_left():
    box = goods(1110, '特级星赐启辉礼盒')
    wood = goods(1110, '软木')
    echo = goods(1120, '丝绒的回响')
    st = ServerTime()
    today = NOON.timestamp()
    yesterday = today - 86400
    assert goods_left(box, {}, st) == 2
    # a permanent limit never refreshes; sold out is looked at again after 7 days
    assert goods_left(box, {str(box.id): [1, yesterday - 86400 * 30]}, st) == 1
    assert goods_left(box, {str(box.id): [0, yesterday]}, st) == 0
    assert goods_left(box, {str(box.id): [0, yesterday - 86400 * 30]}, st) == 2
    # a daily read of today stands, one of yesterday is refreshed
    assert goods_left(wood, {str(wood.id): [5, today]}, st) == 5
    assert goods_left(wood, {str(wood.id): [5, yesterday]}, st) == 35
    # weekly: read on Tuesday 15th, still this week
    assert goods_left(echo, {str(echo.id): [0, yesterday]}, st) == 0
    assert goods_left(echo, {str(echo.id): [0, today - 86400 * 4]}, st) == 1


def test_plan_needs_only():
    """Materials only for a need of the homestead, experience only for a need of the plan, gear and books never"""
    caps, worth = exp_caps(0, 0)
    caps[('common_item', 305901)] = 66  # 月麻
    caps[('common_item', 300000)] = 10  # 软木
    plan = world_plan(WORLD_NPCS, 10 ** 7, {}, ServerTime(), filter_text=WORLD_FILTER_DEFAULT, caps=caps,
                      worth=worth)
    got = names(plan)
    assert ('月麻', 35) in got['SproutTraveller']
    assert ('软木', 10) in got['SproutTown']
    assert not any(c in ('纤维', '尘石', '红果') for c, _ in got['SproutTown'])
    assert 'VillageFruit' not in got and 'FrisBooks' not in got
    assert not any(name in ('清莹的星脉结晶', '微甜星语果', '破晓序曲') for name, _ in got['SproutTraveller'])
    assert ('特级星赐启辉礼盒', 2) in got['SproutTown'] and ('特级星赐启辉礼盒', 3) in got['FrisTown']
    assert ('青涩的源脉果', 1) in got['SproutTraveller'] and ('丝绒的回响', 1) in got['FrisTown']


def test_plan_budget_order():
    """星赐 boxes before 灵粹 before cards, within the 尤尼 above the reserve"""
    plan = world_plan(WORLD_NPCS, 160000, {}, ServerTime(), filter_text=WORLD_FILTER_DEFAULT, caps={}, reserve=10000)
    got = {g.cn: 0 for n in plan for g, _ in plan[n]}
    for n in plan:
        for g, c in plan[n]:
            got[g.cn] += c
    # 5 boxes 125000, then kibo: 源脉果 10000 x2, 回响 2000: 147000 of 150000
    assert got['特级星赐启辉礼盒'] == 5
    assert got.get('萦光的灵粹', 0) == 0
    assert sum(g.price * c for n in plan for g, c in plan[n]) <= 150000


def test_plan_record():
    """Permanent goods sold out on an earlier visit leave the plan"""
    box = goods(1110, '特级星赐启辉礼盒')
    essence = goods(1110, '萦光的灵粹')
    cards = goods(1110, '珍贵的星结卡')
    record = {str(g.id): [0, NOON.timestamp() - 3600] for g in (box, essence, cards)}
    plan = world_plan(WORLD_NPCS, 10 ** 6, record, ServerTime(), filter_text=WORLD_FILTER_DEFAULT, caps={})
    assert 'SproutTown' not in names(plan)


def test_exp_caps():
    caps, worth = exp_caps(2600, 0)
    assert worth[('common_item', 400001)] == (EXP, 500) and worth[('common_item', 400002)] == (EXP, 2000)
    plan = world_plan(WORLD_NPCS, 10 ** 6, {}, ServerTime(), filter_text='exp', caps=caps, worth=worth)
    got = names(plan)
    # 2600 short: the better crystal first (纯澈 2000), then 清莹 500 for the 600 left; no 星语果, no kibo short
    assert got == {'FrisTraveller': [('纯澈的星脉结晶', 1)], 'SproutTraveller': [('清莹的星脉结晶', 1)]}
    # less than one item short: one
    got = names(world_plan(WORLD_NPCS, 10 ** 6, {}, ServerTime(), filter_text='exp', caps={EXP: 300, FRUIT: 0},
                           worth=worth))
    assert sum(c for v in got.values() for _, c in v) == 1
    plan = world_plan(WORLD_NPCS, 10 ** 6, {}, ServerTime(), filter_text='exp', caps={EXP: 0, FRUIT: 0}, worth=worth)
    assert not plan


def test_held_back():
    plan = world_plan(WORLD_NPCS, 10 ** 6, {}, ServerTime(), filter_text='runes', caps={})
    town, fris = npc('SproutTown'), npc('FrisTown')
    assert held_back(plan, {town}) == 75000
    assert held_back(plan, {town, fris}) == 0


def test_week_uni():
    plan = Plan(needs=[
        Need(item=EXP, amount=1000, owner='A', part='level'),
        Need(item=UNI, amount=500, owner='A', part='level'),
        Need(item=('common_item', 1), amount=10, owner='A', part='gear'),
        Need(item=UNI, amount=9000, owner='A', part='gear'),
        Need(item=UNI, amount=300, owner='B', part='soul'),
    ])
    # A level closes in 3 days, A gear never (no source), B soul needs only 尤尼
    assert plan_week_uni(plan, [3., 0., -1., 0., 0.]) == 800
    assert plan_week_uni(plan, [9., 0., 2., 0., 0.]) == 9300
