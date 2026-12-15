"""Reproduce the two out-of-range PL20398/20399 arrivals on the Fris mesh."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from tasks.explore.minigames import cage_entrance, cage_fris as fris, cage_north, cage_pursuit
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu import _flank_clearance
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk
from tasks.map.world.world import World

RETURN = (908.2, 1083.34)


def _session(monkeypatch, pid):
    spec = minigame_spec(pid)
    ui = WorldMinigames.__new__(WorldMinigames)
    walk = load_walk(spec.plane)
    ui.minimap = SimpleNamespace(plane=101000, position=RETURN if pid == 20398 else fris.ALTAR)
    ui._has_nav_context = lambda: True
    ui.nav_flying, ui.nav_fly_has_stamina = False, False
    ui._fly_plane_confirmed_set = lambda: {101000}
    ui._last_fly_lip_target = None
    ui.nav_walk = lambda plane: walk
    ui.nav_height_here = lambda p: fris._floor(walk.mesh, p)
    ui.nav_fly_allowed = ui.collectible_flight_enabled = lambda _: True
    ui.nav_gates_closed = lambda _: []
    ui._should_fly_shortcut = Mock(return_value=True)
    ui.is_field_locked_on = ui.is_mounted = lambda: False
    ui._mg_dismount = Mock()
    ui.field_fight = Mock(side_effect=AssertionError)
    ui.DASH_REMAIN, ui.FLY_DASH_REMAIN = 4., 25.
    monkeypatch.setattr(fris, '_stable_position', lambda ui, _: ui.minimap.position)
    target = cage_entrance.entrance_target(ui, spec.to_route_target())
    assert target.position == (cage_north.PAD if pid == 20398 else cage_entrance.PAD)
    stop = RouteStop(target.position, 'minigame', target=target)
    return ui, spec, stop


def _checked(ui, spec, point):
    guard, trigger = (spec.object_world_pos(spec.objects_by_tag(t)[0]) for t in ('group01', 'trigger02'))
    fix = SimpleNamespace(position=point, local=True, plane=101000, similarity=.96, inlier=.65, camera=35.)
    return cage_pursuit._guard_view(ui, spec, ui.nav_walk(101000), fix, trigger, guard, spec.pos)


@pytest.mark.parametrize('pid', [20398, 20399])
def test_004808_precision_target_is_rechecked_for_flight_before_ground_mount(monkeypatch, pid):
    """Run the actual World.route_walk and MapControl.goto up to the device boundary."""
    ui, _, stop = _session(monkeypatch, pid)
    start = (676.77, 1096.59)
    ui.minimap.position = start
    walk = ui.nav_walk(101000)
    ui.nav_walk = lambda plane=101000: walk
    ui.nav_fly_allowed = lambda *a: True
    ui._nav_effective_fly_speed = lambda: 10.5
    ui._nav_effective_ground_speed = lambda: 5.
    ui._should_fly_shortcut = Mock(wraps=World._should_fly_shortcut.__get__(ui))
    ui.world_interrupts = ui.world_hud_interrupts = lambda: []
    ui.world_pocket_corridor = lambda *a: None
    ui.nav_learn = ui._nav_count = ui.nav_height_set = Mock()
    ui.nav_follower_away = ui.nav_riding = False
    ui._goto_around = ui.mount_set = Mock(side_effect=AssertionError('unexpected ground route'))
    ui.joystick = MagicMock()
    ui.device = Mock()
    point = fris.WEST if pid == 20399 else fris.BANK
    visits = []

    def fly(wp, end):
        assert end and wp.position == point and wp.threshold == 1.5
        assert wp.height == pytest.approx(225.807 if pid == 20399 else 177.27, abs=.15)
        assert ui.minimap.position == start
        assert ui._should_fly_shortcut.call_args.args == (start, point, [start, point, point])
        assert ui.FLY_DASH_REMAIN >= 80. and ui.DASH_REMAIN >= 15.
        visits.append(wp.position)
        ui.minimap.position = point
        return ['arrive']

    def follow(via, current, **kw):
        if pid == 20398 and current is stop:
            assert visits == [fris.BANK] and not via and kw == {'threshold': 2.}
            visits.append(current.position)
            return 'arrive'
        return World.route_walk(ui, via, current, **kw)

    ui._goto_fly = fly
    assert fris.approach_fris(ui, stop, follow) == 'arrive'
    assert visits == ([fris.WEST] if pid == 20399 else [fris.BANK, cage_north.PAD])
    ui.mount_set.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', ['drift', 'lost', 'locked', 'gate', 'stamina', 'wall', 'mounted'])
def test_004808_reject_a_changed_departure_before_route_walk(monkeypatch, bad):
    ui, _, _ = _session(monkeypatch, 20399)
    if bad == 'drift':
        ui.minimap.position = (676.1, 1096.59)
    if bad == 'lost':
        ui.minimap.position = None
    if bad == 'locked':
        ui.is_field_locked_on = lambda: True
    if bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'mounted':
        ui.is_mounted = lambda: True
    follow = Mock()
    assert fris._precision_leg(ui, follow, fris.ALTAR, RouteStop(fris.BANK, 'via')) == 'stuck'
    follow.assert_not_called()


def test_20399_terminal_approach_keeps_the_trigger_and_group_inside_the_existing_radii(monkeypatch):
    ui, spec, stop = _session(monkeypatch, 20399)
    assert not _checked(ui, spec, (907.35, 1084.2))
    assert not _checked(ui, spec, RETURN)
    assert math.dist((894.9, 1074.9), (895., 1071.1)) < 4.
    assert _flank_clearance(fris.ALTAR, fris.WEST, [(895., 1071.1)]) > 11.
    for i in range(24):
        a = i * math.tau/24
        edge = fris.WEST[0]+1.65*math.sin(a), fris.WEST[1]+1.65*math.cos(a)
        assert _checked(ui, spec, edge)

    def follow(via, arrival, threshold):
        assert via == [fris.ALTAR] and arrival.position == arrival.target.position == fris.WEST
        assert threshold == 1.5 and arrival.target.key == stop.target.key
        assert ui.DASH_REMAIN >= 15. and ui.FLY_DASH_REMAIN >= 80.
        ui.minimap.position = fris.WEST
        return 'arrive'

    assert fris.approach_fris(ui, stop, follow) == 'arrive'
    assert (ui.DASH_REMAIN, ui.FLY_DASH_REMAIN) == (4., 25.)
    assert stop.position == cage_entrance.PAD
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'wrong_origin', 'jp', 'glider', 'other_plane', 'via', 'target', 'stale', 'locked',
    'wall', 'profile', 'timeout', 'overshoot', 'blocked_after', 'lost_after', 'exception',
])
def test_20398_flight_checks_both_departures_without_moving_the_north_contact(monkeypatch, bad):
    ui, spec, stop = _session(monkeypatch, 20398)
    assert not _checked(ui, spec, (1102.16, 1384.23))
    assert _checked(ui, spec, cage_north.STAND)
    nearest = [(1094.8, 1369.9), (1087.1, 1349.4)]
    assert _flank_clearance(RETURN, stop.position, nearest) < 2.
    assert _flank_clearance(RETURN, fris.BANK, nearest) > 25.
    assert _flank_clearance(fris.BANK, stop.position, nearest) > 13.
    if bad == 'wrong_origin':
        ui.minimap.position = (1076., 1169.)
    if bad == 'jp':
        monkeypatch.setattr(fris, 'game_lang', lambda: 'jp')
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    if bad == 'other_plane':
        ui.minimap.plane = 100000
    if bad == 'via':
        ui._last_fly_lip_target = ((911., 1084.), 227.)
    if bad == 'target':
        stop.target = replace(stop.target, height=171.)
    if bad == 'stale':
        monkeypatch.setattr(fris, '_stable_position', lambda *args: None)
    if bad == 'locked':
        ui.is_field_locked_on = lambda: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != fris.BANK
    if bad == 'profile':
        ui.nav_flight_profile = lambda *a, **k: (None, None, None)
    visited = []

    def follow(via, current, threshold, height=None):
        assert ui.DASH_REMAIN >= 15. and ui.FLY_DASH_REMAIN >= 80.
        visited.append(current.position)
        if current.kind == 'via':
            assert via == [RETURN]
            assert current.position == fris.BANK and height == pytest.approx(177.27, abs=.05)
            assert threshold == 1.5
            ui.minimap.position = fris.BANK
            if bad == 'timeout':
                return 'timeout'
            if bad == 'overshoot':
                ui.minimap.position = (1071., 1385.4)
            if bad == 'blocked_after':
                ui.nav_flight_clear_of_gates = lambda *a: False
            if bad == 'lost_after':
                ui.is_field_locked_on = lambda: True
            if bad == 'exception':
                raise ValueError('interrupted')
        else:
            assert not via and current is stop and threshold == 2. and current.position == cage_north.PAD
            ui.minimap.position = current.position
        return 'arrive'

    if bad == 'exception':
        with pytest.raises(ValueError):
            fris.approach_fris(ui, stop, follow)
    else:
        outcome = fris.approach_fris(ui, stop, follow)
        # 12:03:06: an unchecked departure hands the leg to the ordinary route instead of failing in place.
        if bad in ('wrong_origin', 'jp', 'glider', 'other_plane', 'via', 'target', 'stale', 'locked'):
            assert outcome is None and not visited
        elif bad in ('wall', 'profile'):
            assert outcome == 'stuck' and not visited
        elif bad:
            assert outcome == ('timeout' if bad == 'timeout' else 'stuck')
            assert visited == [fris.BANK]
        else:
            assert outcome == 'arrive' and visited == [fris.BANK, cage_north.PAD]
            ui._mg_dismount.assert_called_once()
    assert (ui.DASH_REMAIN, ui.FLY_DASH_REMAIN) == (4., 25.)
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', ['hazard', 'blocked', 'cold', 'old_route', 'east', 'stale', 'overshoot'])
def test_20399_never_substitutes_an_unsafe_or_unknown_approach(monkeypatch, bad):
    ui, _, stop = _session(monkeypatch, 20399)
    if bad == 'hazard':
        monkeypatch.setattr(fris, 'select_targets', lambda *a, **k: [Mock(position=(896., 1081.8))])
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != fris.WEST
    if bad == 'cold':
        ui.nav_fly_has_stamina = None
    if bad == 'old_route':
        stop.position = (904.4, 1083.14)
        stop.target = replace(stop.target, position=stop.position)
    if bad == 'east':
        ui.minimap.position = (915., 1080.)
    if bad == 'stale':
        ui.is_field_locked_on = lambda: True
    follow = Mock(return_value='arrive')
    outcome = fris.approach_fris(ui, stop, follow)
    if bad in ('hazard', 'blocked'):
        follow.assert_called_once_with([], stop)
    elif bad == 'overshoot':
        assert outcome == 'stuck' and follow.call_count == 1
    else:
        assert outcome is None
        follow.assert_not_called()
    ui.field_fight.assert_not_called()
