"""Camps whose kibo begin the fight: first in the plan, nothing is struck there, and who comes from behind is fought"""
import time
from types import SimpleNamespace

import pytest

from alasio.base.timer import Timer

from tasks.map.keywords import MapPlane
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import RouteRun
from tasks.particle import farm
from tasks.particle.farm import ParticleFarm, ParticleSpecialStop
from tasks.particle.keywords import ParticleCamp
from tasks.particle.plan import ParticleGain, is_attacker, leg_rank
from tests.particle.test_farm import stub  # noqa: F401
from tests.particle.test_gate import CAMP
from tests.particle.test_lock import BESIDE, COLOUR, OTHER, OVER, OWN, SPECIAL, UNREAD, WORD, Camp
from tests.particle.test_stand import _scanned

NOBODY = {}


@pytest.fixture
def camp(monkeypatch):
    monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'attacks', True)
    monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'wary', True)
    camp = Camp(monkeypatch, cameras=[90.] * 200)
    camp.ui.config.ParticleFarm = SimpleNamespace(AttackFirst='prefer')
    camp.ui.field_search_walk = lambda dx, dy, duration: camp.done.append('run')
    return camp


@pytest.mark.parametrize('looks', [
    [{OVER: OWN}] * 60, [{OVER: OWN, BESIDE: OWN}] * 60, [{BESIDE: OWN}] * 60, [{OVER: OWN, BESIDE: UNREAD}] * 60,
    [NOBODY] * 60, [{OVER: UNREAD}] * 60, [{OVER: WORD}] * 60, [{OVER: OTHER}] * 60])
def test_nothing_is_struck_there(camp, looks):
    began = camp.now
    camp.visit(*looks[:20])
    assert 'attack' not in camp.done
    # Not left before its time
    assert camp.now - began > farm.ATTACK_SECONDS and camp.done[-1] == '|'


def test_it_is_struck_where_the_setting_says_so(camp):
    camp.ui.config.ParticleFarm.AttackFirst = 'any'
    camp.ui._field_kibo_at = 0.
    assert 'attack' in camp.visit(*[{OVER: OWN}] * 9)


def test_she_goes_to_what_she_sees_and_looks_round(camp, monkeypatch):
    # A plate from afar, then one right before her
    monkeypatch.setattr(farm, 'plate_scale', lambda image, plate: 1.1)
    steps = camp.visit({BESIDE: OWN})
    assert 'walk' in steps and 'lock' not in steps
    monkeypatch.setattr(farm, 'plate_scale', lambda image, plate: 2.4)
    steps = camp.visit(*[{OVER: OWN}] * 5)
    assert steps.count('turn') >= farm.TURNS_AROUND and 'run' in steps


@pytest.mark.parametrize('looks, seconds, over', [(9, 19., False), (9, 21., True), (4, 21., False), (4, 80., True)])
def test_when_she_leaves(camp, looks, seconds, over):
    ui = camp.ui
    with ui.particle_gate(CAMP):
        ui._particle_since, ui._particle_looks = camp.now - seconds, looks
        # Neither one of its own nor a step towards it keeps her there
        ui._particle_own_read, ui._particle_step = (camp.now, looks), (camp.now, looks)
        assert ui.particle_time_over() is over


class TestBar:
    """12-30: four camps fought her already, she turned away after the first look with an HP bar and left them"""

    @pytest.fixture
    def bars(self, monkeypatch):
        bars = []
        monkeypatch.setattr(farm, 'enemy_bars', lambda image, near=False: bars if near else [])
        return bars

    def look(self, camp):
        camp.picture()
        camp.ui._field_starting = True
        camp.ui.field_kibo_plates()
        return camp.ui.field_bar_stay()

    def test_she_stands_still(self, camp, bars):
        ui = camp.ui
        with ui.particle_gate(CAMP):
            assert not self.look(camp)
            bars.append(1)
            # A large one beside her is one for the fight too
            assert self.look(camp) and ui.field_enemy_bars() == [1]
            # For a moment after it, not for good
            bars.clear()
            assert self.look(camp)
            camp.now += farm.BAR_STAY
            assert not self.look(camp)
        assert not camp.done

    def test_not_for_good(self, camp, bars):
        bars.append(1)
        with camp.ui.particle_gate(CAMP):
            began = camp.now
            while self.look(camp):
                camp.now += 1.
            assert farm.BAR_MOST <= camp.now - began < farm.BAR_MOST + 3
            # The next one in a row only after a while without
            assert not self.look(camp)
            bars.clear()
            camp.now += farm.BAR_STAY
            assert not self.look(camp)
            bars.append(1)
            assert self.look(camp)

    def test_her_time_does_not_end_meanwhile(self, camp, bars):
        ui = camp.ui
        with ui.particle_gate(CAMP):
            self.look(camp)
            ui._particle_since, ui._particle_looks = camp.now - farm.ATTACK_SECONDS, farm.ATTACK_LOOKS
            assert ui.particle_time_over()
            bars.append(1)
            self.look(camp)
            assert not ui.particle_time_over()
            ui._particle_since = camp.now - farm.MOST_SECONDS
            assert ui.particle_time_over()

    def test_not_at_other_camps(self, camp, bars, monkeypatch):
        bars.append(1)
        monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'attacks', False)
        with camp.ui.particle_gate(CAMP):
            assert not self.look(camp) and camp.ui.field_enemy_bars() == []


def _turned(camp, *looks, bars=1, apart=.7, scan=True):
    said = []
    if scan:
        _scanned(camp)
    with camp.ui.particle_gate(CAMP):
        for look in looks:
            camp.seen = dict(look)
            camp.now += apart - .3
            camp.picture()
            said.append(camp.ui.field_turned_look([None] * bars))
    return said


class TestBehindHer:
    """12-29 20:24: she left the two 嘻哈蝠 of the camp she had come for, a turn had shown them"""

    def test_it_is_fought(self, camp):
        assert _turned(camp, *[NOBODY] * 5) == ['wait'] * 3 + ['fight', 'wait']
        assert 'fought' in camp.lines['ParticleTurned'] and not camp.done
        # Not before WORD_SECONDS, however many pictures there are
        assert _turned(camp, *[NOBODY] * 5, apart=.35) == ['wait'] * 5

    def test_a_picture_counts_once(self, camp):
        ui = _scanned(camp).ui
        with ui.particle_gate(CAMP):
            ui.device.frame_time = 100.
            assert [ui.field_turned_look([None]) for _ in range(9)] == ['wait'] * 9

    def test_without_a_bar_she_leaves_in_the_end(self, camp):
        assert _turned(camp, *[NOBODY] * 8, bars=0, apart=2.) == ['wait'] * 6 + ['leave'] * 2

    def test_as_before_without_the_scan(self, camp):
        """Main, 12-30: a wild special kibo is never hit, so only with the proof that none is here"""
        assert _turned(camp, *[NOBODY] * 5, scan=False) == ['leave'] * 5
        assert 'TURNED fight left, no scan proof' in camp.lines['ParticleTurned']
        # Too old, and too far from here
        for change in ({'ago': farm.CLEAR_SECONDS + 1.}, {'place': (10., 60.)}):
            _scanned(camp, **change)
            assert _turned(camp, *[NOBODY] * 5, scan=False) == ['leave'] * 5
        # It runs out while she looks
        _scanned(camp, ago=farm.CLEAR_SECONDS - 1.)
        assert _turned(camp, *[NOBODY] * 5, scan=False) == ['wait', 'leave', 'leave', 'leave', 'leave']

    @pytest.mark.parametrize('lang, scans', [('cn', True), ('jp', False)])
    def test_never_on_a_client_without_a_scan(self, camp, monkeypatch, lang, scans):
        ui = _scanned(camp).ui
        monkeypatch.setattr(farm, 'game_lang', lambda: lang)
        clear = camp.now, 100000, (10., 20.)
        ui.special_clear_scan = lambda: setattr(ui, '_special_clear', clear) or True
        ParticleFarm.particle_scan(ui, CAMP)
        assert (ui._particle_scan is not None) is scans
        assert ('fight' in _turned(camp, *[NOBODY] * 5, scan=False)) is scans

    @pytest.mark.parametrize('change', [
        {'_special_sign_at': 90.}, {'_field_special_at': 90.}, {'is_rare_place': lambda: True}, {'_particle_named': 1}])
    def test_as_before_with_a_sign(self, camp, change):
        with _scanned(camp).ui.particle_gate(CAMP):
            camp.ui.__dict__.update(change)
            assert camp.ui.field_turned_look([None]) == 'leave'

    def test_as_before_elsewhere(self, camp, monkeypatch):
        assert camp.ui.field_turned_look([None]) == 'leave'
        camp.ui.config.SpecialKibo.Unproven = 'strict'
        assert _turned(camp, NOBODY) == ['leave']
        camp.ui.config.SpecialKibo.Unproven = 'usual'
        monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'attacks', False)
        assert _turned(camp, NOBODY) == ['leave']

    def test_a_special_one_is_not_fought(self, camp, monkeypatch):
        with _scanned(camp).ui.particle_gate(CAMP) as gate:
            gate.particle_doubt('a name in another colour')
            assert camp.ui.field_turned_look([None]) == 'leave'
            monkeypatch.setattr(gate, 'is_word_shown', lambda image: True)
            with pytest.raises(ParticleSpecialStop):
                camp.ui.field_turned_look([None])
        # And one that shows its name ends the visit, before any fight as at every camp
        with pytest.raises(ParticleSpecialStop):
            camp.visit({OVER: OWN}, {BESIDE: SPECIAL})
        camp.visit({OVER: OWN, BESIDE: COLOUR}, {OVER: OWN})
        assert 'attack' not in camp.done


class TestOrder:
    @pytest.fixture
    def farmer(self, stub, tmp_path, monkeypatch):  # noqa: F811
        stub.particle_record = RouteRecord(farm.ConfigFile('apc', 'route', folder=str(tmp_path)))
        # Wind: 11 places with 迅狼, and many calm ones
        stub.particle_weights = {703: 1.}
        monkeypatch.setattr(farm, 'PARTICLE_PLANES', (100000,))
        return stub

    @staticmethod
    def ranks(legs):
        return [all(map(is_attacker, leg.targets)) for _, leg in legs]

    def test_legs(self, farmer):
        assert farmer.config.ParticleFarm.AttackFirst == 'only'
        farmer.config.ParticleFarm.AttackFirst = 'prefer'
        ranks = self.ranks(farmer.particle_legs())
        assert any(ranks) and not all(ranks) and ranks == sorted(ranks, reverse=True)
        farmer.config.ParticleFarm.AttackFirst = 'only'
        assert all(self.ranks(farmer.particle_legs()))
        # Wood has none
        farmer.particle_weights = {706: 1.}
        assert farmer.particle_legs() == []

    def test_those_that_stand_again_come_before_the_others(self, farmer, monkeypatch):
        farmer.config.ParticleFarm.AttackFirst = 'prefer'
        plane, ran = MapPlane.find(100000), []
        clock = SimpleNamespace(now=time.time())
        monkeypatch.setattr(farm, 'time', SimpleNamespace(time=lambda: clock.now, strftime=time.strftime))
        legs = farmer.particle_legs()
        first = [row for row in legs if not leg_rank(row[1], 'prefer')][:1]
        others = [row for row in legs if leg_rank(row[1], 'prefer')][:3]
        planned = farmer.particle_camps_ready
        monkeypatch.setattr(farmer, 'particle_legs', lambda: first + others)
        monkeypatch.setattr(farmer, 'particle_camps_ready', lambda plane: [
            target for target in planned(plane) if target in first[0][1].targets])
        monkeypatch.setattr(farmer, 'particle_enough', lambda: False)

        # Two legs take longer than the camp rests
        def route_run(plan, handler, record=None, deadline=None, enough=None):
            leg, = plan.legs
            ran.append(leg_rank(leg, 'prefer'))
            clock.now += 400
            run = RouteRun()
            run.done = 1
            return run

        monkeypatch.setattr(farmer, 'route_run', route_run)
        assert farmer.particle_sweep(Timer(6000)) == 'camps'
        assert plane and ran[0] == 0 and ran.count(1) == 3
        # Back after 600 s, not twice in that time
        assert ran == [0, 1, 0, 1, 0, 1]

    @pytest.mark.parametrize('order, won, minutes, runs', [
        # Three legs of 200 s, the first is back then, and so on until the time is over
        ('only', 1, 25, 8), ('only', 1, 9, 3), ('only', 0, 25, 3), ('prefer', 1, 25, 3)])
    def test_another_round_in_the_time_that_is_left(self, farmer, monkeypatch, order, won, minutes, runs):
        """12-31: 6 camps for dark, the run ended after 15 of 25 min with the first one back for 3 min"""
        farmer.config.ParticleFarm.AttackFirst = 'only'
        ran, clock = [], SimpleNamespace(now=time.time())
        monkeypatch.setattr(farm, 'time', SimpleNamespace(time=lambda: clock.now, strftime=time.strftime))
        legs = farmer.particle_legs()[:3]
        assert len(legs) == 3
        farmer.config.ParticleFarm.AttackFirst = order
        planned, ours = farmer.particle_camps_ready, {t.key for _, leg in legs for t in leg.targets}
        monkeypatch.setattr(farmer, 'particle_legs', lambda: list(legs))
        monkeypatch.setattr(farmer, 'particle_camps_ready', lambda plane: [t for t in planned(plane) if t.key in ours])
        monkeypatch.setattr(farmer, 'particle_enough', lambda: False)

        def route_run(plan, handler, record=None, deadline=None, enough=None):
            ran.append({target.key for target in plan.legs[0].targets})
            clock.now += 201
            farmer.particle_count.update({'visits': 1, 'won': won})
            run = RouteRun()
            run.done = 1
            return run

        monkeypatch.setattr(farmer, 'route_run', route_run)
        limit = SimpleNamespace(limit=minutes * 60, began=0.)
        limit.start = lambda: setattr(limit, 'began', clock.now)
        limit.started = lambda: bool(limit.began)
        limit.reached = lambda: clock.now - limit.began >= limit.limit
        ended = farmer.particle_sweep(limit)
        again = order == 'only' and bool(won)
        assert (len(ran), ended) == (runs, 'time' if again else 'camps')
        assert farmer.particle_all_gone is again
        assert not again or runs == 3 or ran[3] <= set.union(*ran[:3])


def test_the_lines_of_a_run(camp):
    ui = camp.ui
    ui.particle_started = camp.now - 90.
    with ui.particle_gate(CAMP):
        ui._particle_scan_told, ui._field_begun_at = 'clear in 9.2s', camp.now - 20.
        ui.particle_told(CAMP, 'win', 30.)
    line = camp.lines['ParticleVisitLine']
    assert line.startswith('1. ') and 'attacks first, win, scan clear in 9.2s, fight after 10.0s, 0 strikes' in line
    assert line.endswith('30s, minute 1.5 of the run')
    with ui.particle_gate(CAMP):
        camp.now += 60.
        assert ui.field_turned_look([None]) == 'leave'
        ui.particle_told(CAMP, 'left', 25.)
    assert ', behind, ' in camp.lines['ParticleVisitLine'] and 'no fight, a fight that a turn showed was left: ' \
        'no scan proof' in camp.lines['ParticleVisitLine']
    ui.particle_amounts = {700: 60, 701: 5}
    ui.particle_run_log('time', 10., {700: 10, 701: 5})
    assert camp.lines['ParticleRunLine'] == (
        'time after 10.0 min, 2 visits, 1 won, camps that attack first: 2 visits, 1 fights, 1 won, 0 strikes to start '
        'one, 1 left without a scan proof, particles before 15, after 65, +50, 5.0 a minute')
    ui.particle_run_log('dry', 10., {})
    assert camp.lines['ParticleRunLine'].endswith('particles not read')


def test_it_stops_where_nothing_is_won(camp):
    for ends, dry in ((['none'] * 7, False), (['none'] * 7 + ['win'], False), (['left'] * 5 + ['none'] * 3, True)):
        camp.ui.particle_dry = 0
        for end in ends:
            with camp.ui.particle_gate(CAMP):
                camp.ui.particle_told(CAMP, end, 20.)
        assert camp.ui.is_particle_dry() is dry


def test_the_sweep_stops_then(stub, tmp_path, monkeypatch):  # noqa: F811
    stub.particle_record = RouteRecord(farm.ConfigFile('apc', 'route', folder=str(tmp_path)))
    stub.particle_weights, stub.particle_gain, ran = {703: 1.}, ParticleGain(), []
    monkeypatch.setattr(farm, 'PARTICLE_PLANES', (100000,))
    monkeypatch.setattr(stub, 'particle_enough', lambda: False)

    def route_run(plan, handler, record=None, deadline=None, enough=None):
        run = RouteRun()
        for _ in range(3):
            stub.particle_told(CAMP, 'left', 20.)
            ran.append(enough())
        run.aborted = 'enough' if enough() else ''
        run.done = 1
        return run

    monkeypatch.setattr(stub, 'route_run', route_run)
    assert stub.particle_sweep(Timer(6000)) == 'dry'
    assert ran == [False] * 7 + [True] * 2


def test_a_visit_without_a_fight_is_told(camp, monkeypatch):
    lines = []
    monkeypatch.setattr(farm.logger, 'attr', lambda name, text: lines.append(text))
    ui = camp.ui
    with ui.particle_gate(CAMP):
        ui.particle_told(CAMP, 'none', 21.)
    assert ui.particle_ends == {'calm': 1} and '没有奇波主动打过来' in lines[0]
    assert ParticleFarm.field_turned_look is not farm.FieldCombat.field_turned_look
