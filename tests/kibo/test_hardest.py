"""KiboCollect.SpeciesOrder 'hardest': the last places of the house go to the kibo that are hardest to get"""
import math
from types import SimpleNamespace

import pytest

from tasks.combat.boss_catch import BossCatchOutcome
from tasks.explore.panel import RegionExploreStats
from tasks.kibo import box_full, collect, collector, lost_cards
from tasks.kibo.box_full import kibo_room_first, kibo_room_special
from tasks.kibo.collect import MISSED_VISITS, collect_stops
from tasks.kibo.collector import BOSS_AFTER, CITY, VALLEY, finished_species, hardest_first
from tasks.kibo.farm import FarmState
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.lost_cards import BossCards
from tasks.kibo.plate import KiboPlate
from tasks.map.route.extra import regional_explore_kibos
from tasks.world.keywords import WorldBoss
from tests.combat.test_boss_catch import StubBossCatch
from tests.conftest import MemoryFile
from tests.kibo.test_beside import _Aim
from tests.kibo.test_catch import _StubTimer
from tests.kibo.test_collect import FRIS, _Run, stop
from tests.kibo.test_collector import TestBosses as _Bosses
from tests.kibo.test_farm import StubFarmKibo
from tests.kibo.test_farm_special import camp, main as main  # noqa: F401 (the fixture)
from tests.kibo.test_zero_rate import _Cards, throws


def ids(names):
    return [KiboSpecies.find(name).id for name in names.split()]


# 缘岩山地: the four that were missing on 12-27, and others of that day
ROCKS = ids('焰灵偶 火烈鹰 钻山蜥 炎晶甲')
OTHERS = ids('汐灵偶 蔓音花 环尾猴 炎豹 粒粒蜥 粒扎德 粒粒大王 蓝宝刺 蓝晶刺')
LIZARD, ZAD = ids('粒粒蜥 粒扎德')
SMALL, HEAVY = 500467, 500468


class _Panel:
    """The panel of 缘岩山地 and 丰饶谷地 on 12-27"""
    ROWS = {
        100003: (93, dict(puzzle=(19, 19), challenge=(26, 26), wumi=(2, 2), astraxiom=(11, 11), kibo_catch=(9, 13),
                          teleports=(2, 2), facilities=(3, 3), bosses=(3, 3), scenic=(1, 1))),
        101001: (87, dict(puzzle=(23, 23), challenge=(73, 84), wumi=(12, 12), astraxiom=(17, 17), kibo_catch=(15, 20),
                          teleports=(2, 2), facilities=(5, 5), bosses=(1, 2), scenic=(1, 1))),
    }

    def __init__(self, percent=None):
        self.percent = percent

    def region_stats(self, plane, region_id):
        if region_id not in self.ROWS:
            return None
        percent, rows = self.ROWS[region_id]
        return RegionExploreStats(plane=plane, region_id=region_id, region_cn='',
                                  percent=self.percent or percent, **rows)


class TestOrder:
    @pytest.fixture
    def stops(self):
        return collect_stops(ROCKS + OTHERS, trial=True)

    @staticmethod
    def count(species):
        return int(species not in ROCKS + OTHERS)

    def test_the_day_it_was_made_for(self, stops):
        order = hardest_first(ROCKS + OTHERS, stops, _Panel(), self.count)
        # They finish their region, those with one camp before those with three
        assert set(order[:4]) == set(ROCKS) and set(order[:2]) == set(ids('焰灵偶 炎晶甲'))
        # What an egg gives comes last
        assert set(order[-2:]) == set(ids('粒粒蜥 蓝宝刺'))

    def test_finished_region(self, stops):
        assert finished_species(_Panel(), self.count, stops) == set(ROCKS)
        # More than kibo is missing there
        assert finished_species(_Panel(percent=85), self.count, stops) == set()
        # One of them stands nowhere
        assert finished_species(_Panel(), self.count, [s for s in stops if ROCKS[0] not in s.wants]) == set()
        # One was caught since the panel was read
        assert finished_species(_Panel(), lambda s: s == ROCKS[0] or self.count(s), stops) == set(ROCKS[1:])

    def test_no_panel_was_read(self, stops):
        assert finished_species(None, self.count, stops) == set()
        order = hardest_first(ROCKS + OTHERS, stops, None, self.count)
        assert sorted(order) == sorted(ROCKS + OTHERS) and set(order[-2:]) == set(ids('粒粒蜥 蓝宝刺'))


@pytest.mark.parametrize('keep, free, rare, first', [
    (5, 5, False, 4), (5, 5, True, 3), (5, 1, False, 0), (1, 3, True, 2), (0, 3, True, 3), (5, None, False, None)])
def test_places_for_first_catches(monkeypatch, keep, free, rare, first):
    config = SimpleNamespace(SpecialKibo=SimpleNamespace(KeepRoom=keep))
    monkeypatch.setattr(box_full, 'rare_open', lambda config: [VALLEY] if rare else [])
    monkeypatch.setattr(box_full, 'kibo_box_free', lambda config: free)
    assert kibo_room_first(config) == first
    if keep and free is not None:
        # As many as go in before the rest is for special kibo
        monkeypatch.setattr(box_full, 'kibo_box_free', lambda config: free - first)
        assert kibo_room_special(config)


class TestRound:
    """HEAVY is the harder one, `far` has it, `near` only the easy SMALL"""

    @pytest.fixture
    def run(self, tmp_path, monkeypatch):
        self.stops = [stop('near', {SMALL: 1.}, (10., 0.)), stop('far', {HEAVY: 1.}, (300., 0.))]
        monkeypatch.setattr(collect, 'collect_stops',
                            lambda species, locked=(), planes=(), trial=None: list(self.stops))
        run = _Run(tmp_path, {'near': [SMALL], 'far': [HEAVY]})
        run.collect_hardest = lambda species, stops: sorted(species, reverse=True)
        run.room = None
        monkeypatch.setattr(collect, 'kibo_room_first',
                            lambda config: None if run.room is None else run.room - run.cards)
        monkeypatch.setattr(collect, 'kibo_room_special', lambda config: run.room is not None and run.room <= run.cards)
        return run

    def test_one_place(self, run):
        run.room = 1
        assert run.kibo_collect({SMALL, HEAVY}, goal=1) == 1
        assert run.visited == ['far'] and run.kibo_box_full

    def test_without_the_setting(self, run):
        run.room, run.collect_hardest = 1, None
        run.kibo_collect({SMALL, HEAVY}, goal=1)
        assert run.visited == ['near'] and not run._farm_spared

    def test_the_easy_one_after_all_harder_ones(self, run):
        """Nobody at the camp of the harder one: the place is for the next"""
        run.room, run.there['far'] = 1, []
        assert run.kibo_collect({SMALL, HEAVY}, goal=1) == 1
        assert run.visited == ['far', 'near']

    @pytest.mark.parametrize('room', [None, 2, 5])
    def test_places_for_all(self, run, room):
        run.room = room
        assert run.kibo_collect({SMALL, HEAVY}, goal=1) == 2 and not run._farm_spared

    @pytest.mark.parametrize('room, cards', [(1, 1), (2, 2), (None, 2)])
    def test_both_at_one_stop(self, run, room, cards):
        """The easy one there gets a card only if there is room for it"""
        self.stops[:] = [stop('far', {SMALL: 1., HEAVY: 1.}, (300., 0.))]
        run.room, run.there['far'] = room, [SMALL, HEAVY]
        spot = run.farm_wild_spot

        def wild(stop, goal=None, **kwargs):
            # What the plates and the locks do in the game
            here = run.there['far']
            run.there['far'] = [s for s in here if s not in run._farm_spared]
            result = spot(stop, goal=goal, **kwargs)
            run.there['far'] += [s for s in here if s in run._farm_spared]
            return result
        run.farm_wild_spot = wild
        run.kibo_collect({SMALL, HEAVY}, goal=1)
        assert run.cards == cards and run._catch_record.count(HEAVY) == 1

    def test_no_way_to_the_harder_one(self, run, monkeypatch):
        run.room = 1
        monkeypatch.setattr(collect.CollectStop, 'way_plan', lambda s: -1. if s.key == 'far' else 60.)
        monkeypatch.setattr(collect.CollectStop, 'landings', (SimpleNamespace(id=1),), raising=False)
        for s in self.stops:
            s.landings = (SimpleNamespace(id=1),)
        assert run.kibo_collect({SMALL, HEAVY}, goal=1) == 1 and run.visited == ['near']

    @pytest.mark.parametrize('wants, spared, needed', [
        ({LIZARD, ZAD}, {LIZARD}, True), ({ZAD}, {LIZARD}, False), ({LIZARD, ZAD}, set(), False),
        # Its kind has no plate of its own to tell
        ({LIZARD, 500007}, {LIZARD}, False)])
    def test_a_name_is_needed(self, run, wants, spared, needed):
        run._farm_spared, run.collect_missing = frozenset(spared), frozenset({LIZARD, ZAD, 500007})
        assert run.collect_name_needed(stop('x', dict.fromkeys(wants, 1.))) == needed


class TestVisits:
    """Which species a world boss may be asked for"""

    @pytest.mark.parametrize('there, tried', [([], {SMALL: 1}), ([SMALL], {})])
    def test_counted(self, tmp_path, monkeypatch, there, tried):
        monkeypatch.setattr(collect, 'collect_stops',
                            lambda species, locked=(), planes=(), trial=None: [stop('near', {SMALL: 1.})])
        run, state = _Run(tmp_path, {'near': there}), FarmState()
        run.kibo_collect_state = lambda: state
        run.kibo_collect({SMALL}, goal=1)
        assert state.tried == tried

    @pytest.mark.parametrize('result, tried, missed, learned', [
        ('none', 1, 0, 1), ('missed', 1, 1, 1),
        # No card flew, the kibo may be an easy one
        ('no_card', 0, 0, 1), ('card_unreadable', 0, 0, 1), ('strong', 0, MISSED_VISITS, 1),
        # And here nobody was looked at: no empty camp either
        ('unnamed', 0, 0, 0)])
    def test_visits_that_tell_nothing(self, tmp_path, monkeypatch, result, tried, missed, learned):
        monkeypatch.setattr(collect, 'collect_stops',
                            lambda species, locked=(), planes=(), trial=None: [stop('near', {SMALL: 1.})])
        run, state, results = _Run(tmp_path, {}), FarmState(), [result]
        run.kibo_collect_state = lambda: state
        run.collect_visit = lambda stop, **kwargs: results.pop()
        run.kibo_collect({SMALL}, goal=1)
        assert not results and state.tried.get(SMALL, 0) == tried and state.missed.get('near', 0) == missed
        assert state.learned.get('near', [0])[0] == learned

    @pytest.mark.parametrize('sighted', [True, False])
    def test_no_name_is_no_miss(self, tmp_path, sighted):
        run = _Run(tmp_path, {})
        run._farm_spared = frozenset()

        def look(spot, **kwargs):
            run.kibo_spot_sighted, run.kibo_spot_unnamed = sighted, True
            return 'none'
        run.farm_wild_spot = look
        assert run.collect_visit(stop('near', {SMALL: 1.}), card='cheapest', reserve=0, goal=1) == 'unnamed'

    def test_kept_over_the_days(self):
        file = MemoryFile()
        state = FarmState(file, now=1798300000.)
        state.tried[SMALL] = 2
        state.missed['near'] = MISSED_VISITS
        state.save()
        later = FarmState(file, now=1798300000. + 2 * 86400)
        assert later.tried == {SMALL: 2} and later.missed == {}


class TestElites:
    MONKEY = _Bosses.MONKEY
    task = _Bosses.task

    @pytest.mark.parametrize('tried, bosses', [(0, 0), (BOSS_AFTER - 1, 0), (BOSS_AFTER, 1)])
    def test_after_some_visits_to_its_camps(self, task, tried, bosses):
        """钻山蜥, 炎晶甲, 蓝晶刺, 羊面悍狼 have camps and an elite"""
        for name, area in (('钻山蜥', 'valley'), ('炎晶甲', 'valley'), ('蓝晶刺', 'city'), ('羊面悍狼', 'city')):
            kibo, = ids(name)
            task.state.tried = {kibo: tried}
            task.config.KiboCollect.Area = area
            found = task.collect_bosses({kibo}, {})
            assert [b.cn for b in found] == [name] * bosses and all(b.kind == 'elite' for b in found)
            assert task.collect_bosses(set(), {}) == []
            task.config.KiboCollect.Bosses = False
            assert task.collect_bosses({kibo}, {}) == []
            task.config.KiboCollect.Bosses = True

    @pytest.mark.parametrize('order, room, asked', [
        ('fastest', 1, True), ('hardest', 1, False), ('hardest', 2, True), ('hardest', None, True)])
    def test_the_last_places(self, task, monkeypatch, order, room, asked):
        """环影猴 is easier to get than the one of the camps"""
        monkeypatch.setattr(collect, 'kibo_room_first', lambda config: room)
        monkeypatch.setattr(collector, 'collect_stops', lambda *args, **kwargs: [
            SimpleNamespace(key='near', kind='fight', plane=100000, position=(0., 0.), wants={3: 1.}, metres=60.)])
        monkeypatch.setattr(collector, 'hardest_first', lambda species, *args: sorted(species))
        monkeypatch.setattr(collector, 'stops_for_team', lambda stops, *args: stops)
        task.collect_locked = set
        task.config.KiboCollect.SpeciesOrder, task.results = order, ['caught']
        task.run()
        assert [run[0] for run in task.runs] == ['boss'] * asked + ['camps']


class TestCards:
    """What one try at an elite costs at the most"""

    def test_a_card_nothing_told_the_end_of_counts(self, tmp_path, monkeypatch):
        monkeypatch.setattr('tasks.combat.boss_catch.boss_name_ocr', lambda image: '森彩灵蝶')
        monkeypatch.setattr('tasks.combat.boss_catch.HP_BAR_WAIT', 0)
        rows = [{'result': 'unknown'}, {'result': 'unknown'}]
        stub = StubBossCatch(tmp_path, ['catch_ready'] * 9, [('escaped', rows, None, None)] * 9)
        throws, catch = [], stub.catch
        stub.catch = lambda **kwargs: throws.append(kwargs['throws']) or catch(**kwargs)
        out = stub.boss_weaken_and_catch(WorldBoss.find('森彩灵蝶'), max_throws=4)
        assert out.cards_spent == 4 and throws == [4, 2]

    def test_one_visit(self, tmp_path):
        """Getting away took longer than the pause: that was a second visit with five more cards"""
        main = StubFarmKibo(tmp_path, outcomes=[BossCatchOutcome(status='missed')] * 3)
        main.field_retreat = lambda: main.now.__setitem__(0, main.now[0] + 30)
        main.kibo_farm('森彩灵蝶', count=1, method='boss_only', max_wait=0, now_fn=lambda: main.now[0])
        assert len(main.boss_calls) == 1


class TestCardsOfTheDay:
    """KiboCollect.BossCards: all bosses together"""

    @pytest.fixture
    def file(self):
        return MemoryFile()

    def test_kept_until_the_next_day(self, file, monkeypatch):
        cards = BossCards(file, limit=10)
        assert cards.left() == 10
        # Told again after each card: in the air, then known. Only one that came back is none
        for results in (['unknown'], ['miss_refunded', 'unknown'],
                        ['miss_refunded', 'hit_failed', 'unknown', 'likely']):
            cards.add(throws(*results))
        assert cards.left() == BossCards(file, limit=10).left() == 7
        cards.begin()
        cards.add(throws('hit_failed', 'caught'))
        # The player may set less than were used up, or no limit
        assert [BossCards(file, limit=limit).left() for limit in (10, 3, 0)] == [5, 0, None]
        monkeypatch.setattr(lost_cards, 'server_day', lambda: 'tomorrow')
        assert cards.left() == BossCards(file, limit=10).left() == 10
        cards.begin()
        cards.add(throws('hit_failed'))
        assert BossCards(file, limit=10).left() == 9

    def test_counted_with_the_throw(self, file, monkeypatch):
        monkeypatch.setattr('tasks.kibo.catch.Timer', _StubTimer)

        def ui(*results):
            ui = _Cards([70.] * 9, results=list(results))
            ui.boss_cards = BossCards(file, limit=10)
            return ui
        ui('used', 'back', 'used').catch(card='blue', boss=True, throws=3)
        used = 10 - BossCards(file, limit=10).left()
        assert used >= 2
        # The run ended with an error, the card is gone
        broken = ui('used')
        broken.starlink_card_count = lambda: 1 / 0
        with pytest.raises(ZeroDivisionError):
            broken.catch(card='blue', boss=True, throws=3)
        assert 10 - BossCards(file, limit=10).left() == used + 1
        # A special kibo has a limit of its own, an ordinary one on the way is no boss
        ui('used').catch(card='blue', boss=True, throws=1, keep_room=False)
        ui('used').catch(card='cheapest', throws=1)
        assert 10 - BossCards(file, limit=10).left() == used + 1

    @staticmethod
    def boss(tmp_path, monkeypatch, cards, runs):
        monkeypatch.setattr('tasks.combat.boss_catch.boss_name_ocr', lambda image: '森彩灵蝶')
        monkeypatch.setattr('tasks.combat.boss_catch.HP_BAR_WAIT', 0)
        stub = StubBossCatch(tmp_path, ['catch_ready'] * 9, runs)
        stub.boss_cards, stub.asked, catch = cards, [], stub.catch

        def counted(**kwargs):
            stub.asked.append(kwargs['throws'])
            result = catch(**kwargs)
            if cards is not None and kwargs['keep_room']:
                cards.begin()
                cards.add(stub.throws_log)
            return result
        stub.catch = counted
        return stub

    @pytest.mark.parametrize('limit, asked, spent', [(3, [3, 1], 3), (10, [5, 3, 1], 5), (0, [5, 3, 1], 5)])
    def test_the_fight_ends_with_them(self, tmp_path, monkeypatch, file, limit, asked, spent):
        rows = throws('unknown', 'hit_failed')
        stub = self.boss(tmp_path, monkeypatch, BossCards(file, limit=limit),
                         [('escaped', rows, None, None)] * 2 + [('escaped', rows[:1], None, None)] * 9)
        if limit == 3:
            stub.catch_runs[1] = 'escaped', rows[:1], None, None
        out = stub.boss_weaken_and_catch(WorldBoss.find('森彩灵蝶'))
        assert stub.asked == asked and out.cards_spent == spent and out.status == 'escaped'

    def test_another_task(self, tmp_path, monkeypatch):
        stub = self.boss(tmp_path, monkeypatch, None, [('escaped', throws(*['hit_failed'] * 5), None, None)])
        assert stub.boss_weaken_and_catch(WorldBoss.find('森彩灵蝶')).cards_spent == 5

    MONKEY = _Bosses.MONKEY
    task = _Bosses.task

    @pytest.mark.parametrize('limit, tries', [(10, 2), (5, 1), (0, 2)])
    def test_no_way_to_a_boss_without_them(self, task, monkeypatch, file, limit, tries):
        monkeypatch.setattr(BossCards, 'for_config', classmethod(lambda cls, config: cls(file, limit=limit)))
        farm = task.kibo_farm

        def five(species, **kwargs):
            task.boss_cards.begin()
            task.boss_cards.add(throws(*['unknown'] * 5))
            return farm(species, **kwargs)
        task.kibo_farm, task.results = five, ['missed'] * 9
        for _ in range(3):
            task.run()
            assert task.boss_cards is None
        # The camps go on as before
        assert [run[0] for run in task.runs].count('boss') == tries
        assert [run[0] for run in task.runs].count('camps') == 3
        # The next day
        monkeypatch.setattr(lost_cards, 'server_day', lambda: 'tomorrow')
        task.state.missed.clear()
        task.run()
        assert [run[0] for run in task.runs][-2:] == ['boss', 'camps']




class TestAim:
    @pytest.mark.parametrize('name, spared, thrown', [
        ('粒粒蜥', {LIZARD}, False), ('粒扎德', {LIZARD}, True), ('', {LIZARD}, True), ('粒粒蜥', set(), True)])
    def test_the_plate_over_the_lock(self, monkeypatch, name, spared, thrown):
        monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image, **kwargs: [
            KiboPlate((640, 200), .8, name=name), KiboPlate((900, 200), .8, name='粒粒蜥')])
        ui = _Aim([(None, 640)])
        ui.device = SimpleNamespace(image=None, stuck_record_add=lambda button: None)
        ui.appear = lambda button: False
        assert ui.starlink_aim(goal=1, wanted=KiboSpecies.instances[ZAD], spared=spared) == thrown
        assert ui.aim_spared == (not thrown) and not ui.aim_beside

    @pytest.mark.parametrize('name, caught', [('粒扎德', True), ('', False)])
    def test_no_card_without_a_name(self, main, monkeypatch, name, caught):  # noqa: F811
        """At a stop both live at"""
        monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: name)
        calls = []
        main.catch = lambda **kwargs: calls.append(kwargs['spared']) or 'caught'
        main._farm_spared, main.collect_missing = frozenset({LIZARD}), frozenset({LIZARD, ZAD})
        spot = camp()
        spot.wants = {LIZARD: 1., ZAD: 1.}
        assert main.farm_wild_spot(spot, goal=1) == ('caught' if caught else 'none')
        assert calls == [frozenset({LIZARD})] * caught and main.kibo_spot_unnamed == (not caught)


def test_the_species_are_on_the_lists():
    assert set(ROCKS) <= set(regional_explore_kibos(region_id=100003)) and FRIS == CITY and math.isfinite(BOSS_AFTER)
