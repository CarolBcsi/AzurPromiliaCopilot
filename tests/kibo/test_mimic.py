"""Kibo that disguise themselves: a place beside the camp, star-link at the lump, and no empty camp"""
import math
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.config.config_file import ConfigFile
from tasks.kibo.catch import AIM_DOWN_SECONDS, ELITE_LOCKS, OTHER_ASIDE, aside_sweep, one_more
from tasks.kibo.collect import EMPTY_RETRY, HIDDEN_SECONDS, LOOK_SECONDS, collect_stops, look_seconds
from tasks.kibo.farm import FarmState, KiboFarmMixin
from tasks.kibo.high import forget_high
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.keywords.pack import MIMICS, PACKS
from tasks.kibo.mimic import (
    MIMIC_FAR, MIMIC_SPECIES, mimic_camps, is_hidden_left, mimic_stand, mimic_sweep, mimics_at,
    past_camp)
from tasks.kibo.plate_view import PLATE_SHOWN
from tasks.kibo.stand import Stand, is_dry
from tasks.map.route.walk import load_walk
from tests.kibo.test_beside import _Aim
from tests.kibo.test_collect import _Run, stop
from tests.kibo.test_farm_special import main as main  # noqa: F401 (the fixture)

FRIS = 101000
WOLF, SHEEP = (KiboSpecies.find(name).id for name in ('咩呜狼', '羊面悍狼'))
RED, ICE, GEM, HORN = (KiboSpecies.find(name).id for name in ('炎晶甲', '蓝晶刺', '蓝宝刺', '蓝角刺'))
LUMP = (782.6, 104.5)
WHEAT = KiboSpecies.find('粒粒大王').id, KiboSpecies.find('粒扎德').id
STAND = Stand((782.6, 111.5), LUMP, 7., 222., hidden=True)


class TestData:
    def test_who_they_are(self):
        assert {KiboSpecies.instances[s].cn for s in MIMIC_SPECIES} == {
            '炎晶甲', '赤晶甲', '菜鸡', '蓝宝刺', '蓝角刺', '蓝晶刺'}
        assert all(set(members) <= {row[0] for row in PACKS[group]} for group, members in MIMICS.items())

    def test_the_camps(self):
        assert mimics_at(FRIS, (783, 104)) == {RED} and mimics_at(FRIS, (900.2, 1121.9)) == {ICE}
        assert mimics_at(FRIS, (458.6, 1443.1)) == {GEM, HORN} and not mimics_at(FRIS, (401.1, 599.1))

    def test_each_has_a_place_beside_it(self):
        for plane, camps in mimic_camps().items():
            walk = load_walk(plane)
            for camp in camps:
                there = mimic_stand(walk, plane, camp)
                assert there is not None and there.hidden and there.metres in MIMIC_FAR and is_dry(walk, there.position)
                assert math.dist(there.position, camp) < PLATE_SHOWN

    def test_the_nearest_side(self):
        walk = load_walk(FRIS)
        south, north = (mimic_stand(walk, FRIS, LUMP, start=(LUMP[0], LUMP[1] + dz)) for dz in (-100, 100))
        assert south.position[1] < LUMP[1] < north.position[1]
        # Over the middle and out on the other side
        assert past_camp(None, FRIS, south) == [LUMP, pytest.approx((LUMP[0], LUMP[1] + 5.), abs=1.5)]
        assert mimic_stand(None, FRIS, LUMP) is None

    def test_the_sweep(self):
        offsets = list(mimic_sweep())
        assert offsets[0] == (0, 22) and min(dy for _, dy in offsets) == 0 and len(offsets) * .15 < AIM_DOWN_SECONDS
        assert {dx for dx, _ in offsets} == set(range(-192, 193, 24))

    def test_what_it_costs(self):
        lone = stop('near', {RED: 1.})
        assert look_seconds(lone, {RED}) == LOOK_SECONDS + HIDDEN_SECONDS and look_seconds(lone, {GEM}) == LOOK_SECONDS

    def test_the_visits_of_before_are_forgotten_once(self):
        red, bird = 'fight:101000:783,104', 'fight:100000:385,-129'
        learned = {red: [3, 0], bird: [2, 0], 'fight:101000:401,599': [2, 0]}
        # A bird was looked up at since 0.4.65
        forget_high(learned, since=3)
        assert red not in learned and learned[bird] == [2, 0] and len(learned) == 2


@pytest.fixture
def lying(main, monkeypatch):  # noqa: F811
    """She stands beside the lump. `main.log`: what she does, `main.sees`: what the looks find"""
    main.log, main.sees = [], [None, None]
    main.counts = {RED: 0}
    main.kibo_stand, main.kibo_team, main.kibo_bar_bearing = STAND, None, None
    main.minimap = SimpleNamespace(plane=FRIS, position=STAND.position)
    main.kibo_catch_record = lambda: SimpleNamespace(count=main.counts.get)
    main.kibo_look = lambda **look: main.log.append('look') or main.sees.pop(0)
    main._kibo_stand_goto = lambda point, **kwargs: main.log.append(tuple(round(v) for v in point))
    main.nav_walk = lambda plane: None
    main.is_special_here = lambda census=True: False
    main.kibo_seen = False

    def catch(sweep=None, **kwargs):
        main.log.append(('catch', sweep is mimic_sweep, kwargs.get('others', False), main.kibo_sighted.get('up')))
        return main.ends.pop(0)
    main.catch, main.ends = catch, ['none']
    monkeypatch.setattr('tasks.kibo.farm.save_frame', lambda image, folder, name, **kwargs: main.log.append(name))
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '炎晶甲')
    main.spot = next(s for s in collect_stops({RED}, planes=(FRIS,)))
    return main


class TestVisit:
    def test_star_link_first_then_over_it(self, lying):
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'none'
        assert lying.log == [
            'look', '101000_783_104_before', ('catch', True, True, None), (783, 104), (783, 100), 'look',
            '101000_783_104_after']
        assert not lying.kibo_spot_sighted and lying.kibo_stand is None

    def test_the_lock(self, lying):
        lying.ends = ['caught']
        lying.caught_name = '炎晶甲'
        lying.throws_log = [{'panel': None, 'rate': 42.9, 'result': 'caught'}]
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'caught' and lying.log.count('look') == 1
        assert lying.kibo_hidden_locked

    def test_it_woke(self, lying):
        lying.sees, lying.ends = [None, 40.], ['none', 'caught']
        lying.catch, sweep = Mock(side_effect=['none', 'caught']), None
        lying.farm_name_read = lambda name: KiboSpecies.instances[RED]
        lying.caught_name = '炎晶甲'
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'caught' and lying.kibo_spot_sighted
        assert lying.catch.call_args.kwargs.get('sweep') is sweep

    def test_no_aim_beside_a_special_one(self, lying):
        lying.is_special_here = lambda census=True: True
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'none' and lying.log.count('look') == 2
        assert not any(row[0] == 'catch' for row in lying.log)

    def test_no_card_for_one_without_a_name(self, lying):
        # Few places left, and one that gets no card now lives here too
        lying.collect_name_needed = lambda spot: True
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'none'
        assert lying.log[2:5] == [(783, 104), (783, 100), 'look']

    def test_up_high_she_stays_beside_it(self, lying):
        lying.kibo_stand = STAND._replace(rise=6.)
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'none'
        assert lying.log[2:] == [('catch', True, True, round(lying.kibo_stand.up))]

    def test_a_farm_does_not(self, lying):
        lying.kibo_stand = None
        assert lying.farm_wild_spot(lying.spot, goal=1) == 'none' and lying.log == ['look']

    @pytest.mark.parametrize('count, plan, there', [
        (0, None, 7.), (1, None, None), (0, STAND._replace(hidden=False, rise=6., metres=5.), 5.),
        (0, STAND._replace(hidden=False, metres=16.), 16.)])
    def test_where_she_stands(self, lying, monkeypatch, count, plan, there):
        walks = []
        lying.counts[RED] = count
        lying.minimap.position = (0., 0.)
        lying.nav_walk = load_walk
        lying.kibo_stand_plan = lambda *args: plan
        lying.kibo_goto = lambda plane, position, **kwargs: walks.append(position) or True
        lying.kibo_stand_at = lambda stand: setattr(lying, 'kibo_stand', stand)
        lying.kibo_stand = None
        assert lying.farm_goto_spot(lying.spot) and len(walks) == 1
        stand = lying.kibo_stand
        assert (stand and stand.metres) == there
        # Outside of an alarm she goes in as ever
        assert stand is None or stand.hidden == (there < 16.)


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr('tasks.story.game_time.GameTime.__init__', lambda self, config, device=None: None)
    monkeypatch.setattr('tasks.story.game_time.GameTime.game_time_look', lambda self: 23.5)
    run, state = _Run(tmp_path, {}), FarmState()
    run.device, run.is_field_combat = SimpleNamespace(image=None), lambda: False
    run.state, run.kibo_collect_state = state, lambda: state
    return run


class TestRun:
    def test_no_empty_camp(self, run):
        assert run.kibo_collect({RED}, goal=1, planes=(FRIS,)) == 0
        key, = run.visited
        assert not run.state.learned.get(key) and not run.state.missed.get(key) and not run.state.tried
        assert run.state.ready[key] > EMPTY_RETRY

    @pytest.mark.parametrize('held, fight', [('fight', False), ('', True)])
    def test_no_menu_in_a_fight(self, run, monkeypatch, held, fight):
        look = Mock()
        monkeypatch.setattr('tasks.story.game_time.GameTime.game_time_look', look)
        run.world_held, run.is_field_combat = held, lambda: fight
        here = next(s for s in collect_stops({RED}, planes=(FRIS,)))
        assert run.collect_visit(here, card='cheapest', reserve=0, goal=1) == 'hidden' and not look.called

    def test_the_lock_of_the_stop_before(self, run):
        # Nobody in sight calls no catch(): what the last one left is not of this camp
        for ident, ended in ((WHEAT[0], 'none'), (RED, 'hidden')):
            here = next(s for s in collect_stops({ident}, planes=(FRIS,)))
            run.aim_beside, run.looks = True, []
            assert run.collect_visit(here, card='cheapest', reserve=0, goal=1) == ended and len(run.looks) == 1

    def test_one_that_was_caught_is(self, run):
        run._catch_record.caught(RED)
        run.kibo_collect({RED}, goal=2, planes=(FRIS,))
        assert run.state.learned[run.visited[0]] == [1, 0]


class TestLimit:
    NIGHT, NOON = 23.5, 12.

    @pytest.mark.parametrize('visits, by_day, by_night, unknown', [
        ([], True, True, True), ([23.5], True, True, True),
        # The third one at the other time
        ([23.5, 2.], True, False, True), ([12., 13.], False, True, True), ([12., 2.], True, True, True),
        ([None, None], True, True, True), ([None, 2., 12.], False, False, False), ([None] * 3, False, False, False)])
    def test_three_over_day_and_night(self, visits, by_day, by_night, unknown):
        assert [is_hidden_left(visits, day) for day in (True, False, None)] == [by_day, by_night, unknown]
        # A lock by night is proven
        assert is_hidden_left(visits, False, {False}) and is_hidden_left(visits, True, {False}) == by_day

    def rounds(self, run, monkeypatch, hours):
        """The visits of one round for each game hour"""
        out = []
        for hour in hours:
            monkeypatch.setattr('tasks.story.game_time.GameTime.game_time_look', lambda self, hour=hour: hour)
            run.state.ready, run.visited = {}, []
            run.kibo_collect({RED}, goal=1, planes=(FRIS,))
            out.append(len(run.visited))
        return out

    def test_the_rounds_of_a_day(self, run, monkeypatch):
        night, noon = self.NIGHT, self.NOON
        assert self.rounds(run, monkeypatch, [night, night, night]) == [1, 1, 0] and not run.collect_closed
        assert self.rounds(run, monkeypatch, [noon, noon, night]) == [1, 0, 0] and run.collect_closed

    def test_no_clock(self, run, monkeypatch):
        assert self.rounds(run, monkeypatch, [None] * 4) == [1, 1, 1, 0] and run.collect_closed

    def test_no_limit_once_one_was_locked(self, run, monkeypatch):
        night, noon = self.NIGHT, self.NOON
        run.state.hidden_locks = [22.]
        assert self.rounds(run, monkeypatch, [night] * 4 + [noon]) == [1, 1, 1, 1, 0] and not run.collect_closed

    @pytest.mark.parametrize('ended, caught, locked, proven', [
        ('caught', RED, True, True), ('caught', RED, False, False), ('missed', None, True, False),
        ('caught', WHEAT[1], True, False), ('caught', None, True, False)])
    def test_what_proves_it(self, run, ended, caught, locked, proven):
        def visit(*args, **kwargs):
            run.kibo_hidden_locked = locked
            run.caught_kibo = KiboSpecies.instances.get(caught)
            run._catch_record.caught(RED)
            return ended
        run.collect_visit = visit
        run.kibo_collect({RED}, goal=1, planes=(FRIS,))
        assert run.state.hidden_locks == [23.5] * proven and not run.state.hidden

    def test_it_is_kept(self, run, tmp_path):
        run.state.hidden_locks = [23.5]
        # Over the day, the visits are not
        file = ConfigFile('t', 'kibo_collect', folder=str(tmp_path))
        run.state.file, run.state.hidden = file, {'near': [2., None]}
        run.state.save()
        assert FarmState(file).hidden == {'near': [2., None]}
        later = FarmState(file, now=time.time() + 86400)
        assert later.hidden_locks == [23.5] and not later.hidden

    def test_not_where_another_one_is_wanted(self, run):
        here = next(s for s in collect_stops({RED}, planes=(FRIS,)))
        run.state.hidden[here.key] = [None] * 3
        assert run.collect_hidden_over([here], run.state, {RED}) == ({here.key}, {here.key})
        here.wants[WHEAT[0]] = 1.
        assert run.collect_hidden_over([here], run.state, {RED, WHEAT[0]}) == (set(), set())


def test_nothing_gets_a_card_there_any_more(run):
    # A card was used up, its place is taken: no look round for nobody (live 12-28, 10 s)
    run.collect_left, run.collect_likely = lambda stop, goal: (set(), set()), lambda stop, result: None
    here = stop('near', {RED: 1.})

    def spot(*args, **kwargs):
        run.throws_log = [{'result': 'likely', 'panel': None}]
        return 'full'
    run.farm_wild_spot = Mock(side_effect=spot)
    run.collect_visit(here, card='cheapest', reserve=0, goal=1)
    assert run.farm_wild_spot.call_count == 1 and run._farm_used == {'near'}


class TestPack:
    KING, FRIEND = WHEAT

    @pytest.fixture
    def field(self):
        here = next(s for s in collect_stops({self.KING}, planes=(FRIS,)) if round(s.position[0]) == 401)
        walks = []
        ui = SimpleNamespace(
            minimap=SimpleNamespace(position=here.position), kibo_trial=None, nav_walk=lambda plane: None,
            farm_new_here=lambda spot: {self.KING}, kibo_passed=[('粒扎德', 90., None), ('粒扎德', 90., 6.)],
            _kibo_stand_goto=lambda point, **kwargs: walks.append(point), walks=walks)
        return ui, here

    def test_up_to_one_of_it(self, field):
        ui, here = field
        assert KiboFarmMixin.farm_pack_follow(ui, here)
        assert ui.walks == [pytest.approx((here.position[0] + 4., here.position[1]))]

    @pytest.mark.parametrize('passed', [[], [('普隆', 90., 6.)], [('', 90., 6.)], [('粒扎德', 90., 3.)]])
    def test_nobody_of_it(self, field, passed):
        ui, here = field
        ui.kibo_passed = passed
        assert not KiboFarmMixin.farm_pack_follow(ui, here) and not ui.walks


class TestNeighbour:
    @pytest.mark.parametrize('name, found', [
        ('蓝角刺', HORN), ('萨角刺', HORN), ('蓝宝剌', GEM), ('蓝', None), ('', None), ('蓝刺刺', None)])
    def test_a_glyph_misread(self, name, found):
        kibo = KiboFarmMixin.farm_name_read(SimpleNamespace(_farm_around={GEM, HORN}), name)
        assert (kibo and kibo.id) == found

    @pytest.mark.parametrize('counts, others', [({GEM: 0, HORN: 1}, True), ({GEM: 0, HORN: 0}, False),
                                                ({GEM: 1, HORN: 1}, False)])
    def test_one_never_caught_beside_it(self, counts, others):
        ui = SimpleNamespace(_farm_around={GEM, HORN}, _farm_spared=frozenset(), _farm_full=frozenset(),
                             kibo_catch_record=lambda: SimpleNamespace(count=counts.get))
        ui.farm_new_here = lambda spot: KiboFarmMixin.farm_new_here(ui, spot)
        assert KiboFarmMixin.farm_others(ui, SimpleNamespace(wants=counts)) == others

    def aim(self, locks, finds):
        ui = _Aim(locks)
        ui.sweeps = []

        def find(hold, sweep, **kwargs):
            ui.sweeps.append(list(sweep))
            return finds.pop(0)
        ui.aim_find = find
        ui.thrown = ui.starlink_aim(goal=1, others=True)
        return ui

    def test_the_aim_goes_past_it(self):
        # Live 12-28: 蓝角刺 with 1/5 under the crosshair, three visits ended there
        ui = self.aim([(1, None), (None, None)], [True])
        assert ui.thrown and not ui.aim_beside and len(ui.sweeps) == 1
        assert min(abs(dx) for dx, _ in ui.sweeps[0]) == OTHER_ASIDE

    @pytest.mark.parametrize('locks, finds', [
        ([(1, None)], [False]), ([(1, None)] * 3, [True, True])])
    def test_not_for_ever(self, locks, finds):
        ui = self.aim(locks, finds)
        assert not ui.thrown and ui.aim_beside and not ui.aim_full and not ui.locks and not finds

    def fight(self, locks, finds, **kwargs):
        ui = _Aim(locks)
        ui.aim_elite, ui.aim_elite_find = Mock(return_value=False), Mock(side_effect=finds)
        ui.aim_find = Mock(return_value=False)
        ui.thrown = ui.starlink_aim(goal=1, others=True, **kwargs)
        return ui

    def test_the_elite_in_a_fight(self):
        # Live 12-28 07:58: 羊面悍狼 with its bar in the picture, and three locks on the 咩呜狼 around it
        ui = self.fight([(3, None)] * 3 + [(None, None)], [True] * 3, elite=True)
        assert ui.thrown and ui.aim_how == 'elite' and not ui.aim_beside
        # Without one the aim goes by its sweep, as ever
        ui = self.fight([(3, None)], [], elite=False)
        assert not ui.thrown and ui.aim_beside and not ui.aim_elite.called and ui.aim_find.call_count == 1

    def test_the_elite_not_for_ever(self):
        ui = self.fight([(3, None)] * (ELITE_LOCKS + 1), [True] * ELITE_LOCKS, elite=True)
        assert not ui.thrown and ui.aim_beside and not ui.locks

    def test_no_card_at_the_elite_without_a_rate(self):
        ui = _Aim([])
        ui.aim_elite, ui.aim_elite_find = Mock(return_value=True), Mock(return_value=False)
        ui.device = SimpleNamespace(image=None)
        ui.aim_rate_read, ui.appear = lambda: None, lambda button: True
        ui.starlink_progress = lambda: None
        assert not ui.starlink_aim(goal=1, others=True, elite=True) and not ui.hold.release.called

    def test_who_the_elite_is(self):
        spot = next(s for s in collect_stops({SHEEP}, planes=(FRIS,)))
        ui = SimpleNamespace(_farm_around={SHEEP, WOLF}, kibo_trial=None, farm_new_here=lambda spot: {SHEEP})
        ui.farm_elites = lambda spot: KiboFarmMixin.farm_elites(ui, spot)
        assert ui.farm_elites(spot) == {SHEEP} and KiboFarmMixin.farm_elite_new(ui, spot)
        ui.farm_new_here = lambda spot: {WOLF}
        assert not KiboFarmMixin.farm_elite_new(ui, spot)

    def test_both_sides(self):
        offsets = list(aside_sweep((150, 0)))
        assert all(abs(dx) <= 192 and abs(dx - 150) >= OTHER_ASIDE for dx, _ in offsets) and offsets[0][0] < 150

    def test_after_a_card(self):
        # 3/5 where 咩呜狼 stood at 2: it is not 羊面悍狼
        assert one_more({2}) == {2, 3} and one_more(set()) == set()
