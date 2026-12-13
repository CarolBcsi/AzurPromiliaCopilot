"""Reproduce the two possible floors of the PL10107 race entrance on the installed map."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import race_approach as approach
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.control.control import MapControl
from tasks.map.route.planner import airwall_crossing_mask
from tasks.map.route.walk import load_walk


def _heights(mesh, pos):
    return sorted(mesh.height(t, pos) for t in mesh.candidates(pos) if mesh.contains(t, pos))


def test_10107_previous_approach_does_not_determine_altitude_from_xy():
    spec = minigame_spec(10107)
    mesh = load_walk(spec.plane).mesh
    sign = spec.pos[:2]
    assert _heights(mesh, (-123.5, 655.8)) == pytest.approx([107.76], abs=.03)
    assert _heights(mesh, (-128.51, 653.65)) == pytest.approx([144.52], abs=.03)
    # 00_arrival.webp and 02_prompt.webp at 16:15:49. Both the
    # valley and upper deck contain these measured horizontal fixes.
    for pos in [(-127.77, 653.69), (-127.18, 653.77), sign]:
        low, high = _heights(mesh, pos)
        assert 107.9 < low < 108.2 and 144.6 < high < 145.1
        assert mesh.route(pos, sign, heights=(low, spec.pos[2]), radius=.6).status == 'no_route'
        assert mesh.route(pos, sign, heights=(high, spec.pos[2]), radius=.6).status == 'mesh'


def test_10107_approach_keeps_the_upper_walk_and_room_for_the_observed_drift():
    spec = minigame_spec(10107)
    original = spec.to_route_target()
    pad = approach.race_route_target(original)
    walk = load_walk(spec.plane)
    assert pad.key == original.key and pad.ref == original.ref and pad.region == original.region
    assert original.position == spec.pos[:2]
    assert pad.position == pytest.approx((-129.424, 656.601), abs=.02)
    assert pad.height == pytest.approx(144.156, abs=.02)
    assert math.dist(original.position, pad.position) == pytest.approx(4.)
    assert approach.race_route_target(pad) is pad
    assert approach._walk_in(walk, pad.position, pad.height, spec.pos)
    for dx, dz in [(-2.15, -.38), (-1.41, -.34), (-.82, -.26), (.85, .85)]:
        landing = pad.position[0] + dx, pad.position[1] + dz
        assert approach._upper(walk.mesh, landing, spec.pos[2])
    # The original flight started at 幽湾白陵·简易节点.
    start = (-50., 740.)
    ctl = MapControl.__new__(MapControl)
    ctl.nav_height_here = lambda _: 109.59
    assert not airwall_crossing_mask([start], [pad.position], spec.plane)[0, 0]
    assert not ctl.nav_has_roof_above(spec.plane, pad.position, pad.height)
    assert ctl.nav_flight_profile(spec.plane, start, pad.position, pad.height)[2] == pytest.approx(149.07, abs=.1)


def test_10107_no_retargeting_another_course_or_an_existing_override():
    for spec in minigame_specs(types=[2]):
        if spec.id != 10107:
            target = spec.to_route_target()
            assert approach.race_route_target(target) is target
    for override in ({'height': 108.1}, {'position': (-127.18, 653.77)}, {'plane': 101000}, {'ref': 0}):
        target = replace(minigame_spec(10107).to_route_target(), **override)
        assert approach.race_route_target(target) is target


def test_10107_approach_is_not_shared_with_an_unmeasured_server(monkeypatch):
    spec = minigame_spec(10107)
    target = spec.to_route_target()
    monkeypatch.setattr(approach, 'game_lang', lambda: 'other')
    assert approach.race_route_target(target) is target
    assert approach.approach_race_sign(None, spec)


def _scene():
    spec = minigame_spec(10107)
    pad = approach.race_route_target(spec.to_route_target())
    ui = Mock()
    ui.nav_fly_has_stamina = False
    ui.nav_fly_plane_allowed.return_value = True
    ui.minimap.position = pad.position
    ui.is_in_main.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.appear.return_value = ui.is_field_combat.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui._mg_move_to.return_value = True
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui.loop.return_value = range(2)
    fix = SimpleNamespace(plane=spec.plane, position=pad.position, similarity=.97, inlier=.8, local=True)
    ui.minimap.update.return_value = fix
    return spec, ui, fix


@pytest.mark.parametrize('bad', [
    'none', 'blocked', 'gate', 'lost', 'global', 'weak', 'low', 'ambiguous', 'drift', 'wrong_plane',
    'popup', 'combat', 'mounted', 'flying', 'challenge', 'single',
])
def test_10107_approach_only_walks_from_two_stable_unambiguous_fixes(bad):
    spec, ui, fix = _scene()
    if bad == 'blocked':
        ui.nav_walk.return_value = Mock(wraps=ui.nav_walk.return_value)
        ui.nav_walk.return_value.mesh = load_walk(spec.plane).mesh
        ui.nav_walk.return_value.line.return_value = SimpleNamespace(is_blocked=True)
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    elif bad == 'lost':
        fix.position = None
    elif bad == 'global':
        fix.local = False
    elif bad == 'weak':
        fix.inlier = .3
    elif bad == 'low':
        fix.position = (-123.5, 655.8)
    elif bad == 'ambiguous':
        fix.position = (-131.57, 656.22)
    elif bad == 'drift':
        ui.minimap.update.side_effect = [fix, SimpleNamespace(**{**vars(fix), 'position': (-129., 657.)})]
    elif bad == 'wrong_plane':
        fix.plane = 101000
    elif bad == 'popup':
        ui.appear.return_value = True
    elif bad == 'combat':
        ui.is_field_combat.return_value = True
    elif bad == 'mounted':
        ui.is_mounted.return_value = True
    elif bad == 'flying':
        ui.is_flying.return_value = True
    elif bad == 'challenge':
        ui._mg_is_challenge_hud.return_value = True
    elif bad == 'single':
        ui.loop.return_value = range(1)
    assert approach.approach_race_sign(ui, spec) is (bad == 'none')
    if bad == 'none':
        ui._mg_move_to.assert_called_once_with(spec.plane, spec.pos, threshold=1.5, speed='walk',
                                              allow_fly=False, timeout=8.)
    else:
        ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    ui.fly_takeoff.assert_not_called()
    ui.nav_height_set.assert_not_called()
    if bad in ('popup', 'combat', 'challenge'):
        ui._mg_dismount.assert_not_called()


@pytest.mark.parametrize('ordinary', ['locked', 'unknown', 'glider', 'ground', 'no_fly', 'other'])
def test_ordinary_race_approach_can_still_use_the_existing_ground_path(ordinary):
    spec, ui, _ = _scene()
    if ordinary == 'locked':
        ui.nav_fly_plane_allowed.return_value = False
    elif ordinary == 'unknown':
        ui.nav_fly_has_stamina = None
    elif ordinary == 'glider':
        ui.nav_fly_has_stamina = True
    elif ordinary == 'ground':
        ui.minimap.position = spec.pos[:2]
    elif ordinary == 'no_fly':
        spec = replace(spec, forbid_fly=True)
    elif ordinary == 'other':
        spec = minigame_spec(10117)
    assert approach.approach_race_sign(ui, spec)
    ui._mg_dismount.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.minimap.update.assert_not_called()


@pytest.mark.parametrize('case', [
    'pad', 'stricter', 'error', 'jp', 'other', 'anchor', 'wrong_plane', 'wrong_height', 'mismatch', 'via',
    'glider', 'unknown', 'disabled', 'gate', 'wall', 'threshold', 'height',
])
def test_10107_only_the_verified_direct_flight_brakes_early(monkeypatch, case):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames import runner
    from tasks.map.route.planner import RouteStop

    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    original = minigame_spec(10107).to_route_target()
    pad = approach.race_route_target(original)
    target = pad
    if case == 'other':
        target = minigame_spec(12061).to_route_target()
    elif case == 'anchor':
        target = original
    elif case == 'wrong_plane':
        target = replace(pad, plane=101000)
    elif case == 'wrong_height':
        target = replace(pad, height=107.7)
    if case == 'jp':
        monkeypatch.setattr(approach, 'game_lang', lambda: 'jp')
        monkeypatch.setattr(runner, 'game_lang', lambda: 'jp')
    stop = RouteStop(original.position if case == 'mismatch' else target.position, 'minigame', target=target)
    ui.nav_fly_has_stamina = {'glider': True, 'unknown': None}.get(case, False)
    ui.collectible_flight_enabled = lambda _: case != 'disabled'
    ui.nav_gate_at = lambda plane, p: case == 'gate' and p == original.position
    ui.nav_flight_clear_of_gates = lambda *a: case != 'wall'
    if case == 'stricter':
        ui.FLY_DASH_REMAIN = 65.
    before = ui.FLY_DASH_REMAIN
    via = [(-50., 740.)] if case == 'via' else []
    kwargs = {'threshold': 1.} if case == 'threshold' else {'height': 145.} if case == 'height' else {}

    def walk(self, path, destination, **options):
        assert path == via and destination is stop
        expected = max(55., before) if case in ('pad', 'error', 'stricter') else before
        assert self.FLY_DASH_REMAIN == expected
        if case == 'error':
            raise RuntimeError('interrupted')
        return 'timeout'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    if case == 'error':
        with pytest.raises(RuntimeError, match='interrupted'):
            ui.route_walk(via, stop, **kwargs)
    else:
        assert ui.route_walk(via, stop, **kwargs) == 'timeout'
    assert ui.FLY_DASH_REMAIN == before
    assert ('FLY_DASH_REMAIN' in vars(ui)) == (case == 'stricter')
