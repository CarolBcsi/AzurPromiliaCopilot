from dataclasses import replace

import pytest

from tasks.grow.keywords import GrowLine
from tasks.kibo.box import worth_locking
from tasks.kibo.box_record import BoxKibo
from tasks.kibo.box_rules import STAT_GRADE_RANK, evaluate_kibo
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.release import protected
from tasks.kibo.value import ValueContext
from tasks.kibo_grow.train import (
    TrainRules, caught_levels, partner_stays, train_cost, train_look, train_next, train_odds, train_stats)

IO = KiboSpecies.find('星云伊欧').id
RULES = TrainRules()
PLENTY = 100000


def kibo(col, grades='CCCCCC', species=IO, **kwargs):
    """`grades` of 攻击, 暴击率, 超限强度, 生命, 防御, 破韧值"""
    stats = dict(zip(('atk', 'crit', 'spd', 'hp', 'def', 'mdef'), grades))
    data = dict(score=4000 + col, level=5, reads=2, genes=['胆识·普通'], name=KiboSpecies.instances[species].cn)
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


class TestPartner:
    @pytest.mark.parametrize('change', [
        dict(locked=True), dict(shiny=True), dict(starlight=True), dict(rare=True), dict(crown=True),
        dict(any_crown=True), dict(used=True), dict(working=True), dict(level=20), dict(reads=1),
        dict(unread=['factors']), dict(genes=[]), dict(genes=['开朗·优良']), dict(genes=['好战·卓越']),
        dict(genes=['全能']), dict(species=KiboSpecies.find('小黑小白').id)])
    def test_never(self, change):
        assert partner_stays(kibo(1, 'ACCCCC'), main(), RULES) == ''
        assert partner_stays(kibo(1, 'ACCCCC', **change), main(), RULES)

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
        """Every 小浮蝶 has the gold 锐不可当. 开心果 of 雷灵苞 is one of several, a gold one was found"""
        bug, spark = (KiboSpecies.find(name).id for name in ('小浮蝶', '雷灵苞'))
        trained = main(species=bug)
        for genes in (['锐不可当'], ['锐不可当', '骁勇·普通']):
            partner = kibo(1, 'ACCCCC', species=bug, genes=genes)
            assert partner_stays(partner, trained, RULES) == ''
            assert protected(partner) and evaluate_kibo(partner.kibo_record()).lock
            context = ValueContext(counts={bug: 9})
            assert worth_locking(partner, context) and not worth_locking(partner, context, training=True)
        # By the colour of the chips: one is the factor of the species, a second gold one was found and misread
        partner = kibo(1, 'ACCCCC', species=bug, genes=['锐不可当', '骁勇·普通'], gold=1)
        assert not partner_stays(partner, trained, RULES) and not worth_locking(partner, context, training=True)
        partner = replace(partner, gold=2)
        assert partner_stays(partner, trained, RULES) and worth_locking(partner, context, training=True)
        for genes in (['锐不可当', '好战·卓越'], ['锐不可当', '开朗·优良'], []):
            assert partner_stays(kibo(1, 'ACCCCC', species=bug, genes=genes), trained, RULES)
        for gene, stays in (('开心果·普通', False), ('开心果·优良', True), ('开心果·卓越', True)):
            partner = kibo(1, 'ACCCCC', species=spark, genes=[gene])
            assert bool(partner_stays(partner, main(species=spark), RULES)) == stays

    def test_caught_high(self):
        """From level 20 on a kibo counts as raised, unless it is at the level of a camp and has no exp"""
        bug = KiboSpecies.find('小浮蝶').id
        level = min(level for level in caught_levels(bug) if level >= 20)
        partner = kibo(1, 'ACCCCC', species=bug, genes=['锐不可当'], level=level)
        trained = main(species=bug)
        assert partner_stays(partner, trained, RULES)
        assert partner_stays(partner, trained, RULES, {partner.slot: 1})
        assert partner_stays(partner, trained, RULES, {partner.slot: 0}) == ''
        assert partner_stays(partner, trained, RULES, {(9, 0, 0): 0})
        other = replace(partner, level=next(n for n in range(21, 99) if n % 10 and n not in caught_levels(bug)))
        assert partner_stays(other, trained, RULES, {partner.slot: 0})
        # 0 exp is also what a kibo has that waits for the next 星识
        levels = {level for species in KiboSpecies.instances for level in caught_levels(species)}
        assert levels and not levels & {30, 50, 60, 70, 80}
        # A 清甜星语果 takes a Lv.23 to 27 without a rest: 27 is a level of its camps too and tells nothing
        assert GrowLine.kibo().exp_to(23, 0, 27) == 2000
        assert 23 in caught_levels(bug) and 27 not in caught_levels(bug)

    def test_itself(self):
        assert partner_stays(main(), main(), RULES)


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

    def test_look(self):
        """The exp is asked for only of the one that would be used, and until one without exp is found"""
        bug = KiboSpecies.find('小浮蝶').id
        level = min(level for level in caught_levels(bug) if level >= 20)
        trained = main(species=bug)

        def one(col, grades, **kwargs):
            return kibo(col, grades, species=bug, genes=['锐不可当'], **{'level': level, **kwargs})

        box = [trained, one(1, 'ADDDDD'), one(2, 'ADDDDC'), one(3, 'DCDDDD')]
        exp = {}
        assert train_next(trained, box, RULES, PLENTY, exp) is None
        assert train_look(trained, box, RULES, PLENTY, exp).col == 1
        exp[box[1].slot] = 300
        assert train_look(trained, box, RULES, PLENTY, exp).col == 2
        exp[box[2].slot] = 0
        assert train_look(trained, box, RULES, PLENTY, exp) is None
        assert [k.col for k in train_next(trained, box, RULES, PLENTY, exp).partners] == [2]
        # One that was never raised for sure goes first
        box.append(one(4, 'ADDDDA', level=5))
        assert train_look(trained, box, RULES, PLENTY, {}) is None
        assert [k.col for k in train_next(trained, box, RULES, PLENTY).partners] == [4]

    def test_unread(self):
        assert self.pick(main('?BADBC'), kibo(1, 'ACCCCC')) is None
        assert self.pick(main(), kibo(1, 'ACCCC?')) is None
