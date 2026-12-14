"""Verify the actual waypoint handoff before the PL20401 waterfall."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_route as route, cage_waterfall as bank
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('outcome', ['arrive', 'timeout', 'exception'])
@pytest.mark.parametrize('settings', [None, (True, True, 2.), (False, False, 8.)])
def test_20401_stops_running_early_but_does_not_enlarge_arrival(monkeypatch, outcome, settings):
    ui = WorldMinigames.__new__(WorldMinigames)
    target = minigame_spec(20401).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    start = (-140.267, 88.819)
    walk = load_walk(target.plane)
    ui.minimap = SimpleNamespace(plane=target.plane, position=start)
    ui.nav_height_set(248.57, start)
    ui.nav_walk = lambda plane=target.plane: walk
    ui.nav_gates_closed = lambda _: []
    ui.world_interrupts = lambda: []
    ui.world_hud_interrupts = lambda: []
    ui._mg_dismount = Mock()
    if settings:
        ui.NAV_DASH, ui.map_mount, ui.STOP_THRESHOLD = settings
    keys = ('NAV_DASH', 'map_mount', 'STOP_THRESHOLD', 'NAV_FLY')
    original = {key: vars(ui)[key] for key in keys if key in vars(ui)}
    before = ui.STOP_THRESHOLD
    via = walk.plan(start, stop.position, radius=3.6, heights=(248.57, target.height)).points[:-1]
    monkeypatch.setattr(route, 'cage_landing', lambda *args: None)
    finish = Mock(return_value='stuck')
    monkeypatch.setattr(bank, 'walk_bank_steps', finish)

    def follow(*points):
        run, step = points[-2:]
        assert not ui.NAV_FLY and not ui.map_mount and not ui.NAV_DASH
        assert run.position == step.position == route.WATERFALL_BANK
        assert run.speed == 'run' and run.threshold == max(before, 7.) + 1.
        assert not ui._nav_dash_due(run, (-123.3, 134.7), True, False, 1.3)
        assert step.speed == 'walk' and step.threshold == 1.5
        assert step.height == pytest.approx(242.4, abs=.05)
        if outcome == 'exception':
            raise RuntimeError('interrupted')
        return ['arrive'] * (len(points)-1) + [outcome]

    ui.goto = follow
    if outcome == 'exception':
        with pytest.raises(RuntimeError, match='interrupted'):
            ui.route_walk(via, stop)
    else:
        assert ui.route_walk(via, stop) == ('stuck' if outcome == 'arrive' else outcome)
    assert finish.call_count == ui._mg_dismount.call_count == int(outcome == 'arrive')
    assert {key: vars(ui)[key] for key in keys if key in vars(ui)} == original


@pytest.mark.parametrize('drift', [(-125.7, 149.5), (-125.5, 150.2)])
def test_195620_dry_ground_alone_cannot_validate_a_four_metre_coast(monkeypatch, drift):
    target = minigame_spec(20401).to_route_target()
    walk = load_walk(target.plane)
    ui = SimpleNamespace(nav_flight_clear_of_gates=lambda *args: True, nav_height_track=Mock(),
                         device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
    assert route._bank_leg(ui, target, walk, route.WATERFALL_BANK, drift) is not None
    approach = bank._BankWalk(ui, target, walk)
    readings = iter([(-125.03, 145.51), drift])

    def observe():
        return SimpleNamespace(position=next(readings), similarity=.97, inlier=.73, camera=6.)

    ui.loop = lambda **kwargs: range(2)
    monkeypatch.setattr(approach, '_frame', observe)
    assert approach.pair(route.WATERFALL_BANK, 2.25, approach.deadline) == 'stuck'
    ui.nav_height_track.assert_not_called()
