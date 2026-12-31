from dataclasses import replace
from unittest.mock import patch

import pytest

from module.config.config_file import ConfigFile
from tasks.kibo import box_record
from tasks.kibo.box_record import RAISED_LEVEL, RELEASE_REWARDS, BoxKibo, BoxRecord
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.release import (
    MARKS_UNKNOWN, PAGE_MOST, ReleasePolicy, partners_compared, protected, release_due, release_page, release_plan)

GRADES = ('hp', 'atk', 'def', 'mdef', 'crit', 'spd')
BIRD = KiboSpecies.find('火花雀').id
# Any but the 珍迹: 攻击 and 暴击率 are recommended for it
IO = KiboSpecies.find('黄羽阿尔比').id


def kibo(col=0, row=0, house=1, species=BIRD, grade='D', genes=('胆识·普通',), **kwargs):
    stats = {**{key: grade for key in GRADES}, **kwargs.pop('stats', {})}
    data = dict(score=4000 + col, level=1, affinity=1, reads=2, marked=1,
                name=KiboSpecies.instances[species].cn, genes=list(genes))
    data.update(kwargs)
    return BoxKibo(house=house, row=row, col=col, species_id=species, stats=stats, **data)


def judged(tmp_path, rows, keep=1):
    record = BoxRecord(ConfigFile('apc', 'kibo_box', folder=str(tmp_path)))
    record.houses = {1: rows}
    record.judge(keep=keep)
    return record


class TestBoxRecord:
    def test_save_and_reads(self, tmp_path):
        record = judged(tmp_path, [])
        record.house_set(2, [kibo(house=2, reads=1)], now=100)
        record.save()
        again = BoxRecord(record.file)
        assert again.kibo == record.kibo and again.times[2] == 100
        # The same read again counts, another kibo in the slot starts over
        again.house_set(2, [kibo(house=2, reads=1)], now=200)
        assert again.kibo[0].reads == 2
        again.house_set(2, [kibo(house=2, reads=1, score=9)], now=300)
        assert again.kibo[0].reads == 1

    def test_a_level_nobody_read(self, tmp_path):
        """It was written down as 1 until 12-27: those are read again once, a level 1 read since then counts"""
        record = judged(tmp_path, [kibo(0), kibo(1, level=12)])
        record.house_set(1, record.kibo, now=100)
        record.house_set(2, [kibo(0, house=2, level=30)], now=100)
        record.save()
        assert [k.level for k in BoxRecord(record.file).kibo] == [1, 12, 30]
        data = record.file.load()
        del data['levels']
        record.file.save(data)
        old = BoxRecord(record.file)
        assert [(k.level, k.unread) for k in old.kibo] == [(0, ['level']), (12, []), (30, [])]
        # Its house is due, the other one is not
        assert old.due([1, 2], days=7, now=86400 * 7) == [1] and old.times == {1: 0, 2: 100}
        assert 'Lv.? ' in old.kibo[0].full_text()
        old.save()
        again = BoxRecord(record.file)
        again.house_set(1, [kibo(0), kibo(1, level=12)], now=300)
        again.save()
        assert BoxRecord(record.file).kibo[0].level == 1 and BoxRecord(record.file).times == {1: 300, 2: 100}

    def test_an_unread_level_never_goes(self, tmp_path):
        rows = [kibo(i) for i in range(6)]
        rows[0].level, rows[0].unread = 0, ['level']
        record = judged(tmp_path, rows)
        plan = release_plan(record.kibo, ReleasePolicy(mode='always', grade_ceiling='A', keep_count=3), ())
        assert [k.col for k in plan.go] == [1, 2] and '面板未读全' in plan.stay[rows[0].slot]

    def test_a_raised_one_that_reads_low(self, tmp_path):
        """
        The level of a raised kibo may be misread as 1. It stays after the first and the second such look, at another
        place, after the file was written and read again, and it is said in the log
        """
        policy = ReleasePolicy(mode='always', grade_ceiling='A', keep_count=3)
        record = judged(tmp_path, [])
        record.house_set(1, [kibo(0, level=57)] + [kibo(i) for i in range(1, 7)])
        said = []
        with patch.object(box_record.logger, 'warning', side_effect=said.append):
            for reads in (1, 2, 3):
                record.house_set(1, [kibo(0, reads=1)] + [kibo(i) for i in range(1, 7)])
                record.judge()
                low = record.at(1, 0, 0)
                assert (low.level, low.reads, low.verdict) == (1, reads, 'ordinary')
                assert protected(low, reads=1) == '以前读到过 Lv.57'
                plan = release_plan(record.kibo, policy, reads=1)
                assert low not in plan.go and plan.go and plan.stay[low.slot] == '以前读到过 Lv.57'
                record.save()
                record = BoxRecord(record.file)
            assert len(said) == 3 and '读成 Lv.1' in said[0] and 'Lv.57' in said[0]
            # Gone from its house, read low in another one, by a look at the house and by one at the slot alone
            record.house_set(1, [kibo(i) for i in range(1, 7)])
            record.save()
            record = BoxRecord(record.file)
            record.house_set(5, [kibo(0, house=5, row=2, verdict='ordinary'),
                                 kibo(4, house=5, score=9, verdict='ordinary')])
            assert protected(record.at(5, 2, 0)) == '以前读到过 Lv.57' and not protected(record.at(5, 0, 4))
            moved = kibo(4, house=5, score=4000, verdict='ordinary')
            record.replace(moved)
            assert protected(moved) == '以前读到过 Lv.57'
        assert len(said) == 5
        # Another species with the same score is another kibo
        other = kibo(1, house=6, species=IO, score=4000, verdict='ordinary')
        record.house_set(6, [other])
        assert not protected(other)

    def test_a_raised_one_of_an_old_record(self, tmp_path):
        """The file of a version before that knows them by the level alone, nothing is read again for it"""
        record = judged(tmp_path, [kibo(0, level=RAISED_LEVEL), kibo(1, level=RAISED_LEVEL - 1)])
        record.save()
        data = record.file.load()
        del data['raised']
        for k in data['houses']['1']['kibo']:
            del k['top']
        record.file.save(data)
        record = BoxRecord(record.file)
        assert record.raised == {f'{BIRD}/4000': RAISED_LEVEL} and [k.top for k in record.kibo] == [RAISED_LEVEL, 0]
        record.house_set(1, [kibo(0, verdict='ordinary'), kibo(1, verdict='ordinary')])
        assert protected(record.at(1, 0, 0)) == f'以前读到过 Lv.{RAISED_LEVEL}' and not protected(record.at(1, 0, 1))

    def test_a_kibo_not_read_completely_stays_whatever_its_verdict(self):
        assert protected(kibo(0, verdict='ordinary', unread=['factors'])) == '面板未读全'
        assert not protected(kibo(0, verdict='ordinary'))

    def test_due(self, tmp_path):
        record = judged(tmp_path, [])
        record.times = {1: 86400 * 9, 2: 86400}
        assert record.due([1, 2, 3], days=7, now=86400 * 10) == [3, 2]

    def test_report(self, tmp_path):
        main = kibo(0, species=IO, used=True, stats={'atk': 'C'})
        partner = kibo(1, species=IO, stats={'atk': 'A'})
        best = kibo(2, species=IO, stats={'atk': 'SS'})
        record = judged(tmp_path, [main, partner, best, kibo(3), kibo(4)])
        assert [k.verdict for k in record.kibo] == ['ordinary', 'partner', 'combat', 'ordinary', 'ordinary']
        assert [k.col for k in record.best()] == [2, 1]
        assert '01号小屋 1排3列 黄羽阿尔比' in best.text()

    def test_wild_ones_are_no_partners_of_each_other(self, tmp_path):
        """12-29: 200 wild kibo above Lv.20 were the raised ones the others are partners for"""
        good, poor = {'atk': 'A'}, {'atk': 'C'}
        wild = [kibo(0, species=IO, level=46, stats=poor), kibo(1, species=IO, level=46, stats=good),
                kibo(2, species=IO, level=31, stats=good)]
        record = judged(tmp_path, wild)
        assert record.mains() == [] and {k.verdict for k in record.kibo} == {'ordinary'}
        # Raised until the 星识等级 let it no further
        raised = kibo(3, species=IO, level=50, stats=poor)
        record = judged(tmp_path, [*wild, raised])
        assert record.mains() == [raised]
        assert [k.verdict for k in record.kibo] == ['ordinary', 'partner', 'partner', 'ordinary']

    def test_two_at_a_level_cap(self, tmp_path, monkeypatch):
        """Raised ones, unless the species is caught at that level"""
        two = [kibo(i, species=IO, level=70) for i in range(2)]
        monkeypatch.setattr(box_record, 'camp_levels', lambda species: {22, 46})
        assert len(judged(tmp_path, two).mains()) == 2
        monkeypatch.setattr(box_record, 'camp_levels', lambda species: {22, 70})
        assert not judged(tmp_path, two).mains() and judged(tmp_path, two[:1]).mains() == two[:1]

    def test_rewards_of_the_day(self, tmp_path):
        """The day of the game starts at 04:00 (UTC+8), what went before does not count"""
        four = 1766606400
        record = judged(tmp_path, [kibo(i, row=r) for r in range(5) for i in range(6)])
        record.released(1, [kibo(0)], now=four - 60)
        assert record.rewards_left(now=four - 30) == RELEASE_REWARDS - 1
        record.released(1, [kibo(i) for i in range(1, 6)], now=four + 60)
        # Their slots stay empty, no reason to look through the house again
        assert len(record.kibo) == 24 and record.times.get(1) is None
        assert record.rewards_left(now=four + 90) == RELEASE_REWARDS - 5
        # The page gave less: the player released some by hand
        record.rewards_over(now=four + 90)
        record.save()
        record = BoxRecord(record.file)
        assert record.rewards_left(now=four + 9000) == 0
        assert record.rewards_left(now=four + 86400) == RELEASE_REWARDS

    def test_a_page(self):
        rows = [kibo(i, house=h, row=r) for h in (3, 1, 2) for r in range(2) for i in range(3)]
        page = release_page(rows)
        # 4000 + column is the score: each only once
        assert [k.slot for k in page] == [(1, 0, 0), (1, 0, 1), (1, 0, 2)]
        for i, k in enumerate(rows):
            k.score = i + 1
        page = release_page(rows, most=30)
        assert len(page) == PAGE_MOST and [k.house for k in page] == [1] * 6 + [2] * 4
        assert len(release_page(rows, most=4)) == 4 and release_page(rows, most=0) == [] == release_page([])


CHICK, HEN, FOX = (KiboSpecies.find(name).id for name in ('菜鸡', '椒鸡', '蓬尾狐'))


class TestMarks:
    """特殊, who carries it and who works is seen in the 放生 mode only. 12-29: a 菜鸡 of the story, read again after a
    level, was an ordinary kibo"""
    SEEN = dict(species=CHICK, rare=True, working=True, sign='标记', marked=700)

    @staticmethod
    def read(**change):
        return kibo(species=CHICK, **{'reads': 1, 'marked': 0, 'verdict': 'ordinary', **change})

    def test_kept_when_it_is_read_again(self):
        old = kibo(**self.SEEN)
        # Something of its panel had not been read: the same kibo, the look counts
        same = self.read(score=old.score).marks_of(old)
        assert (same.rare, same.used, same.working, same.sign, same.marked) == (True, False, True, '标记', 700)
        assert same.same_read(old)
        # It was raised: they stay, and nobody knows whether they still hold
        for change in (dict(score=9000, level=62), dict(score=0)):
            new = self.read(**change).marks_of(old)
            assert (new.rare, new.working, new.sign, new.marked) == (True, True, '标记', 0)
            assert protected(new, reads=1) == '特殊奇波'
        # Its species was not read
        assert replace(self.read(score=9000), species_id=0, name='').marks_of(old).rare

    def test_an_evolved_one_has_them(self):
        young = KiboSpecies.instances[BIRD]
        old = replace(self.read(rare=True, marked=700), species_id=young.id)
        assert replace(self.read(score=9000), species_id=young.evo_next).marks_of(old).rare

    def test_another_kibo_in_the_slot_has_none(self):
        new = replace(self.read(score=9000), species_id=FOX).marks_of(kibo(**self.SEEN))
        assert (new.rare, new.working, new.sign, new.marked) == (False, False, '', 0)
        assert self.read().marks_of(None).marked == 0

    def test_not_looked_at_never_goes(self, tmp_path):
        rows = judged(tmp_path, [kibo(0, grade='F', marked=0), kibo(1, grade='E'), kibo(2, grade='D')]).kibo
        policy = ReleasePolicy(mode='always', keep_count=1)
        assert protected(rows[0]) == MARKS_UNKNOWN and not protected(rows[0], marked=False)
        plan = release_plan(rows, policy)
        assert [k.col for k in plan.go] == [1] and plan.stay[rows[0].slot] == MARKS_UNKNOWN
        # The list of those to look at has it, one that is known to be special never
        assert [k.col for k in release_plan(rows, policy, marked=False).go] == [0, 1]
        rows[0].rare = True
        assert [k.col for k in release_plan(rows, policy, marked=False).go] == [1]
        assert partners_compared(rows, policy)['all'] == 1


class TestRelease:
    ON = ReleasePolicy(mode='always', keep_count=1)

    def test_off_by_default(self, tmp_path):
        rows = judged(tmp_path, [kibo(i) for i in range(5)]).kibo
        assert release_plan(rows, ReleasePolicy()).go == []
        assert not release_due(ReleasePolicy(), 600, 600)

    def test_nearly_full(self):
        policy = ReleasePolicy(mode='nearly_full', threshold=90)
        assert release_due(policy, 540, 600) and not release_due(policy, 539, 600)
        assert not release_due(policy, 0, 0)

    @pytest.mark.parametrize('change', [
        dict(locked=True), dict(crown=True), dict(shiny=True), dict(starlight=True), dict(rare=True), dict(used=True),
        dict(working=True), dict(reads=1), dict(level=30), dict(genes=['全能']), dict(genes=['乱码乱码']),
        dict(stats={'hp': ''}), dict(name='我的宝贝', species_id_=0),
    ])
    def test_never(self, tmp_path, change):
        """No setting lets one of these go"""
        change = dict(change)
        nameless = change.pop('species_id_', None) is not None
        one = kibo(0, **change)
        if nameless:
            one.species_id = 0
        rows = judged(tmp_path, [one] + [kibo(i) for i in range(1, 5)]).kibo
        policy = ReleasePolicy(mode='always', keep_count=1, grade_ceiling='SSS', per_run=99)
        assert protected(one)
        assert one not in release_plan(rows, policy).go

    def test_good_stat_with_a_bad_factor_stays(self, tmp_path):
        good = kibo(0, species=IO, stats={'atk': 'SS'}, genes=['好胜·普通', '鲁莽'])
        rows = judged(tmp_path, [good] + [kibo(i, species=IO) for i in range(1, 5)]).kibo
        plan = release_plan(rows, ReleasePolicy(mode='always', keep_count=1, grade_ceiling='SSS'))
        assert good not in plan.go and '攻击 SS' in plan.stay[good.slot]

    def test_count_kept(self, tmp_path):
        # The worst go first, the number kept of the species is left
        rows = judged(tmp_path, [kibo(0, grade='F'), kibo(1, grade='B'), kibo(2, grade='E'), kibo(3, grade='D')]).kibo
        assert [k.col for k in release_plan(rows, self.ON).go] == [0, 2, 3]
        assert [k.col for k in release_plan(rows, ReleasePolicy(mode='always', keep_count=3)).go] == [0]

    def test_the_best_of_a_species_stay(self, tmp_path):
        """What is locked counts for the number kept only if it is as good"""
        rows = judged(tmp_path, [kibo(i, grade='F', locked=True) for i in range(5)] + [
            kibo(i, row=1, grade=grade) for i, grade in enumerate('CDBCB')]).kibo
        plan = release_plan(rows, ReleasePolicy(mode='always', keep_count=3))
        assert [(k.row, k.col) for k in plan.go] == [(1, 1), (1, 0)]
        assert '最好的 3 只' in plan.stay[(1, 1, 2)]
        # A kibo that was not read in full may be a poor one
        rows = judged(tmp_path, [kibo(0, grade='C'), kibo(1, grade='B'), kibo(2, grade='A', unread=['factors'])]).kibo
        assert [k.col for k in release_plan(rows, self.ON).go] == [0]

    def test_a_crown_seen_once_is_another_kibo(self):
        assert not kibo(0).same_read(kibo(0, any_crown=True))

    def test_choices(self, tmp_path):
        rows = judged(tmp_path, [kibo(i) for i in range(4)] + [kibo(5, stats={'hp': 'A'})]).kibo
        plan = release_plan(rows, self.ON)
        assert rows[-1] not in plan.go
        assert release_plan(rows, self.ON, families=[BIRD]).go == []
        assert release_plan(rows, ReleasePolicy(mode='always', keep_species=frozenset([BIRD]))).go == []
        assert len(release_plan(rows, ReleasePolicy(mode='always', keep_count=1, per_run=2)).go) == 2

    def test_affinity(self, tmp_path):
        """A kibo somebody fought with or patted stays, whatever the settings. One not read is on the first list only"""
        rows = judged(tmp_path, [kibo(i) for i in range(5)] + [kibo(5, affinity=2), kibo(6, affinity=0)]).kibo
        plan = release_plan(rows, replace(self.ON, grade_ceiling='S', keep_count=1, keep_partners='planned'))
        assert rows[5] not in plan.go and '亲和 Lv.2' in plan.stay[rows[5].slot]
        assert rows[6] not in plan.go and '亲和' in plan.stay[rows[6].slot]
        first = release_plan(rows, replace(self.ON, keep_count=1), reads=1, marked=False)
        assert rows[5] not in first.go and rows[6] in first.go

    def test_affinity_does_not_go_down(self):
        assert kibo(0, affinity=1).marks_of(kibo(0, affinity=3)).affinity == 3
        # Not read this time: used is used, but 1 has to be read again
        assert kibo(0, affinity=0).marks_of(kibo(0, affinity=3)).affinity == 3
        assert kibo(0, affinity=0).marks_of(kibo(0, affinity=1)).affinity == 0
        assert kibo(0, affinity=1).marks_of(kibo(0, affinity=3, score=4999)).affinity == 1


class TestPartnersKept:
    """Whose training partners a release keeps"""
    ALL = ReleasePolicy(mode='always', keep_count=3)
    PLANNED = replace(ALL, keep_partners='planned')

    @staticmethod
    def box(tmp_path, **change):
        """A raised one, a partner that `change` changes, four partners as good or better"""
        rows = judged(tmp_path, [kibo(0, level=30), kibo(1, stats={'crit': 'C'}, **change)] + [
            kibo(i, stats={'crit': 'B'}) for i in range(2, 6)]).kibo
        assert [k.verdict for k in rows[2:]] == ['partner'] * 4
        return rows

    def test_every_one_by_default(self, tmp_path):
        rows = self.box(tmp_path)
        plan = release_plan(rows, self.ALL)
        assert ReleasePolicy().keep_partners == 'all' and plan.go == []
        assert '可陪练' in plan.stay[rows[1].slot]

    def test_only_those_of_the_plan(self, tmp_path):
        rows = self.box(tmp_path)
        # The three best stay, partners as well, and so does the raised one
        assert [k.col for k in release_plan(rows, self.PLANNED).go] == [1, 2]
        assert release_plan(rows, self.PLANNED, families=[BIRD]).go == []
        assert release_plan(rows, self.PLANNED, specials={BIRD: 1}).go == []

    @pytest.mark.parametrize('change', [
        dict(locked=True), dict(crown=True), dict(any_crown=True), dict(shiny=True), dict(starlight=True),
        dict(rare=True), dict(used=True), dict(working=True), dict(reads=1), dict(level=20), dict(gold=1),
        dict(genes=['全能']), dict(genes=['胆识·优良']), dict(genes=['乱码乱码']), dict(unread=['factors']),
        dict(sign='装扮'), dict(sign='标记'),
    ])
    def test_no_other_rule_changes(self, tmp_path, change):
        rows = self.box(tmp_path, **change)
        assert rows[1] not in release_plan(rows, self.PLANNED).go

    def test_the_grade_counts_for_a_partner_too(self, tmp_path):
        rows = self.box(tmp_path)
        assert release_plan(rows, replace(self.PLANNED, grade_ceiling='D')).go == []

    def test_a_choice_that_is_not_known_keeps_them(self, tmp_path):
        assert release_plan(self.box(tmp_path), replace(self.ALL, keep_partners='')).go == []

    def test_a_change_only_lists_first_but_an_update_is_no_change(self):
        assert self.PLANNED.key() == self.ALL.key() + '/planned'
        assert self.ALL.key() == 'always/90/B/3/10/1/1/'

    def test_both_choices_counted(self, tmp_path):
        rows = self.box(tmp_path)
        for policy in (self.ALL, self.PLANNED, replace(self.PLANNED, mode='nearly_full', per_run=1)):
            assert partners_compared(rows, policy) == {'all': 0, 'planned': 2}
        assert partners_compared(rows, self.ALL, families=[BIRD]) == {'all': 0, 'planned': 0}
