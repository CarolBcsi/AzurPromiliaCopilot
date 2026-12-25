import pytest

from tasks.kibo.box import worth_locking
from tasks.kibo.box_record import BoxKibo
from tasks.kibo.box_rules import STAT_GRADE_RANK
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.value import ValueContext
from tasks.kibo_grow.train import TrainRules, partner_stays, train_cost, train_next, train_odds, train_stats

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

    def test_unread(self):
        assert self.pick(main('?BADBC'), kibo(1, 'ACCCCC')) is None
        assert self.pick(main(), kibo(1, 'ACCCC?')) is None
