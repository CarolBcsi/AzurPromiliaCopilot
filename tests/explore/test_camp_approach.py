"""Approach the guarded chest above the river, without relaxing the chest checks."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_route, camps
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


@pytest.fixture
def river(monkeypatch):
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    target = minigame_spec(20300).to_route_target()
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda plane=target.plane: load_walk(plane)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {target.plane}
    ui.minimap = SimpleNamespace(plane=target.plane, position=(87., 316.79))
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        plane=ui.minimap.plane, position=ui.minimap.position, local=True, similarity=.97, inlier=.74)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.loop = lambda **kw: range(2)
    ui.is_in_main = lambda: True
    ui.appear = ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda *a: False
    ui.is_mounted = ui.is_flying = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.field_fight = Mock(side_effect=AssertionError('unexpected fight during arrival'))
    ui.interact_until_gone = Mock(side_effect=AssertionError('unexpected chest claim'))
    return ui, RouteStop(target.position, 'minigame', target=target)


@pytest.mark.parametrize('measured, result, expected', [
    ((-62.01, 276.4), 'arrive', 'arrive'),
    ((-60.24, 279.68), 'arrive', 'arrive'),
    ((-69.39, 271.43), 'arrive', 'stuck'),
    ((-52.98, 276.56), 'arrive', 'stuck'),
    ((-52.98, 276.56), 'timeout', 'timeout'),
    ((-60.4, 279.), 'timeout', 'timeout'),
    ((-60.4, 279.), 'combat', 'combat'),
])
def test_20300_bank_approach_keeps_route_identity_and_original_range(river, measured, result, expected):
    ui, stop = river
    mesh = ui.nav_walk().mesh
    assert cage_route._floor(mesh, (-69.39, 271.43)) == pytest.approx(259.57, abs=.05)
    assert cage_route._floor(mesh, (-52.98, 276.56)) == pytest.approx(259.06, abs=.05)

    def walk(via, staged, threshold, height):
        assert not via and staged.target is stop.target
        assert staged.position == pytest.approx((-60.53, 276.79), abs=.02)
        assert math.dist(staged.position, stop.position) + threshold < ui.route_threshold(stop)
        assert height == pytest.approx(259.88, abs=.02)
        assert ui.FLY_DASH_REMAIN == 24.
        ui.minimap.position = measured
        return result

    assert camps.approach_river_camp(ui, stop, walk) == expected
    assert 'FLY_DASH_REMAIN' not in vars(ui) and not ui.chest_count


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'staged', 'lip', 'unknown', 'glider', 'ground', 'closed', 'different_start',
    'mixed_floor', 'blocked', 'roof', 'missing', 'combat', 'special', 'popup', 'mounted',
])
def test_20300_no_shift_without_verified_flight_and_clear_landing(river, monkeypatch, bad):
    ui, stop = river
    if bad == 'jp':
        monkeypatch.setattr(camps, 'game_lang', lambda: 'jp')
    elif bad == 'other':
        stop.target = minigame_spec(20294).to_route_target()
    elif bad == 'staged':
        stop.position = (-64., 277.)
    elif bad == 'lip':
        ui._last_fly_lip_target = (stop.position, stop.target.height)
    elif bad == 'unknown':
        ui._nav_fly_plane_confirmed.clear()
    elif bad == 'glider':
        ui.nav_fly_has_stamina = True
    elif bad == 'ground':
        ui._collect_aerial_pass = False
    elif bad == 'closed':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif bad == 'different_start':
        ui.minimap.position = (-47.85, 287.9)
    elif bad == 'mixed_floor':
        monkeypatch.setattr(cage_route, '_floor', lambda *a: None)
    elif bad == 'blocked':
        monkeypatch.setattr(cage_route, '_clear_pad', lambda *a: False)
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    elif bad == 'missing':
        ui.nav_walk = lambda *a: None
    elif bad == 'combat':
        ui.is_field_combat = lambda: True
    elif bad == 'special':
        ui.field_special_kibo = lambda: 'shiny'
    elif bad == 'popup':
        ui.appear = lambda *a: True
    elif bad == 'mounted':
        ui.is_mounted = lambda: True
    walk = Mock()
    assert camps.approach_river_camp(ui, stop, walk) is None
    walk.assert_not_called()
    assert 'FLY_DASH_REMAIN' not in vars(ui)


@pytest.mark.parametrize('bad', ['shiny', 'wild', 'wrong_plane', 'air', 'popup', 'weak', 'floor'])
def test_20300_rereads_arrival_even_after_successful_navigation(river, monkeypatch, bad):
    ui, stop = river

    def walk(*a, **k):
        ui.minimap.position = stop.position
        if bad == 'shiny':
            ui.field_special_kibo = lambda: 'shiny'
        elif bad == 'wild':
            ui.field_kibo_plates = lambda: [object()]
        elif bad == 'wrong_plane':
            ui.minimap.plane = 100000
        elif bad == 'air':
            ui.is_flying = lambda: True
        elif bad == 'popup':
            ui.appear = lambda *a: True
        elif bad == 'weak':
            ui.minimap.update = lambda *a, **k: SimpleNamespace(
                plane=101000, position=stop.position, local=True, similarity=.45, inlier=.8)
        elif bad == 'floor':
            monkeypatch.setattr(ui.nav_walk().mesh, 'height', lambda *a: 253.11)
        return 'arrive'

    assert camps.approach_river_camp(ui, stop, walk) == 'stuck'
    assert not ui.chest_count


def test_20300_preserves_stricter_braking_even_on_interrupt(river):
    ui, stop = river
    ui.FLY_DASH_REMAIN = 64.

    def walk(*a, **k):
        assert ui.FLY_DASH_REMAIN == 64.
        raise RuntimeError('interrupted')

    with pytest.raises(RuntimeError, match='interrupted'):
        camps.approach_river_camp(ui, stop, walk)
    assert ui.FLY_DASH_REMAIN == 64.


@pytest.mark.parametrize('case', ['arrive', 'timeout', 'jp', 'via', 'height', 'threshold', 'declined', 'other'])
def test_20300_runner_only_stages_the_default_direct_cn_approach(river, monkeypatch, case):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames import runner

    ui, stop = river
    monkeypatch.setattr(runner, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    if case == 'other':
        target = minigame_spec(20301).to_route_target()
        stop = RouteStop(target.position, 'minigame', target=target)
    if case == 'declined':
        ui._collect_aerial_pass = False
    via = [(-64., 277.)] if case == 'via' else []
    height = 259.9 if case == 'height' else None
    threshold = 1.6 if case == 'threshold' else None
    approach = Mock(wraps=camps.approach_river_camp)
    monkeypatch.setattr(camps, 'approach_river_camp', approach)
    calls = []

    def walk(instance, points, destination, **kwargs):
        assert instance is ui
        calls.append(destination)
        if case in ('arrive', 'timeout'):
            assert destination.position != stop.position and destination.target is stop.target
            assert not points and kwargs['threshold'] == 2. and ui.FLY_DASH_REMAIN == 24.
            ui.minimap.position = destination.position
            return case
        assert destination is stop and points == via
        assert kwargs == {'height': height, 'threshold': threshold}
        return 'stuck'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    result = ui.route_walk(via, stop, threshold=threshold, height=height)
    assert result == (case if case in ('arrive', 'timeout') else 'stuck')
    assert len(calls) == 1
    assert approach.call_count == int(case in ('arrive', 'timeout', 'declined'))
