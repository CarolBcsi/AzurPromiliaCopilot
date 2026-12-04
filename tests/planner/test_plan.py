"""
The growth plan from fixtures of the account (the team of 2026-12-04: 涂山小玉 Lv60, 末音 Lv54, the avatar Lv51 at
星识等级 30) and of the stages, without a device.
"""
from dataclasses import dataclass
from typing import Tuple

import pytest

from tasks.grow.keywords import GrowLine, Soul
from tasks.planner.farm import (
    Source, best_source, closes, eta_text, farm_days, farm_next, fight_difficulty, item_days, need_reason, owner_days,
    prices)
from tasks.planner.model import (
    AVATAR, EXP, FRUIT, UNI, CharacterState, Need, Plan, SoulState, Targets, allocate, auto_order, bill_level,
    character_bill, item_amount, item_key, level_cap, next_level_cap, order_needs, plan_needs, soul_target)

ESSENCE = ('common_item', 1600033)


def soul_of(rarity):
    return min((s for s in Soul.instances.values() if s.rarity == rarity), key=lambda s: s.id)


def team():
    """The team as Grow read it on 12-04 after its run, the weakest first"""
    return [
        CharacterState(name=AVATAR, level=51, exp=3720, kibo=50, row=2, hp=5146,
                       soul=SoulState(soul=soul_of(4).id, level=40, exp=0, cap=50)),
        CharacterState(name='末音', level=54, exp=120, kibo=50, row=1, hp=4117,
                       soul=SoulState(soul=soul_of(3).id, level=30, exp=0, cap=50)),
        CharacterState(name='涂山小玉', level=60, exp=0, kibo=50, row=0, hp=4500,
                       soul=SoulState(soul=soul_of(2).id, level=50, exp=0, cap=50)),
    ]


class TestBill:
    def test_caps(self):
        # 星识 30: characters and kibo to Lv60, 61-70 need 星识 40
        assert level_cap(30) == 60
        assert level_cap(25) == 50
        assert next_level_cap(30) == 70
        assert level_cap(30, GrowLine.kibo()) == 60

    def test_level(self):
        # 末音 Lv54 120/6100 -> 60: 6100 + 6400 + 6700 + 7000 + 7300 + 7600 - 120
        assert bill_level(team()[1], 60) == [(EXP, 40980), (UNI, 8196)]
        assert bill_level(team()[0], 60) == [(EXP, 53880), (UNI, 10776)]
        assert bill_level(team()[2], 60) == []

    def test_soul_breakthrough(self):
        soul = soul_of(4)
        # Rank 2 (cap 50) -> 3 (cap 60) costs 12500 尤尼 and needs 星识 30; rank 3 -> 4 needs 星识 40
        assert soul_target(soul, 50, 30) == (60, 12500)
        assert soul_target(soul, 50, 25) == (50, 0)
        assert soul_target(soul, 30, 30) == (60, 10000 + 12500)

    def test_character(self):
        bill = character_bill(team()[1], Targets(), 30)
        assert bill['level'] == [(EXP, 40980), (UNI, 8196)]
        line = soul_of(3).line
        assert bill['soul'][0] == (EXP, line.exp_to(30, 0, 60))
        assert bill['kibo'] == [(FRUIT, GrowLine.kibo().exp_to(50, 0, 60))]
        # The levels 61-70 for later: from the cap of 星识 30 to the one of 星识 40
        assert bill['next'][0] == (EXP, GrowLine.hero().exp_to(60, 0, 70))

    def test_capped_member(self):
        bill = character_bill(team()[2], Targets(), 30)
        assert 'level' not in bill
        # Its 灵子 at 50 / 50 passes to rank 3 at 星识 30
        assert bill['soul'][0] == (EXP, soul_of(2).line.exp_to(50, 0, 60))

    def test_set_level(self):
        bill = character_bill(team()[1], Targets(level=56, soul=False, kibo=False), 30)
        assert bill == {'level': [(EXP, 6100 + 6400 - 120), (UNI, int((6100 + 6400 - 120) * 0.2))]}

    def test_items(self):
        assert item_key(('common_item', 400002, 4)) == EXP
        assert item_amount(('common_item', 400002, 4)) == 8000
        assert item_key(('common_item', 402001, 1)) == FRUIT
        assert item_key(('currency', 2, 15500)) == UNI
        assert item_amount(('currency', 2, 15500)) == 15500


class TestOrder:
    def test_auto_order(self):
        # The weakest first: the lowest level
        assert [s.name for s in auto_order(team()[::-1])] == [AVATAR, '末音', '涂山小玉']

    def test_auto_parts_first(self):
        states = team()
        needs = plan_needs(states, [Targets()] * 3, 30, 'auto', stock={})
        # The levels of the team before any 灵子, the 灵子 before the kibo, the next cap last
        parts = [(n.part, n.owner) for n in needs if n.item == EXP]
        assert parts[:2] == [('level', AVATAR), ('level', '末音')]
        assert parts[2][0] == 'soul'
        assert parts[-1][0] == 'next'
        weights = [n.weight for n in needs]
        assert weights[0] == 1.0
        assert weights == sorted(weights, reverse=True) or all(n.part == 'next' for n in needs if n.weight < 0.01)

    def test_custom_character_first(self):
        needs = plan_needs(team(), [Targets(next_cap=False)] * 3, 30, 'custom', stock={})
        owners = [n.owner for n in needs]
        # One character's whole bill before the next one
        assert owners.index('末音') > max(i for i, o in enumerate(owners) if o == AVATAR)

    def test_allocate(self):
        needs = order_needs([('a', {'level': [(EXP, 1000)]}), ('b', {'level': [(EXP, 3000)]})], 'auto')
        allocate(needs, {EXP: 1500})
        assert [n.short for n in needs] == [0, 2500]


@dataclass
class Step:
    difficulty: int
    stamina: int
    unlock: str
    rewards: Tuple[tuple, ...]


class Stage:
    """A stage family as the keywords give it"""

    def __init__(self, cn, steps):
        self.cn = cn
        self.steps = steps
        self.difficulties = tuple(s.difficulty for s in steps)

    def stage(self, difficulty):
        return [s for s in self.steps if s.difficulty == difficulty][0]


# 基础材料 III at 星识 30, from dungeon_material.rewardShow
SILVER = Stage('银光闪闪', [Step(3, 30, '2004#25', (('currency', 10, 300), ('currency', 2, 21000)))])
CRYSTAL = Stage('结晶萃取', [Step(3, 30, '2004#25', (
    ('currency', 10, 300), ('common_item', 400002, 4), ('common_item', 400001, 4), ('common_item', 400000, 4)))])
FORGE = Stage('千锤百炼', [Step(3, 30, '2004#25', (
    ('currency', 10, 300), ('common_item', 1600033, 3), ('common_item', 1600032, 6)))])


def sources():
    from tasks.planner.farm import source_of
    return [source_of(SILVER, 3), source_of(CRYSTAL, 3), source_of(FORGE, 3)]


class TestFarm:
    def test_source(self):
        crystal = sources()[1]
        assert crystal.cost == 30
        assert crystal.drop(EXP) == 10400
        assert crystal.text == '结晶萃取 III'

    def test_difficulty(self):
        from tasks.dungeon.keywords import DailyDungeon
        silver = DailyDungeon.find('银光闪闪')
        # 星识 30 opens III (2004#25), not IV (2004#35)
        assert fight_difficulty(silver, 30) == 3
        assert fight_difficulty(silver, 30, 'II') == 2
        assert fight_difficulty(silver, 40) == 4
        # Two difficulties lower after lost fights
        assert fight_difficulty(silver, 30, lower=2) == 1
        assert fight_difficulty(silver, 30, lower=3) is None

    def test_exp_short(self):
        # The account on 12-04: the team needs 94860 exp to Lv60, the bag has 4500
        needs = plan_needs(team(), [Targets(soul=False, kibo=False, next_cap=False)] * 3, 30, 'auto',
                           stock={EXP: 4500, UNI: 937161})
        assert sum(n.short for n in needs if n.item == EXP) == 94860 - 4500
        assert all(n.short == 0 for n in needs if n.item == UNI)
        source, value = best_source(sources(), needs)
        assert source.stage is CRYSTAL
        # The whole drop is needed at weight 1
        assert value == pytest.approx(1.0)
        found = farm_next(sources(), needs, stamina=240)
        # 8 claims of the 240 stamina of a day, all of them for the levels
        assert found[0].stage is CRYSTAL and found[1] == 8
        # The bag's 4500 went to the weakest first
        assert need_reason(found[0], found[2]).startswith(f'结晶萃取 III: {AVATAR} level 角色经验 short 49380')

    def test_switch_when_closed(self):
        needs = [Need(item=EXP, amount=20800, owner='a', part='level', weight=1.0, short=20800),
                 Need(item=ESSENCE, amount=30, owner='a', part='gear', weight=0.5, short=30)]
        found = farm_next(sources(), needs, stamina=240)
        # Two claims close the experience, then the 灵粹 is worth more
        assert found[0].stage is CRYSTAL and found[1] == 2
        assert farm_next(sources(), needs[1:], stamina=240)[0].stage is FORGE

    def test_uni_short(self):
        needs = [Need(item=UNI, amount=100000, owner='a', part='gear', weight=1.0, short=50000)]
        assert best_source(sources(), needs)[0].stage is SILVER

    def test_nothing_short(self):
        needs = [Need(item=EXP, amount=1000, owner='a', part='level', short=0)]
        assert best_source(sources(), needs) is None
        assert farm_next(sources(), needs, stamina=240) is None

    def test_no_source(self):
        needs = [Need(item=('common_item', 302011), amount=10, owner='a', part='gear', short=10)]
        assert best_source(sources(), needs) is None
        assert farm_days(sources(), needs) == [-1]

    def test_days(self):
        needs = [Need(item=EXP, amount=94860, owner='a', part='level', weight=1.0, short=90360),
                 Need(item=ESSENCE, amount=30, owner='b', part='gear', weight=0.5, short=30)]
        days = farm_days(sources(), needs)
        # 9 claims of 结晶萃取 (8 a day), then 10 of 千锤百炼
        assert days[0] == pytest.approx(1.1, abs=0.05)
        assert days[1] == pytest.approx(2.4, abs=0.1)
        assert owner_days(needs, days) == {'a': days[0], 'b': days[1]}
        assert item_days(needs, days)[EXP] == days[0]
        assert eta_text(days[0]) == f'{days[0]:g}d'
        assert eta_text(-1) == '-'

    def test_weekly(self):
        boss = Source(stage=SILVER, difficulty=3, cost=40, drops=((EXP, 2000),))
        needs = [Need(item=EXP, amount=2000, owner='a', part='level', short=2000)]
        # The weekly claims at the start of the week close it on day 0
        assert farm_days([], needs, weekly=[(boss, 1)]) == [0]

    def test_prices(self):
        price = prices(sources())
        assert price[EXP] == pytest.approx(30 / 10400)
        assert price[UNI] == pytest.approx(30 / 21000)

    def test_closes_in_order(self):
        needs = [Need(item=EXP, amount=6000, owner='a', part='level', short=6000),
                 Need(item=EXP, amount=6000, owner='b', part='level', short=6000)]
        assert [(n.owner, amount) for n, amount in closes(sources()[1], needs)] == [('a', 6000), ('b', 4400)]


class TestPlanFile:
    def test_round_trip(self):
        needs = plan_needs(team(), [Targets()] * 3, 30, 'auto', stock={EXP: 4500, UNI: 937161})
        plan = Plan(time=1, player_level=30, mode='auto', characters=team(), needs=needs,
                    stock={EXP: 4500, UNI: 937161})
        again = Plan.from_json(plan.to_json())
        assert again == plan
        assert again.characters[0].soul.cap == 50

    def test_take(self):
        needs = [Need(item=EXP, amount=6000, owner='a', part='level', short=6000),
                 Need(item=EXP, amount=6000, owner='b', part='level', short=6000)]
        plan = Plan(needs=needs)
        plan.take(EXP, 10400)
        assert [n.short for n in plan.needs] == [0, 1600]
        assert plan.shortfall() == {EXP: 1600}
        rows = plan.rows()
        assert rows[EXP].need == 12000
