"""
The scan from the mount for a camp whose kibo begin the fight is done before they notice her. 12-30 20:39 to 20:53 all
six scans beside such camps were cut by the fight, and a fight that a turn showed was left for want of one.
"""
import math
import time
from types import SimpleNamespace

import pytest

from tasks.kibo import special
from tasks.map.control.control import MapControl
from tasks.map.control.waypoint import KeepOff, Waypoint
from tasks.map.route.planner import RouteStop
from tasks.map.route.record import SKIPPED_RETRY
from tasks.map.world.world import SKIP
from tasks.particle import farm
from tasks.particle.keywords import ParticleCamp
from tasks.particle.plan import ParticleGain
from tests.particle.test_farm import full, stub  # noqa: F401
from tests.particle.test_gate import CAMP, _scan

X, Z = CAMP.position
END = Waypoint(CAMP.position, threshold=3.)
WAY, REST = (CAMP.position, KeepOff(CAMP.position, farm.SCAN_OFF, farm.SCAN_LAND)), (CAMP.position, None)


@pytest.fixture
def walk(monkeypatch):
    """
    Returns:
        callable: (**kw) as _scan(), the task 200 m from the camp on its walk to there, and what it did
    """
    monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'attacks', True)
    monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'wary', True)

    def make(clear=True, sign=False, away=200., order='only', **kw):
        ui, log = _scan(monkeypatch, clear=clear, sign=sign, proof=False, **kw)
        ui.config.ParticleFarm = SimpleNamespace(AttackFirst=order)
        ui.minimap.position = X + away, Z
        ui.particle_walking, ui._special_armed = RouteStop(CAMP.position, CAMP.kind, target=CAMP), True
        ui.nav_mount_allowed = ui.is_in_main = lambda: True
        scan = ui.special_clear_scan

        def here():
            done = scan()
            if ui._special_clear is not None:
                ui._special_clear = time.time(), 100000, ui.minimap.position
            return done

        def goto(self, *waypoints):
            end = waypoints[-1]
            log.append((tuple(end.position), end.keep_off))
            ui.minimap.position = (X + end.keep_off.metres, Z) if end.keep_off else tuple(end.position)
            return ['arrive'] * len(waypoints)

        ui.special_clear_scan = here
        monkeypatch.setattr(MapControl, 'goto', goto)
        # No sign yet
        ui._special_sign_at = -1000.
        return ui, log

    return make


def test_before_they_notice_her(walk):
    """Outside the 10 m of their alarm and the 6 m they walk, and inside of what a scan counts for"""
    assert farm.SCAN_NEAR >= 16 and farm.SCAN_OFF - farm.SCAN_NEAR >= 4 and farm.SCAN_OFF + 4 < farm.CLEAR_METRES
    ui, log = walk()
    assert ui.goto((X + 100., Z), (X + 10., Z), END) == ['arrive'] * 3
    assert log == [WAY, 'scan', REST]
    # It counts at the camp, there is none beside it, and it is the proof for a fight that a turn shows
    ui.particle_scan(CAMP)
    assert log == [WAY, 'scan', REST] and ui._particle_scan_told.startswith('clear from 20 m off')
    with ui.particle_gate(CAMP) as gate:
        assert ui.is_particle_scanned()
        gate.particle_doubt('a name in another colour')
        assert not ui.is_particle_scanned()
    # And with that plate it counts at no other camp
    ui.particle_scan(CAMP)
    assert log[-1] == 'scan' and not ui._particle_scan_off


def test_one_on_each_way(walk):
    ui, log = walk(clear=False)
    ui.goto(END)
    # Stopped on the rest of the way and going on, or none was possible: nothing twice, and one beside the camp then
    ui.minimap.position = X + 60., Z
    ui.goto(END)
    assert log == [WAY, 'scan', REST, REST] and not ui._particle_scan_off
    ui.particle_scan(CAMP)
    assert log[-1] == 'scan' and ui._particle_scan is None


def test_none_while_one_counts(walk):
    ui, log = walk()
    ui.goto(END)
    del log[:]
    ui._particle_scan_tried, ui.minimap.position = None, (X + 19., Z)
    ui.goto(END)
    assert log == [REST]


@pytest.mark.parametrize('change', [
    {'_special_fight_at': math.inf}, {'_special_sign_at': math.inf}, {'is_rare_place': lambda: True}, 'old', 'far'])
def test_it_ends_as_one_beside_the_camp(walk, change):
    ui, log = walk()
    ui.goto(END)
    assert not ui._field_scan_cut
    if change == 'old':
        at, *place = ui._particle_scan
        ui._particle_scan = at - farm.CLEAR_SECONDS - 1, *place
    elif change == 'far':
        ui.minimap.position = X - 11., Z
    else:
        ui.__dict__.update(change)
    ui.special_clear_scan = lambda: False
    ui.field_marker_sign = lambda start: None
    ui.particle_scan(CAMP)
    assert ui._particle_scan is None and not ui._particle_scan_off
    # The fight after it begins with single hits. The next camp has a scan of its own, or none at all
    assert ui._field_scan_cut
    ui.special_seen_since = lambda: 1.
    ui.particle_scan(CAMP)
    assert not ui._field_scan_cut


def test_a_sign_stops_the_way(walk):
    ui, log = walk(clear=False, sign=True)
    # The route reacts to it as to one on the ride (handle_special_marker), then goes on without another scan
    assert ui.goto((X + 100., Z), END) == ['arrive', 'is_special_marker'] and log == [WAY, 'scan']
    ui.goto(END)
    assert log == [WAY, 'scan', REST] and ui._particle_scan is None


@pytest.mark.parametrize('away, steps', [(21., ['scan', REST]), (15., [REST])])
def test_a_start_near_it(walk, away, steps):
    ui, log = walk(away=away)
    ui.goto(END)
    assert log == steps


@pytest.mark.parametrize('kw, change', [
    ({'lang': 'jp'}, {}), ({'on': False}, {}), ({'unproven': 'strict'}, {}), ({'order': 'any'}, {}),
    ({}, {'nav_mount_allowed': lambda: False}), ({}, {'is_rare_place': lambda: True}), ({}, {'particle_walking': None}),
    ({}, {'_special_armed': False}), ({}, 'calm'), ({}, 'elsewhere')])
def test_as_before(walk, monkeypatch, kw, change):
    ui, log = walk(**kw)
    end = END
    if change == 'calm':
        monkeypatch.setattr(ParticleCamp.instances[CAMP.ref], 'attacks', False)
    elif change == 'elsewhere':
        end = Waypoint((X + 60., Z))
    else:
        ui.__dict__.update(change)
    ui.goto(end)
    assert log == [(tuple(end.position), None)]


def test_no_hud_there(walk, monkeypatch):
    monkeypatch.setattr(special, 'ELITE_HUD', .2)
    ui, log = walk()
    ui.is_in_main = ui.ui_additional = lambda: False
    assert ui.goto((X + 100., Z), END) == ['arrive', 'timeout'] and log == [WAY]


@pytest.mark.parametrize('untold, seconds', [('no scan proof', farm.CAMP_RESPAWN), ('', SKIPPED_RETRY)])
def test_a_camp_left_without_a_proof_rests_as_one_that_was_won(stub, monkeypatch, untold, seconds):  # noqa: F811
    stub.particle_gain, stub.particle_record = ParticleGain(), stub_record()
    stop = RouteStop(CAMP.position, CAMP.kind, target=CAMP)

    def fight(target, provoke):
        stub._particle_untold = untold
        return 'left'

    stub.particle_camp_fight = fight
    assert stub.particle_stop(stop) == SKIP
    # As the route does it, and as particle_sweep() sets it right
    stub.particle_record.skipped(CAMP)
    stub.particle_rest()
    assert not stub.particle_record.available(CAMP, now=time.time() + seconds - 30)
    assert stub.particle_record.available(CAMP, now=time.time() + seconds + 30)
    assert stub.particle_ends == {'behind' if untold else 'left': 1}
    # Being stuck later is a failure, whatever the visit before came to
    assert stub.handle_world_stuck(stop) != SKIP


def stub_record():
    return farm.RouteRecord.for_config('apc')


@pytest.mark.parametrize('ended, count, minutes', [
    ('camps', {'visits': 6, 'won': 3}, 15), ('camps', {'visits': 7, 'won': 3}, 60), ('camps', {'visits': 1}, 60),
    ('camps', None, 60), ('dry', {'visits': 8, 'won': 4}, 60), ('failures', {'visits': 4, 'won': 2}, 60)])
def test_when_it_comes_back(stub, monkeypatch, ended, count, minutes):  # noqa: F811
    """Dark has 6 of these camps in all: 12-30 20:55 the run had seen them after 16 min, and rested for 60"""
    assert stub.config.ParticleFarm.AgainMinutes == farm.NEXT_RUN_MINUTES == 60
    monkeypatch.setattr(stub.config.ParticleFarm, 'AgainMinutes', 15, raising=False)
    monkeypatch.setattr(stub, 'is_particle_calm_only', lambda: False)

    def sweep(deadline):
        stub.particle_count = count
        return ended

    stub.particle_sweep = sweep
    stub.reads = [(full(100), {}), (full(100), {})]
    stub.run()
    assert stub.delays == [{'minute': minutes, 'server_update': True}]
