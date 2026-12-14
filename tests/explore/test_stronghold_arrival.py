"""Reproduce the two direct T29 valley flights and the overshot on-foot correction."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from tasks.explore.collectibles import WorldCollectibles
from tasks.explore.minigames import runner, stronghold, stronghold_arrival as arrival, stronghold_edge
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import Teleport
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


def _session(monkeypatch, pid):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    spec = minigame_spec(pid)
    target = stronghold.stronghold_route_target(spec.to_route_target())
    tp = Teleport.find(1000003)
    ui.minimap = SimpleNamespace(plane=100000, position=tp.landing, observer=None)
    ui.nav_walk = lambda *a: load_walk(100000)
    ui.nav_fly_has_stamina = False
    ui.nav_flying = ui.nav_riding = False
    ui.nav_fly_refused = None
    ui.nav_height, ui.nav_height_at = tp.landing_height, tp.landing
    ui.nav_fly_plane_allowed = lambda plane=None: True
    ui.collectible_flight_enabled = lambda _: True
    ui.nav_gate_at = lambda *a: None
    ui.nav_gates_closed = lambda _: []
    ui._nav_count = Mock()
    ui.world_teleports = lambda _: [tp]
    ui.world_open_sky_teleports = lambda *a: [tp]
    ui.teleport = Mock(side_effect=AssertionError('The replay starts at the activated landing'))
    ui.world_interrupts = ui.world_hud_interrupts = lambda: []
    ui._is_low_ceiling_pocket = lambda _: False
    monkeypatch.setattr(arrival, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(runner, 'game_lang', lambda: 'cn')
    return ui, spec, tp, RouteStop(target.position, 'minigame', target=target)


def _ridge_views(ui, monkeypatch, bad=None):
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(arrival, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    ui.device = SimpleNamespace(click=Mock())
    ui.field_fight = ui._mg_move_to = Mock(side_effect=AssertionError)
    ui.is_in_main = lambda: bad != 'other_hud'
    ui.is_world_dead = lambda: bad == 'dead'
    ui.is_mounted = lambda: bad == 'mounted'
    ui.is_flying = lambda: bad == 'flying'
    ui.is_hp_bar = lambda: bad != 'no_hp'
    ui.hp_ratio = lambda: .1 if bad == 'low' else 1.
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.index else []
    ui.field_special_kibo = lambda: 'shiny' if bad == 'rare' and ui.index else None
    ui.appear = lambda b: (bad == 'reward' and b == GET_REWARD) or (bad == 'popup' and b == POPUP_CONFIRM)
    ui.nav_height, ui.nav_height_at = 159.19, (-491.94, 130.02)
    if bad == 'boss':
        monkeypatch.setattr(stronghold_edge, 'boss_hp_ratio', lambda image: .9)
    if bad == 'close':
        monkeypatch.setattr(stronghold_edge, '_close_plate', lambda image: True)

    def frames(**kw):
        assert not kw['skip_first']
        for ui.index in range(1 if bad == 'single' else 2):
            clock.now += 2.45 if bad == 'late' else .5
            image = np.zeros((720, 1280, 3), np.uint8)
            if ui.index and bad != 'frozen':
                image[250:320, 420:560] = 90
            ui.device.image = image
            yield

    def update(image, rotation):
        assert image is ui.device.image and not rotation
        point = (-491.90, 130.) if ui.index else (-491.94, 130.02)
        if ui.index:
            if bad == 'drift':
                point = (-491., 130.)
            elif bad == 'west':
                point = (-492.11, 125.95)
            elif bad == 'outside':
                point = (-487.29, 130.)
            elif bad == 'cliff':
                point = (-498.38, 127.35)
            elif bad == 'height':
                ui.nav_height = 139.44
            elif bad == 'wall':
                ui.nav_flight_clear_of_gates = lambda *a: False
            elif bad == 'gate':
                ui.nav_gate_at = lambda *a: True
            elif bad == 'changed':
                ui.device.image = image.copy()
        ui.minimap.position = point
        return SimpleNamespace(position=point, plane=101000 if bad == 'plane' else 100000,
                               local=bad != 'global', similarity=.95, inlier=.35 if bad == 'weak' else .68)

    ui.loop = frames
    ui.minimap.update = update


@pytest.mark.parametrize('bad', [
    None, 'late', 'single', 'frozen', 'drift', 'west', 'outside', 'cliff', 'global', 'weak', 'plane',
    'wall', 'gate', 'height', 'changed', 'boss', 'rare', 'wild', 'close', 'reward', 'popup', 'other_hud',
    'mounted', 'flying', 'low', 'no_hp', 'dead',
])
def test_11021_measured_landing_still_requires_two_clear_local_views(monkeypatch, bad):
    ui, _, _, stop = _session(monkeypatch, 11021)
    _ridge_views(ui, monkeypatch, bad)
    walker = Mock(return_value='arrive')
    assert arrival.ridge_nest_landing(ui, stop, 159.19, walker) == ('stuck' if bad else 'arrive')
    walker.assert_called_once_with([], stop, threshold=3., height=159.19)
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('failure', ['stuck', 'timeout', 'combat', 'lost'])
def test_11021_failed_route_is_never_reclassified_by_a_landing(monkeypatch, failure):
    ui, _, _, stop = _session(monkeypatch, 11021)
    ui.loop = Mock(side_effect=AssertionError)
    walker = Mock(return_value=failure)
    assert arrival.ridge_nest_landing(ui, stop, 159.19, walker) == failure
    ui.loop.assert_not_called()


@pytest.mark.parametrize('pid,eta,air', [(11017, 47, 353.), (11021, 33, 216.)])
def test_direct_route_start_has_no_via_and_final_waypoint_uses_the_checked_height(monkeypatch, pid, eta, air):
    ui, spec, tp, stop = _session(monkeypatch, pid)
    distance = math.dist(tp.landing, stop.position)
    assert distance == pytest.approx(air, abs=.5)
    # Match the observed grid ETA at 06:05:42 and 06:07:18. A fly
    # fallback has exactly one point, removed by route_start.
    ui.nav_fly_speed = distance / (eta - ui.FLY_TAKEOFF_OVERHEAD_S)
    selected, via = ui.route_start(tp, stop)
    assert selected == tp and via == []
    ui.teleport.assert_not_called()
    mesh = ui.nav_walk(100000).mesh
    expected = _floor(mesh, stop.position)
    assert expected == pytest.approx(116.645 if pid == 11017 else 159.185, abs=.01)
    assert ui.world_walk_floor_height(100000, stop.position, stop.target.height) == stop.target.height
    if pid == 11021:
        assert stop.target.height - expected == pytest.approx(13.47, abs=.01)
        assert _floor(mesh, (-485.2, 140.5)) == pytest.approx(139.44, abs=.1)
    else:
        assert expected == stop.target.height and stop.position != spec.pos[:2]
    original = ui.FLY_DASH_REMAIN, ui.DASH_REMAIN

    def goto(*waypoints):
        point, = waypoints
        assert point.precise and point.position == stop.position
        assert point.threshold == (3. if pid == 11021 else 2.)
        assert point.height == pytest.approx(expected)
        assert ui.FLY_DASH_REMAIN == max(80., original[0])
        assert ui.DASH_REMAIN == max(15., original[1])
        if pid == 11017:
            # At 10.77m past the nest the old remaining-distance rule
            # allowed two dashes, one frame apart. Neither is eligible now.
            assert not ui._nav_dash_due(point, (-743.03, 1.11), True, False, 2.)
        else:
            _ridge_views(ui, monkeypatch)
        return ['arrive']

    ui.goto = Mock(side_effect=goto)
    assert ui.route_walk(via, stop) == 'arrive'
    ui.goto.assert_called_once()
    assert (ui.FLY_DASH_REMAIN, ui.DASH_REMAIN) == original
    assert 'DASH_REMAIN' not in vars(ui) and 'FLY_DASH_REMAIN' not in vars(ui)
    assert stop.target.key == spec.to_route_target().key
    if pid == 11017:
        assert ui._nav_dash_due(ui.goto.call_args.args[0], (-743.03, 1.11), True, False, 2.)


@pytest.mark.parametrize('pid', [11017, 11021])
@pytest.mark.parametrize('case', [
    'other', 'jp', 'glider', 'unknown', 'gate', 'wall', 'roof', 'near', 'lip', 'wrong_target', 'mismatch',
    'missing_mesh', 'via', 'threshold', 'height', 'stricter', 'error', 'normal',
])
def test_only_measured_direct_stops_temporarily_change_dash_limits(monkeypatch, pid, case):
    ui, spec, _, stop = _session(monkeypatch, pid)
    target = stop.target
    if case == 'other':
        target = minigame_spec(11018).to_route_target()
    if case == 'wrong_target':
        target = replace(target, height=target.height + 5.)
    if case == 'jp':
        monkeypatch.setattr(arrival, 'game_lang', lambda: 'jp')
        monkeypatch.setattr(runner, 'game_lang', lambda: 'jp')
    if case in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if case == 'glider' else None
    if case == 'gate':
        ui.nav_gate_at = lambda plane, p: p == spec.pos[:2]
    if case == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if case == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    if case == 'near':
        ui.minimap.position = target.position
    if case == 'lip':
        ui._last_fly_lip_target = (target.position, target.height)
    if case == 'missing_mesh':
        ui.nav_walk = lambda _: None
    if case == 'stricter':
        ui.DASH_REMAIN = 19.
        ui.FLY_DASH_REMAIN = 92.
    stop = RouteStop((0., 0.) if case == 'mismatch' else target.position, 'minigame', target=target)
    via = [(-396., -30.)] if case == 'via' else []
    kw = {'threshold': 1.} if case == 'threshold' else {'height': 113.} if case == 'height' else {}
    values = ui.FLY_DASH_REMAIN, ui.DASH_REMAIN
    armed = case in ('stricter', 'error', 'normal')

    def walk(self, path, destination, **kwargs):
        assert path == via and destination == stop
        assert kwargs.get('threshold') == (3. if armed and pid == 11021 else kw.get('threshold'))
        if armed:
            assert self.FLY_DASH_REMAIN == max(values[0], 80.) and self.DASH_REMAIN == max(values[1], 15.)
            assert kwargs['height'] == pytest.approx(_floor(load_walk(100000).mesh, stop.position))
        else:
            assert (self.FLY_DASH_REMAIN, self.DASH_REMAIN) == values
            assert kwargs.get('height') == kw.get('height')
        if case == 'error':
            raise RuntimeError('interrupted')
        return 'timeout'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    if case == 'error':
        with pytest.raises(RuntimeError, match='interrupted'):
            ui.route_walk(via, stop, **kw)
    else:
        assert ui.route_walk(via, stop, **kw) == 'timeout'
    assert (ui.FLY_DASH_REMAIN, ui.DASH_REMAIN) == values
    assert ('DASH_REMAIN' in vars(ui)) == ('FLY_DASH_REMAIN' in vars(ui)) == (case == 'stricter')


@pytest.mark.parametrize('bad', ['height', 'rim', 'guard', 'ridge', 'nan'])
def test_11021_never_lower_an_uncertain_pad_or_an_unclear_flight(monkeypatch, bad):
    ui, spec, _, stop = _session(monkeypatch, 11021)
    guard = spec.object_world_pos(spec.objects_by_tag('monster')[0])

    def floor(mesh, point):
        if bad == 'nan' and point == guard[:2]:
            return math.nan
        if bad == 'height' and point == stop.position:
            return 139.44
        if bad == 'rim' and math.dist(stop.position, point) > 2.95 and point != guard[:2]:
            return None
        if bad == 'guard' and point == guard[:2]:
            return 139.44
        return _floor(mesh, point)

    monkeypatch.setattr(arrival, '_floor', floor)
    if bad == 'ridge':
        monkeypatch.setattr(arrival, '_clear_flight', lambda *a: False)
    assert arrival.arrival_height(ui, stop) is None


def _fris_start(monkeypatch, pid):
    ui, spec, _, stop = _session(monkeypatch, pid)
    tp = Teleport.find(1010005 if pid == 20322 else 1010010)
    ui.minimap.plane, ui.minimap.position = 101000, tp.landing
    ui.nav_height, ui.nav_height_at = tp.landing_height, tp.landing
    ui.nav_walk = lambda *a: load_walk(101000)
    ui.world_teleports = lambda _: [tp]
    del ui.world_open_sky_teleports, ui.nav_gate_at, ui.nav_gates_closed
    ui.nav_story = lambda _: None
    ui.nav_fly_speed = 8.
    return ui, spec, tp, stop


@pytest.mark.parametrize('pid,via_count', [(20091, 13), (20094, 0), (20322, 0)])
def test_fris_approach_brakes_on_the_real_route_without_replacing_links_or_height(monkeypatch, pid, via_count):
    ui, spec, tp, stop = _fris_start(monkeypatch, pid)
    chosen, via = ui.route_start(tp, stop)
    assert chosen == tp and len(via) == via_count
    height = stop.target.height
    assert ui.nav_flight_clear_of_gates(101000, tp.landing, stop.position)
    assert not ui._nav_target_has_roof(101000, stop.position, height=height, start=tp.landing)
    assert arrival.brake_fris(ui, stop, via)
    if pid == 20091:
        assert [p.kind for p in via if hasattr(p, 'kind')] == ['drop', 'drop']
        assert ui.nav_walk().length(tp.landing, [*via, stop.position]) == pytest.approx(47.53, abs=.05)
        ui.nav_fly_speed = 4.2
        assert not arrival.brake_fris(ui, stop, [])
        assert arrival.brake_fris(ui, stop, via)
    if pid == 20094:
        # 05:10:17 overshot the shelf and reached only the water surface.
        mesh = ui.nav_walk().mesh
        assert _floor(mesh, (676.98, 1329.07)) is None
        assert _floor(mesh, stop.position) == pytest.approx(268.351, abs=.01)
        assert height == 274.45
    original = list(via)

    def walk(self, path, destination, **kwargs):
        assert path is via and path == original and destination is stop
        assert not kwargs and destination.target.height == height
        assert self.FLY_DASH_REMAIN >= 80. and self.DASH_REMAIN >= 15.
        return 'stuck'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    assert ui.route_walk(via, stop) == 'stuck'
    assert stop.target.key == spec.to_route_target().key
    assert 'DASH_REMAIN' not in vars(ui) and 'FLY_DASH_REMAIN' not in vars(ui)
    ui.teleport.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'mismatch', 'jp', 'glider', 'unknown', 'gate', 'wall', 'roof', 'near', 'lip', 'disabled',
    'missing_mesh', 'lower', 'plane', 'slow', 'threshold', 'height', 'iterator', 'stricter', 'error',
])
def test_fris_brake_is_local_and_never_arms_a_new_flight(monkeypatch, bad):
    ui, spec, tp, stop = _fris_start(monkeypatch, 20093 if bad == 'other' else 20322)
    if bad == 'stale':
        stop.target = replace(stop.target, height=236.1)
    if bad == 'mismatch':
        stop.position = spec.pos[:2]
    if bad == 'jp':
        monkeypatch.setattr(arrival, 'game_lang', lambda: 'jp')
    if bad in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'glider' else None
    if bad == 'gate':
        ui.nav_gate_at = lambda plane, p: p == spec.pos[:2]
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *args: False
    if bad == 'roof':
        ui._nav_target_has_roof = lambda *args, **kw: True
    if bad == 'near':
        ui.minimap.position = stop.position
    if bad == 'lip':
        ui._last_fly_lip_target = (stop.position, stop.target.height)
    if bad == 'disabled':
        ui.collectible_flight_enabled = lambda _: False
    if bad == 'missing_mesh':
        ui.nav_walk = lambda *args: None
    if bad == 'lower':
        monkeypatch.setattr(arrival, '_floor', lambda *args: 215.)
    if bad == 'plane':
        ui.minimap.plane = 100000
    if bad == 'slow':
        ui.nav_fly_speed = 4.2
    if bad == 'stricter':
        ui.DASH_REMAIN = 19.
        ui.FLY_DASH_REMAIN = 92.
    values = ui.FLY_DASH_REMAIN, ui.DASH_REMAIN
    via = iter([tp.landing]) if bad == 'iterator' else []
    kwargs = {'threshold': 1.} if bad == 'threshold' else {'height': 113.} if bad == 'height' else {}

    def walk(self, path, destination, **kw):
        assert path is via and destination is stop
        if bad == 'iterator':
            assert list(path) == [tp.landing]
        if bad == 'error':
            assert self.FLY_DASH_REMAIN == 80.
            raise RuntimeError('interrupted')
        assert (self.FLY_DASH_REMAIN, self.DASH_REMAIN) == values
        assert kw.get('threshold') == kwargs.get('threshold') and kw.get('height') == kwargs.get('height')
        return 'timeout'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    if bad == 'error':
        with pytest.raises(RuntimeError, match='interrupted'):
            ui.route_walk(via, stop, **kwargs)
    else:
        assert ui.route_walk(via, stop, **kwargs) == 'timeout'
    assert (ui.FLY_DASH_REMAIN, ui.DASH_REMAIN) == values
    assert ('DASH_REMAIN' in vars(ui)) == ('FLY_DASH_REMAIN' in vars(ui)) == (bad == 'stricter')
