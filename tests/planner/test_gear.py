from tasks.dungeon.keywords import DailyDungeon
from tasks.grow.keywords import Gear, GearAdvice
from tasks.planner.farm import source_of
from tasks.planner.gear import GearPlan, gear_plan, gear_stage, set_pieces
from tasks.planner.model import AVATAR, GearState

DIRECT = ('源千代', AVATAR, '兰香子')
OVERLOAD = ('涂山小玉', '枫糖', '米砂')


class TestGearPlan:
    def test_advice_level(self):
        assert GearAdvice.of(101003, 14) is None
        assert [GearAdvice.of(101003, lv).level for lv in (15, 29, 30, 44, 45, 60)] == [15, 15, 30, 30, 45, 45]

    def test_every_row_is_known(self):
        for advice in GearAdvice.instances.values():
            assert [Gear.find(g).slot for g in advice.gear] == [1, 2, 3, 4, 5]

    def test_carry_keeps_the_table(self):
        plan = gear_plan('源千代', DIRECT, 55)
        assert plan.text() == '暗华缭乱 + 藏锋破势' and plan.source == 'game'

    def test_support_of_a_direct_carry(self):
        # the table says 陷阵勇志, which raises 超限 damage only
        plan = gear_plan('兰香子', DIRECT, 55)
        assert plan.text() == '霜雪万年 + 行旅磨锋' and plan.source == 'carry'
        assert {p.set for slot, p in plan.pieces.items() if slot != 1} == {11}
        assert sorted(plan.pieces) == [1, 2, 3, 4, 5] and all(p.slot == s for s, p in plan.pieces.items())

    def test_support_of_an_overload_carry(self):
        assert gear_plan('枫糖', OVERLOAD, 55).source == 'game'
        # a healer keeps its healing set
        assert gear_plan('米砂', OVERLOAD, 55).text() == '古木之谕 + 愈伤的慈悲'
        # 卡塔露 (地): nobody of 地 is recommended 陷阵勇志, the version without an element
        plan = gear_plan('卡塔露', ('涂山小玉', '卡塔露', '米砂'), 55)
        assert plan.set == 12 and plan.source == 'carry'
        assert plan.pieces[4] == Gear.find(GearAdvice.of(199001, 55).gear[3])

    def test_unknown(self):
        assert gear_plan('nobody', DIRECT, 55) is None
        assert gear_plan('源千代', DIRECT, 10) is None
        assert set_pieces(99, 1, 55) == {}

    def test_missing(self):
        plan = gear_plan('源千代', DIRECT, 55)
        worn = [GearState(slot=s, gear=p.id) for s, p in plan.pieces.items() if s in (1, 3)]
        assert [p.slot for p in plan.missing(worn)] == [2, 4, 5]
        assert len(plan.missing(())) == 5
        # A slot that was not read is not one that lacks its piece
        assert [p.slot for p in plan.missing([GearState(slot=1, gear=0)])] == [2, 3, 4, 5]
        assert GearPlan().missing(()) == []


class TestGearStage:
    def test_most_missing(self):
        sources = [source_of(d, max(d.difficulties)) for d in DailyDungeon.instances.values()]
        plan = gear_plan('源千代', DIRECT, 55)
        stage = gear_stage(plan.missing(()), sources)
        assert sum(p.id in stage.gear for p in plan.missing(())) >= 2
        assert gear_stage([], sources) is None
