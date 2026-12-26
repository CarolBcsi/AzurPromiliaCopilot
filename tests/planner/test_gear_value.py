import json
import time
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from module.config.config import Config
from tasks.grow.character import Stats
from tasks.grow.keywords import Gear, GearMain
from tasks.planner.gear import GearPlan, gear_order, gear_plan
from tasks.planner.gear_value import (
    CRIT, CRITS, ELEMENT_DAMAGE, SETS, Choice, Gain, Move, Outlook, Wearer, choice_cost, choice_gains, gear_choices,
    gear_kept, gear_missing, gear_moved, gear_raised, gear_saves, gear_stats, gear_ways, member_damage, next_choice,
    piece_stats, squad_stats, wearer_changed, wearers_of)
from tasks.planner.model import UNI, CharacterState, GearState, Plan, Targets, character_bill, character_steps
from tasks.planner.planner import Planner
from tests.sim import SimDevice

SQUAD = ['源千代', '兰香子', '星临者']
# 普通的灵粹, what the first three levels of every piece take
SMALL = ('common_item', 1600031)


def piece(cn, level=0, quality=3):
    gear = Gear.find(cn)
    return GearState(gear.slot, gear.id, level, quality)


# The squad of 12-25: 源千代 has the only four of 行旅磨锋, her own set 藏锋破势 lies in the bag at +0
GEAR = {
    '源千代': (piece('燃铁之响', 8, 4), piece('未竟的征途', 5), piece('未尽的荒路', 5), piece('激流', 9),
               piece('汹潮', 12)),
    '兰香子': (piece('霜雪万年', 15), piece('出征者的决意', 8, 4), piece('出征者的战歌', 12, 4), piece('截岳力', 12, 4),
               piece('断河劲', 8, 4)),
    '星临者': (piece('逐风惊岚', 8, 4), piece('未竟的征途', 2), piece('夜幕终曲', 1, 4), piece('朝雾蒸', 2, 4),
               piece('汹潮', 12, 4)),
}
STATS = {'源千代': Stats(13095, 1866, 355), '兰香子': Stats(8912, 1300, 300), '星临者': Stats(9505, 1300, 300)}
NEW = [piece(cn) for cn in ('暗华缭乱', '勇者的锐意', '勇者的篇章', '彼岸之影', '散月之华')]


def materials(small, uni=900_000):
    """Enough of everything a piece takes but 普通的灵粹 and 尤尼"""
    every = {(table, ident): 1000 for gear in Gear.instances.values() for step in gear.levels
             for table, ident, _ in step}
    return {**every, **{('common_item', 1600032 + i): amount for i, amount in enumerate((125, 19, 4))},
            SMALL: small, UNI: uni}


@pytest.fixture
def squad():
    return wearers_of([(row, name, GEAR[name], gear_plan(name, SQUAD, 59), STATS[name])
                       for row, name in enumerate(SQUAD)], SQUAD)


def moves(wearers, choice):
    return [(wearers[move.who].name, Gear.find(move.piece.gear).cn) for move in choice.moves]


class TestStats:
    def test_every_piece(self):
        assert len(GearMain.instances) == len(Gear.instances)
        for gear in Gear.instances.values():
            for name, values in GearMain.find(gear.id).stats:
                assert len(values) == gear.max_level + 1 and list(values) == sorted(values), (gear.cn, name)
        assert {gear.set for gear in Gear.instances.values()} - {0} <= set(SETS)

    def test_as_on_the_page(self):
        # jp_replace_tab_HAND.webp: 云霞涌 +0 史诗 shows HP +494, エネルギー回復増幅 +4.7%
        assert {name: round(value) for name, value in piece_stats(Gear.find('云霞涌').id, 0, 4)} \
            == {'生命': 494, '能量回复增幅%': 475}

    def test_sets(self):
        four = {p.slot: p for p in GEAR['源千代']}
        assert gear_stats(four)['攻击%'] == 1000
        assert squad_stats([four, four])['伤害'] == 2500
        assert not squad_stats([{slot: p for slot, p in four.items() if slot != 5}])

    def test_members(self, squad):
        assert [(w.name, w.carry, w.element) for w in squad] \
            == [('源千代', True, '暗'), ('兰香子', False, '冰'), ('星临者', False, '')]
        assert ELEMENT_DAMAGE.format('暗') in dict(GearMain.find(Gear.find('彼岸之影').id).stats)

    def test_changed(self, squad):
        assert wearer_changed(squad[0], squad[0].gear) == squad[0]
        after = wearer_changed(squad[0], {**squad[0].gear, 4: NEW[3], 5: NEW[4]})
        # 头饰 and 手饰 have her HP: 激流 +9 and 汹潮 +12, and with two pieces less 行旅磨锋 still has its 攻击 +10 %
        assert after.hp < 0.75 * squad[0].hp and after.attack > squad[0].attack


class TestOrder:
    def test_guide(self):
        plan = gear_plan('源千代', SQUAD, 59)
        order = gear_order([(tuple(NEW), plan, True), ((piece('汹潮'),), gear_plan('兰香子', SQUAD, 59), False)])
        # Weapon, 头饰, 手饰 of the damage dealer to +8, then the 手饰 of the other, then hers to +12
        assert order[:7] == [(0, 0, 1, 8), (0, 0, 4, 8), (0, 0, 5, 8), (0, 1, 5, 8), (1, 0, 1, 12), (1, 0, 4, 12),
                             (1, 0, 5, 12)]
        # No plan: every piece is worth raising
        assert gear_order([((piece('汹潮', 12),), None, False)]) == []

    def test_all(self):
        order = gear_order([(tuple(NEW[:2]), None, False), ((piece('汹潮', 3),), None, True)], guide=False)
        assert [entry[1:] for entry in order] == [(0, 1, 15), (0, 2, 15), (1, 5, 12)]


class TestRaised:
    def test_short_item_is_kept(self, squad):
        gears = [{**squad[0].gear, 1: NEW[0]}, *(w.gear for w in squad[1:])]
        after = gear_raised(squad, gears, materials(5))
        # +1 takes 2 and +2 takes 4 of it. The 3 left are not for the 上装 of 星临者 at +2, which takes 8
        assert after[0][1].level == 1 and after[2][2].level == 2
        # Without a stock: the first step of the guide
        assert gear_raised(squad, gears, None)[0][1].level == 8
        assert gear_raised(squad, gears, {})[0][1].level == 0


class TestChoices:
    def test_not_with_what_is_there(self, squad):
        # 4 普通的灵粹: a level for the weapon. Her set would cost 39 % of her HP
        choices = gear_choices(squad, NEW, materials(4))
        assert choices and not any(choice.outlook.better for choice in choices)
        whole = max(choices, key=lambda choice: len([m for m in choice.moves if m.who == 0]))
        assert [m.piece for m in whole.moves if m.who == 0] == NEW
        assert whole.outlook.weakest[0] == '源千代' and 0.6 < whole.outlook.weakest[1] < 0.63

    def test_next_step(self, squad):
        # The weapon first: it costs no HP, and the squad keeps its 25 %
        choice = next_choice(squad, NEW)
        assert moves(squad, choice) == [('源千代', '暗华缭乱')] and choice.levels == (8,)
        assert choice.outlook.damage > 1.05 and choice.outlook.weakest[1] == pytest.approx(1)
        assert gear_missing(choice, materials(4)) == {SMALL: 10}
        # 灵粹 the others would leave too little of are kept for it, what there is plenty of is not
        kept = gear_kept(squad, choice, materials(4))
        assert SMALL in kept and UNI not in kept and ('common_item', 302015) not in kept
        assert gear_kept(squad, choice, {**materials(4), UNI: 0}) == {SMALL, UNI}

    def test_put_on_once_it_pays(self, squad):
        best = gear_choices(squad, NEW, materials(14))[0]
        assert best.outlook.better and moves(squad, best) == [('源千代', '暗华缭乱')] and best.levels[0] >= 8
        gears, loose = gear_moved([w.gear for w in squad], NEW, best.moves)
        after = [wearer_changed(w, gear) for w, gear in zip(squad, gears)]
        # What she took off belongs to no plan, and the rest of the set still waits
        assert piece('燃铁之响', 8, 4) in loose and len(loose) == 5
        assert not any(choice.outlook.better for choice in gear_choices(after, loose, materials(0)))

    def test_handed_on(self, squad):
        # 星临者 has two of 行旅磨锋 and takes the two more that leave 源千代
        ways = [moves(squad, choice) for choice in gear_choices(squad, NEW, None)]
        assert [('源千代', '暗华缭乱'), ('源千代', '勇者的篇章'), ('源千代', '彼岸之影'), ('星临者', '未尽的荒路'),
                ('星临者', '激流')] in ways

    def test_nothing_to_take(self, squad):
        assert gear_choices(squad, [], {}) == [] and next_choice(squad, []) is None
        assert gear_choices([], NEW, {}) == []
        # A piece of nobody's plan
        assert gear_choices(squad, [piece('历战勇士之戒', 12)], {}) == []


class TestSaves:
    def test_after_the_commissions(self):
        """
        12-26 as computed the evening before: 星临者 has got the materials of the weapon that was refused, three claims
        of 千锤百炼 V come in. Alone they go into 未竟的征途 and 朝雾蒸, for 0.2 percent
        """
        gear = {**GEAR, '星临者': (piece('逐风惊岚', 8), piece('未竟的征途', 8), piece('夜幕终曲', 2),
                                piece('朝雾蒸', 11), piece('汹潮', 12))}
        wearers = wearers_of([(row, name, gear[name], gear_plan(name, SQUAD, 59), STATS[name])
                              for row, name in enumerate(SQUAD)], SQUAD)
        loose = [*NEW, piece('未尽的荒路', 0, 4), piece('激流', 0, 4)]
        stock = {**materials(4), **{('common_item', 1600032 + i): amount for i, amount in enumerate((112, 9, 8))}}
        now, after = gear_choices(wearers, loose, stock)[0], next_choice(wearers, loose)
        assert now.outlook.better and now.outlook.worth < 1.01
        assert ('源千代', '暗华缭乱') in moves(wearers, after) and gear_saves(after, now)
        kept = gear_kept(wearers, after, stock)
        assert kept == {SMALL, ('common_item', 1600033)}
        raised = gear_raised(wearers, [wearer.gear for wearer in wearers],
                             {item: amount for item, amount in stock.items() if item not in kept})
        assert raised[2][2].level == 8 < gear_raised(wearers, [wearer.gear for wearer in wearers], stock)[2][2].level

    def test_goes_on_now(self):
        weapon, outlook = Move(0, piece('暗华缭乱')), Outlook(1.075, {'源千代': 1.0})
        after = Choice(moves=(weapon, Move(2, piece('激流'))), levels=(8, 0), outlook=outlook)

        def now(move, worth):
            return Choice(moves=(move,), levels=(3,), outlook=Outlook(worth, {'源千代': 1.0}))

        # Raised as far as the materials reach, and the first in turn from then on
        assert not gear_saves(after, now(weapon, 1.01))
        other = Move(2, piece('未尽的荒路'))
        assert gear_saves(after, now(other, 1.01))
        # 3 % now does not wait for 7.5 % some day
        assert not gear_saves(after, now(other, 1.03)) and not gear_saves(after, now(other, 1.06))
        assert not gear_saves(None, now(other, 1.01))


class TestWays:
    PLAN = GearPlan(pieces={4: Gear.find('激流'), 5: Gear.find('磐途遗痕')}, set=11, game_set=11)

    def ways(self, worn, *loose):
        wearer = Wearer(0, '星临者', {p.slot: p for p in worn}, self.PLAN, 9000, 1300, 300)
        return [[(Gear.find(m.piece.gear).cn, m.piece.level) for m in way] for way in gear_ways(wearer, 0, loose)]

    def test_named_first(self):
        assert self.ways([], piece('汹潮', 12), piece('磐途遗痕')) == [[], [('磐途遗痕', 0)]]
        assert self.ways([], piece('激流', 1), piece('激流', 3)) == [[], [('激流', 3)]]

    def test_no_step_back(self):
        # The same piece only at a higher level, and none of the set for the named one or for another of the set
        assert self.ways([piece('激流', 3)], piece('激流', 3)) == [[]]
        assert self.ways([piece('激流', 3)], piece('激流', 4)) == [[], [('激流', 4)]]
        assert self.ways([piece('磐途遗痕')], piece('汹潮', 12)) == [[]]
        assert self.ways([piece('云霞涌')], piece('汹潮', 12)) == [[], [('汹潮', 12)]]

    def test_not_read(self):
        assert self.ways([GearState(5, 0)], piece('磐途遗痕')) == [[]]


class TestOutlook:
    def test_hp_for_damage(self):
        assert Outlook(1.0, {'a': 1.2, 'b': 1.0}).better
        assert not Outlook(0.99, {'a': 1.5}).better
        # 39 % less HP takes 64 % more damage
        assert not Outlook(1.5, {'a': 0.61}).better and Outlook(1.65, {'a': 0.61}).better

    def test_cost(self):
        choice = Choice(moves=(Move(0, piece('暗华缭乱')),), levels=(3,))
        assert choice_cost(choice)[SMALL] == 14

    def test_healer_and_defence(self):
        names = ['源千代', '米砂', '卡塔露']
        out = wearers_of([(row, name, (), GearPlan(), Stats(9000, 1300, 300)) for row, name in enumerate(names)], names)
        assert [(w.heals, w.defends) for w in out] == [(False, False), (True, False), (False, True)]


class TestGains:
    def test_of_12_26(self, squad):
        # The two swaps of that morning. The weapon is +0 instead of +8, +2 is enough; the other one is a piece of the
        # set, on 星临者 it changes no damage
        squad[0].attack = 2047
        choice = Choice(moves=(Move(0, piece('暗华缭乱')), Move(2, piece('未尽的荒路', 0, 4))), levels=(2, 0))
        assert choice_gains(squad, choice) == [Gain('damage', 2), Gain('defence', 2)]

    def test_at_once(self, squad):
        choice = Choice(moves=(Move(0, piece('暗华缭乱', 8)), Move(2, piece('激流', 9))), levels=(8, 9))
        assert choice_gains(squad, choice) == [Gain('damage', 8), Gain('hp', 9)]

    def test_empty_slot(self, squad):
        del squad[2].gear[5]
        choice = Choice(moves=(Move(2, piece('汹潮')),), levels=(0,))
        assert choice_gains(squad, choice)[0].level == 0

    def test_never(self, squad):
        # The same at every level
        squad[1].gear[1] = piece('霜雪万年', 15, 4)
        assert choice_gains(squad, Choice(moves=(Move(1, piece('霜雪万年')),), levels=(0,))) == [Gain()]


class TestCrit:
    def test_page(self):
        def crits(name, *crit):
            stats = Stats(9000, 1300, 300, *crit)
            wearer, = wearers_of([(0, name, GEAR[name], gear_plan(name, SQUAD, 59), stats)], SQUAD)
            assert wearer.crit_read == (wearer.crits != CRITS)
            return wearer.crits

        # 12-26: what 兰香子 has beyond the 150 % of the start is all her weapon's, 18.47 %
        assert crits('兰香子', 5.0, 168.4) == ((0.05, 0.5), (0.25, 0.5))
        # The weapon of 源千代 gives 13.85 %, the rest is her own
        (crit, damage), high = crits('源千代', 5.0, 195.7)
        assert (crit, round(damage, 3)) == (0.05, 0.818) and high == (0.25, damage)
        # Not read, and less than her weapon alone gives
        assert crits('兰香子') == crits('兰香子', 5.0, 150.0) == crits('兰香子', 1.0, 168.4) == CRITS

    def test_damage(self, squad):
        def gain(beside):
            """What 10 % more crit rate do for her"""
            return member_damage(squad[0], {}, {CRIT: 1000}, beside) / member_damage(squad[0], {}, {}, beside)

        squad[0].overload = False
        assert gain((0, 0.0)) == pytest.approx((1 + 0.15 * 0.5) / (1 + 0.05 * 0.5))
        squad[0].crits = (0.05, 0.957), (0.25, 0.957)
        assert gain((0, 0.0)) == pytest.approx((1 + 0.15 * 0.957) / (1 + 0.05 * 0.957))
        assert gain((1, 0.4)) == pytest.approx((1 + 0.35 * 0.957) / (1 + 0.25 * 0.957))
        # The same in other gear
        assert wearer_changed(squad[0], squad[1].gear).crits == squad[0].crits


class TestPlanner:
    """The weapon in the bag belongs to the first step of 源千代, its materials are in the bill: read and farmed"""

    def test_bill(self):
        state = CharacterState('源千代', 80, 0, gear=GEAR['源千代'])
        targets = Targets(soul=False, star=False, kibo=False, next_cap=False, squad=tuple(SQUAD))
        before, steps = dict(character_bill(state, targets, 59)['gear']), character_steps(state, targets, 59)
        assert SMALL not in before and 'gear_first' not in steps
        state.waits = (piece('暗华缭乱'), 8),
        after = dict(character_bill(state, targets, 59)['gear'])
        assert after[SMALL] == 14 and after[UNI] == before[UNI] + 23_000
        part, first = character_steps(state, targets, 59)['gear_first']
        assert part == 'gear' and dict(first)[SMALL] == 14
        plan = Plan(characters=[state], targets=[targets])
        assert Plan.from_json(json.loads(json.dumps(plan.to_json()))).characters == [state]

    def test_of_the_last_grow_run(self, monkeypatch):
        main = Planner(Config('template'), device=SimDevice())
        waits = {'源千代': [[asdict(piece('暗华缭乱')), 8], [asdict(piece('激流', 9)), 12]], '末音': []}
        record = {'time': int(time.time()), 'loose': {'next': {'waits': waits}}}
        monkeypatch.setattr('tasks.grow.feed.grow_file', lambda config: SimpleNamespace(load=lambda: record))
        settings = {'GearEquip': 'plan', 'TeamGear': True}
        monkeypatch.setattr(main.config, 'cross_get', lambda task, group, arg, default=None: settings[arg])

        def look():
            states = [CharacterState(name, 80, 0, gear=GEAR[name]) for name in SQUAD]
            main.planner_gear_waits(states)
            return [state.waits for state in states]

        # 激流 she wears by now
        assert look() == [((piece('暗华缭乱'), 8),), (), ()]
        settings['GearEquip'] = 'empty'
        assert look() == [(), (), ()]
        settings['GearEquip'] = 'plan'
        record['time'] -= 4 * 86400
        assert look() == [(), (), ()]
        record.clear()
        assert look() == [(), (), ()]
