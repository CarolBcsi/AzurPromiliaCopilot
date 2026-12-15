"""Reproduce the two misses at the south edge and the short west-to-east approach."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.collectibles import WorldCollectibles
from tasks.explore.minigames import runner, totem_entry, totem_flight as flight
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import Teleport
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


def _session(monkeypatch, bad=None):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    spec = minigame_spec(10222)
    node = Teleport.instances[1000004]
    ui.minimap = SimpleNamespace(plane=100000, position=node.landing, observer=None)
    ui.nav_walk = lambda *a: load_walk(100000)
    ui.nav_fly_has_stamina = False
    ui.nav_flying = ui.nav_riding = False
    ui.nav_fly_refused = None
    ui.nav_height, ui.nav_height_at = node.landing_height, node.landing
    ui._nav_fly_plane_confirmed = {100000}
    ui.nav_fly_plane_allowed = lambda plane=None: True
    ui.collectible_flight_enabled = lambda _: True
    ui.nav_gate_at = lambda *a: None
    ui.nav_gates_closed = lambda _: []
    ui.device = Mock()
    ui.is_in_main = lambda: True
    ui.is_flying = lambda: bad == 'flying' and ui.phase == 1
    ui.is_mounted = lambda: bad == 'mounted' and ui.phase == 1
    ui.is_auto_fighting = ui.is_combo = ui._mg_is_challenge_hud = lambda: False
    ui.is_field_combat = lambda: bad == 'combat' and ui.phase == 2
    ui.appear = lambda *a, **k: bad == 'popup' and ui.phase == 1
    ui.field_special_kibo = lambda: ('special',) if bad == 'special' and ui.phase == 1 else None
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.phase == 2 else []
    ui.phase = 0
    ui.world_interrupts = lambda: [(ui.is_field_combat, None)]
    target = totem_entry.totem_route_target(ui, spec.to_route_target())
    assert target.position == pytest.approx((647.989, -257.218))
    stop = RouteStop(target.position, 'minigame', target=target)
    monkeypatch.setattr(flight, 'select_targets', lambda *a, **kw: [SimpleNamespace(position=(608.7, -234.4))])

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(2):
            ui.index = i
            ui.device.image = np.full((720, 1280, 3), 50 if bad == 'stale' and ui.phase == 1 else 50 + 10*i, np.uint8)
            yield

    def update(image, rotation):
        here = ui.minimap.position
        if ui.phase == 1 and bad == 'drift' and ui.index == 1:
            here = here[0] + .6, here[1]
        return SimpleNamespace(position=here, plane=100000,
                               local=bad != 'global' or ui.phase != 1,
                               similarity=.72 if bad == 'weak' and ui.phase == 1 else .96, inlier=.70)

    ui.loop = frames
    ui.minimap.update = update
    return ui, spec, stop


def test_10222_western_field_and_eastward_drift_fit_the_ground(monkeypatch):
    ui, spec, _ = _session(monkeypatch)
    mesh = ui.nav_walk().mesh
    # 12:29:42 and 12:30:16: the upper layer is absent under both southeast landings.
    for here in ((650.83, -260.04), (650.1, -260.03)):
        assert flight._upper_floor(mesh, here, 255.759) is None
        assert flight._floor(mesh, here) == pytest.approx(213.4, abs=.05)
    assert flight._deck_height(ui, mesh) == pytest.approx(255.759, abs=.02)
    assert flight._floor(mesh, flight.WEST) == pytest.approx(208.417, abs=.02)
    for dx, dz in ((.75, -2.21), (.75, -2.43), (2.84, -2.82), (2.11, -2.81), (-.77, 2.07)):
        p = flight.WEST[0]+dx, flight.WEST[1]+dz
        assert abs(flight._floor(mesh, p) - 208.417) < 1.
        assert flight._eastward(ui, ui.nav_walk(), p, 255.759)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    for x in np.arange(-.5, 4.1, .25):
        for z in np.arange(-1., 1.1, .25):
            p = flight.DECK[0]+x, flight.DECK[1]+z
            assert flight._upper_floor(mesh, p, base[2]) == pytest.approx(255.759, abs=.02)
            assert mesh.route(p, base[:2], heights=(255.759, base[2])).points == [base[:2]]


@pytest.mark.parametrize('bad', [
    None, 'slide', 'stricter', 'short', 'timeout', 'global', 'weak', 'stale', 'drift', 'mounted', 'flying',
    'popup', 'special', 'locked', 'blocked', 'off_field', 'field_height', 'combat', 'wild', 'lower',
    'unknown_height', 'nan', 'ledge', 'no_fly', 'interrupted', 'grid_via', 'plain_target',
])
def test_10222_recheck_both_landings_without_a_fallback_walk(monkeypatch, bad):
    ui, spec, stop = _session(monkeypatch, bad)
    # 10:53 wave 7b: a route run arrives with a grid plan, or with the plain challenge target.
    via = [(500., -200.)] if bad == 'grid_via' else []
    if bad == 'plain_target':
        stop.target = spec.to_route_target()
        stop.position = stop.target.position
    if bad == 'stricter':
        ui.DASH_REMAIN, ui.FLY_DASH_REMAIN = 21., 90.
    original = ui.FLY_DASH_REMAIN, ui.DASH_REMAIN
    points = []

    def walk(self, path, destination, **kwargs):
        assert not path and destination.position == flight.WEST and destination.kind == 'via'
        assert self.FLY_DASH_REMAIN == max(64., original[0]) and self.DASH_REMAIN == max(15., original[1])
        assert kwargs['height'] == pytest.approx(208.417, abs=.02) and kwargs['threshold'] == 2.
        points.append(destination.position)
        ui.phase = 1
        here = (602.84, -262.82) if bad == 'slide' else flight.WEST
        if bad == 'off_field':
            here = (606., -262.1)
        if bad == 'locked':
            ui.nav_gate_at = lambda plane, p: p == flight.DECK
        if bad == 'blocked':
            ui.nav_flight_clear_of_gates = lambda *a: False
        if bad == 'short':
            ui.nav_fly_has_stamina = True
        ui.minimap.position = ui.nav_height_at = here
        ui.nav_height = 191. if bad == 'field_height' else 208.417
        return 'timeout' if bad == 'timeout' else 'arrive'

    def fly(waypoint, *, end):
        assert end and waypoint.precise and waypoint.position == flight.AIM
        assert waypoint.expected_end == [ui.is_field_combat]
        assert waypoint.height == pytest.approx(255.759, abs=.02)
        assert ui.FLY_DASH_REMAIN == max(64., original[0])
        assert math.dist(ui.minimap.position, waypoint.position) > 40.
        points.append(waypoint.position)
        if bad == 'interrupted':
            raise RuntimeError('interrupted')
        ui.phase = 2
        here = (649.36, -258.65) if bad != 'ledge' else (650.1, -260.03)
        ui.minimap.position = ui.nav_height_at = here
        ui.nav_height = {'lower': 213.189, 'unknown_height': None, 'nan': float('nan')}.get(bad, 255.759)
        return ['no_fly'] if bad == 'no_fly' else ['arrive']

    ui._goto_fly = fly
    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    if bad == 'interrupted':
        with pytest.raises(RuntimeError, match='interrupted'):
            ui.route_walk(via, stop)
    else:
        ok = (None, 'slide', 'stricter', 'grid_via', 'plain_target')
        expected = 'arrive' if bad in ok else 'timeout' if bad == 'timeout' else 'stuck'
        assert ui.route_walk(via, stop) == expected
    second = bad in (None, 'slide', 'stricter', 'combat', 'wild', 'lower', 'unknown_height', 'nan', 'ledge',
                     'no_fly', 'interrupted', 'grid_via', 'plain_target')
    assert points == ([flight.WEST, flight.AIM] if second else [flight.WEST])
    assert (ui.FLY_DASH_REMAIN, ui.DASH_REMAIN) == original
    assert ('FLY_DASH_REMAIN' in vars(ui)) == ('DASH_REMAIN' in vars(ui)) == (bad == 'stricter')
    assert stop.target.key == spec.to_route_target().key
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    'threshold', 'height', 'other', 'stale', 'jp', 'glider', 'unknown', 'gate',
    'roof', 'hazard', 'blocked', 'mesh', 'unconfirmed', 'lip', 'disabled', 'water', 'near', 'wrong_plane',
])
def test_unverified_flight_preserves_normal_navigation(monkeypatch, bad):
    ui, spec, stop = _session(monkeypatch)
    if bad == 'other':
        stop.target = minigame_spec(10223).to_route_target()
    if bad == 'stale':
        stop.target = replace(stop.target, height=213.4)
    if bad == 'original':
        stop.target = spec.to_route_target()
        stop.position = stop.target.position
    if bad == 'jp':
        monkeypatch.setattr(flight, 'game_lang', lambda: 'jp')
    if bad in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'glider' else None
    if bad == 'gate':
        ui.nav_gate_at = lambda plane, p: p == flight.WEST
    if bad == 'roof':
        ui._nav_target_has_roof = lambda plane, p, **kw: p == flight.DECK
    if bad == 'hazard':
        monkeypatch.setattr(flight, 'select_targets', lambda *a, **kw: [SimpleNamespace(position=flight.WEST)])
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != flight.WEST
    if bad == 'mesh':
        ui.nav_walk = lambda *a: None
    if bad == 'unconfirmed':
        ui._nav_fly_plane_confirmed = set()
    if bad == 'lip':
        ui._last_fly_lip_target = (flight.WEST, 208.417)
    if bad == 'disabled':
        ui.collectible_flight_enabled = lambda _: False
    if bad == 'water':
        ui.nav_height = 101.461
    if bad == 'near':
        ui.minimap.position = stop.position
    if bad == 'wrong_plane':
        ui.minimap.plane = 101000
    via = [flight.WEST] if bad == 'via' else []
    kw = {'threshold': 2.} if bad == 'threshold' else {'height': 255.} if bad == 'height' else {}
    ui._goto_fly = Mock()
    walk = Mock(return_value='normal')
    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    assert ui.route_walk(via, stop, **kw) == 'normal'
    assert walk.call_args.args == (via, stop)
    ui._goto_fly.assert_not_called()
