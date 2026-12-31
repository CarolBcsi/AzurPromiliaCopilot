import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.grow.keywords import GrowLine
from tasks.kibo.box import worth_locking
from tasks.kibo.box_record import BoxKibo
from tasks.kibo.box_rules import STAT_GRADE_RANK, evaluate_kibo
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.release import protected
from tasks.kibo.value import ValueContext
from tasks.kibo_grow import train
from tasks.kibo_grow.train import (
    TrainRules, caught_levels, kibo_mark, kibo_named, partner_houses, partner_stays, train_cost, train_next, train_odds,
    train_series, train_stats, trained_species, wanted_families)
from tasks.kibo_planner.model import KiboGoal, KiboPlan

# Any but the 珍迹, which are never partners: 攻击 and 暴击率 are recommended for it
IO = KiboSpecies.find('黄羽阿尔比').id
RULES = TrainRules()
PLENTY = 100000


def kibo(col, grades='CCCCCC', species=IO, **kwargs):
    """`grades` of 攻击, 暴击率, 超限强度, 生命, 防御, 破韧值"""
    stats = dict(zip(('atk', 'crit', 'spd', 'hp', 'def', 'mdef'), grades))
    data = dict(score=4000 + col, level=5, affinity=1, reads=2, marked=int(time.time()), genes=['胆识·普通'],
                name=KiboSpecies.instances[species].cn)
    data.update(kwargs)
    return BoxKibo(house=1, row=0, col=col, species_id=species, stats=stats, **data)


def main(grades='CBADBC', **kwargs):
    return kibo(0, grades, level=80, locked=True, **kwargs)


class TestData:
    def test_cost(self):
        io, black, frog = (KiboSpecies.find(name) for name in ('星云伊欧', '小黑小白', '乐乐蛙'))
        assert (train_cost(io, 'atk'), train_cost(io, 'hp')) == (640, 320)
        assert (train_cost(black, 'crit'), train_cost(black, 'atk')) == (400, 200)
        assert train_stats(io) == ['atk', 'crit']
        # Attack is worth more than the crit rate the game recommends
        assert train_stats(black) == ['atk', 'crit']
        assert train_stats(frog) == ['hp']

    def test_odds(self):
        rank = STAT_GRADE_RANK
        # Never above the partner's
        assert train_odds(9, rank['C'], rank['B']) == {rank['B']: 1}
        assert train_odds(9, rank['C'], rank['A']) == {rank['B']: 12 / 22, rank['A']: 10 / 22}
        assert train_odds(9, rank['B'], rank['A']) == {rank['A']: 1}
        assert train_odds(9, rank['A'], rank['SS']) == {rank['S']: 1}
        assert train_odds(9, rank['A'], rank['A']) == {}


def test_kibo_named():
    named, wrong = kibo_named(' 小浮蝶 15-5-4\n\n星云伊欧1-1-1\n小浮蝶 3 - 5 - 6\n'
                              '星云伊欧\n星云伊欧 1-6-1\n星云伊欧 1-0-1\n谁 1-1-1')
    assert [(str(k), k.slot) for k in named] == [
        ('小浮蝶 15-5-4', (15, 4, 3)), ('星云伊欧 1-1-1', (1, 0, 0)), ('小浮蝶 3-5-6', (3, 4, 5))]
    assert wrong == ['星云伊欧', '星云伊欧 1-6-1', '星云伊欧 1-0-1', '谁 1-1-1']
    assert kibo_named('') == ([], []) == kibo_named(None)


@pytest.mark.parametrize('members, queued, names', [
    ('team', True, ['星云伊欧', '火花雀', '小浮蝶']), ('team', False, ['星云伊欧', '小浮蝶']),
    ('carry', True, ['星云伊欧', '小浮蝶'])])
def test_trained_species(monkeypatch, members, queued, names):
    """For whose partners KiboBox looks: the battle kibo, the leveling queue where it is raised, the ones named"""
    values = {'Members': members, 'QueueKibo': queued, 'TrainingKibo': '小浮蝶 3-1-1'}
    config = SimpleNamespace(cross_get=lambda task, group, arg, default=None: values[arg])
    monkeypatch.setattr(train, 'ConfigFile', lambda config, name: SimpleNamespace(
        load=lambda: {'kibo_targets': [{'kibo': '火花雀'}]}))
    goal = KiboGoal(goal_id='a', pillar=1, kind='combat_build', species_id=500220, species_name='星云伊欧',
                    owner='源千代', current_species_id=500220)
    monkeypatch.setattr(train, 'kibo_plan_load', lambda config: KiboPlan(goals=[goal]))
    assert trained_species(config) == {KiboSpecies.find(name).id for name in names}


def test_partner_houses():
    """Those that lack nothing but the look of today, which 自动放生 may have taken already"""
    yesterday = int(time.time()) - 86400
    box = [replace(kibo(0, **changes), house=house) for house, changes in enumerate((
        dict(marked=yesterday), dict(marked=0, reads=1), dict(), dict(marked=0, locked=True),
        dict(marked=0, level=20), dict(marked=0, species=KiboSpecies.find('小浮蝶').id),
        # At work yesterday, and now
        dict(marked=yesterday, working=True), dict(working=True)), start=1)]
    assert partner_houses(box, frozenset({IO})) == {1, 2, 7}
    assert partner_houses(box, frozenset()) == set()


@pytest.mark.parametrize('kind, now, count, line', [
    ('combat_build', '小浮蝶', 1, False), ('combat_build', '', 1, True), ('combat_build', '小浮蝶', 2, True),
    ('codex', '', 1, True), ('labour_build', '小浮蝶', 1, True), ('factor_farm', '小浮蝶', 1, True)])
def test_wanted_families(kind, now, count, line):
    """The whole line, but not the one of a kibo that fights already"""
    names = ('小浮蝶', '浮蝶', '幻蝶', '森彩灵蝶')
    goal = KiboGoal(
        goal_id='', pillar=1, kind=kind, species_id=KiboSpecies.find('幻蝶').id, species_name='', owner='',
        target_count=count, current_species_id=KiboSpecies.find(now).id if now else 0)
    # The kibo of a member that was not read has no species
    empty = replace(goal, species_id=0)
    assert wanted_families(KiboPlan(goals=[goal, empty])) == (
        {KiboSpecies.find(name).id for name in names} if line else set())


class TestPartner:
    @pytest.mark.parametrize('change', [
        dict(locked=True), dict(shiny=True), dict(starlight=True), dict(rare=True), dict(crown=True),
        dict(any_crown=True), dict(used=True), dict(working=True), dict(level=20), dict(reads=1),
        dict(unread=['factors']), dict(level=0, unread=['level']),
        dict(genes=[]), dict(genes=['开朗·优良']), dict(genes=['好战·卓越']),
        dict(genes=['全能']), dict(marked=0), dict(marked=int(time.time()) - 86400), dict(score=4000),
        dict(species=KiboSpecies.find('小黑小白').id), dict(sign='装扮'), dict(sign='标记'),
        dict(affinity=2), dict(affinity=0)])
    def test_never(self, change):
        assert partner_stays(kibo(1, 'ACCCCC'), main(), RULES) == ''
        assert partner_stays(kibo(1, 'ACCCCC', **change), main(), RULES)

    def test_a_rare_one(self):
        """Not even for a kibo of its own species"""
        assert partner_stays(kibo(1, 'ACCCCC', species=500220), main(species=500220), RULES) == '特殊奇波'

    def test_grade(self):
        for grades in ('SCCCCC', 'ACCSCC'):
            assert partner_stays(kibo(1, grades), main(), RULES)
        assert partner_stays(kibo(1, 'ACCCCC'), main(), TrainRules(grade_ceiling='B'))

    def test_form(self):
        """An evolved kibo is trained with evolved ones only"""
        fox, tail = (KiboSpecies.find(name).id for name in ('小芽狐', '蓬尾狐'))
        assert partner_stays(kibo(1, 'AAAAAA', species=fox), main(species=tail), RULES) == '形态不同'

    def test_kibobox_leaves_them_open(self):
        """KiboBox locks a partner that offers an A, with the training on it would lock what the training needs"""
        partner, shiny = kibo(1, 'ACCCCC'), kibo(2, 'ACCCCC', shiny=True)
        context = ValueContext.of([k.kibo_record() for k in (main(), partner)], used=[main().kibo_record()])
        assert worth_locking(partner, context) and not worth_locking(partner, context, training=True)
        assert worth_locking(shiny, context, training=True)

    def test_factor_of_the_species(self):
        """Every 小浮蝶 has the gold 锐不可当: none is used up, as in a release. KiboBox does not lock it for that"""
        bug, spark = (KiboSpecies.find(name).id for name in ('小浮蝶', '雷灵苞'))
        trained = main(species=bug)
        for genes in (['锐不可当'], ['锐不可当', '骁勇·普通']):
            partner = kibo(1, 'ACCCCC', species=bug, genes=genes)
            assert partner_stays(partner, trained, RULES) == '有金色因子'
            assert protected(partner) and evaluate_kibo(partner.kibo_record()).lock
            context = ValueContext(counts={bug: 9})
            assert worth_locking(partner, context) and not worth_locking(partner, context, training=True)
        # By the colour of the chips: one is the factor of the species, a second gold one was found and misread
        partner = kibo(1, 'ACCCCC', species=bug, genes=['锐不可当', '骁勇·普通'], gold=1)
        assert partner_stays(partner, trained, RULES) and not worth_locking(partner, context, training=True)
        partner = replace(partner, gold=2)
        assert partner_stays(partner, trained, RULES) and worth_locking(partner, context, training=True)
        for genes in (['锐不可当', '好战·卓越'], ['锐不可当', '开朗·优良'], []):
            assert partner_stays(kibo(1, 'ACCCCC', species=bug, genes=genes), trained, RULES)
        for gene, stays in (('开心果·普通', False), ('开心果·优良', True), ('开心果·卓越', True)):
            partner = kibo(1, 'ACCCCC', species=spark, genes=[gene])
            assert bool(partner_stays(partner, main(species=spark), RULES)) == stays

    def test_itself(self):
        assert partner_stays(main(), main(), RULES)


class TestCaught:
    """Lv.20 and more counts as raised, by a setting not where a kibo stands as it was caught"""
    SPARK = KiboSpecies.find('雷灵朵').id
    ON = TrainRules(caught=True)

    def test_partner(self):
        trained, partner = main(species=self.SPARK), kibo(1, 'ACCCCC', species=self.SPARK, level=23)
        assert partner_stays(partner, trained, RULES) == '已培养 Lv.23'
        assert partner_stays(partner, trained, self.ON) == ''
        # Not a level of its camps, one that showed exp, and everything else a partner must not be
        for level in (20, 22, 24, 80):
            assert partner_stays(replace(partner, level=level), trained, self.ON)
        assert partner_stays(partner, trained, replace(self.ON, raised=frozenset({kibo_mark(partner)})))
        # The record knows it from this level alone, or from a higher one: then this one was misread, or that one
        assert partner_stays(replace(partner, top=23), trained, self.ON) == ''
        assert partner_stays(replace(partner, level=23, top=57), trained, self.ON) == '已培养 Lv.23'
        assert partner_stays(replace(partner, level=1, top=57), trained, self.ON) == '以前读到过 Lv.57'
        for change in (dict(locked=True), dict(working=True), dict(any_crown=True), dict(marked=0), dict(gold=1)):
            assert partner_stays(replace(partner, **change), trained, self.ON)

    def test_levels(self):
        """Not one at which a raised kibo may stand without exp as well"""
        assert 23 in caught_levels(self.SPARK)
        # It waits for the next 星识
        assert not {level for ident in KiboSpecies.instances for level in caught_levels(ident)} & {30, 50, 60, 70, 80}
        # A 清甜星语果 takes a Lv.23 to 27, which is a level of the camps of 小浮蝶 as well
        bug = KiboSpecies.find('小浮蝶').id
        assert GrowLine.kibo().exp_to(23, 0, 27) == 2000 and {23, 27} <= train._camp_levels(bug)
        assert 23 in caught_levels(bug) and 27 not in caught_levels(bug)

    def test_paid_evolution(self, monkeypatch):
        """雷灵苞 is caught at Lv.23 too: if 雷灵朵 took an item, that would be lost"""
        monkeypatch.setattr(train, 'evolve_items', lambda species: {('common_item', 499001): 1})
        caught_levels.cache_clear()
        assert 23 not in caught_levels(self.SPARK) and 23 in caught_levels(KiboSpecies.find('雷灵苞').id)
        caught_levels.cache_clear()

    def test_last(self):
        """Of two alike the one whose exp needs no look goes first"""
        box = kibo(1, 'ADDDDD', species=self.SPARK, level=23), kibo(2, 'ADDDDC', species=self.SPARK)
        pick = train_next(main(species=self.SPARK), box, self.ON, PLENTY)
        assert [k.col for k in pick.partners] == [2, 1]

    def test_kibobox_looks(self):
        box = [kibo(1, species=self.SPARK, level=23, marked=0)]
        assert partner_houses(box, frozenset({self.SPARK})) == set()
        assert partner_houses(box, frozenset({self.SPARK}), self.ON) == {1}


class TestNext:
    def pick(self, trained, *box, supplies=PLENTY, **kwargs):
        return train_next(trained, [trained, *box], RULES, supplies, **kwargs)

    def test_none(self):
        assert self.pick(main()) is None
        assert self.pick(main(), kibo(1, 'CBCCCC')) is None
        assert self.pick(main(), kibo(1, 'ACCCCC'), supplies=639) is None

    def test_attack_first(self):
        pick = self.pick(main(), kibo(1, 'CACCCC'), kibo(2, 'BCCCCC'))
        assert (pick.stat, pick.start, pick.odds, pick.supplies) == ('atk', 'C', {'B': 1}, 640)
        assert [k.col for k in pick.partners] == [2]
        # None for attack: the crit rate
        pick = self.pick(main(), kibo(1, 'CACCCC'))
        assert (pick.stat, pick.odds) == ('crit', {'A': 1})

    def test_which_partner(self):
        """B first and then the only A is a sure A, the A first is one only in 45 of 100"""
        few = (kibo(1, 'ACCCCC'), kibo(2, 'BCCCCC'))
        assert [k.col for k in self.pick(main(), *few).partners] == [2]
        # With supplies for one training, or a second A, it is the A
        assert [k.col for k in self.pick(main(), *few, supplies=700).partners] == [1]
        assert [k.col for k in self.pick(main(), *few, kibo(3, 'ACCCCC')).partners] == [1, 3]

    def test_least_useful(self):
        """Of two for the attack the one that is good for the crit rate as well is kept for that"""
        box = kibo(1, 'ABCCCC'), kibo(2, 'ACCCCC'), kibo(3, 'ADDDDD')
        assert [k.col for k in self.pick(main('CCCCCC'), *box).partners] == [3, 2]

    def test_better_one(self):
        """A partner better in the other recommended stats too is no partner but the one to raise"""
        assert self.pick(main('CCCCCC'), kibo(1, 'ABCCCC')) is None
        assert self.pick(main('CBCCCC'), kibo(1, 'ABCCCC'))

    def test_series(self):
        """The partners to look at before the first training: as if each training gave the least"""
        few = [kibo(1, 'ACCCCC'), kibo(2, 'BCCCCC'), kibo(3, 'CACCCC'), kibo(4, 'DDDDDD')]
        assert [k.col for k in train_series(main(), few, RULES, PLENTY)] == [2, 1, 3]
        assert [k.col for k in train_series(main(), few, RULES, 1280)] == [2, 1]
        assert train_series(main(), few, RULES, 0) == [] == train_series(main('??????'), few, RULES, PLENTY)

    def test_unread(self):
        assert self.pick(main('?BADBC'), kibo(1, 'ACCCCC')) is None
        assert self.pick(main(), kibo(1, 'ACCCC?')) is None
