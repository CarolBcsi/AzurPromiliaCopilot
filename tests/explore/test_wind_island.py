"""PL10191 is planned like any wind chime. The northern departure hook only acts at the northern node."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore import region_plan
from tasks.explore.collectibles import WorldCollectibles
from tasks.explore.minigames import runner, totem_flight, wind_ledge
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import Teleport
from tasks.map.route.planner import RouteStop


@pytest.mark.parametrize('bad', [None, 'inactive', 'closed', 'jp', 'glider', 'unknown', 'other'])
def test_island_is_planned_with_the_other_stops(monkeypatch, bad):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    north = Teleport.find(1000017)
    south = Teleport.find(1000005)
    island = minigame_spec(10191).to_route_target()
    ordinary = minigame_spec(10114).to_route_target()
    targets = [ordinary] if bad == 'other' else [ordinary, island]
    ui.mg_rest_enabled = False
    ui._region_options = lambda: (None, None, False)
    ui.nav_fly_has_stamina = {'glider': True, 'unknown': None}.get(bad, False)
    ui.nav_fly_plane_allowed = lambda plane: True
    ui.nav_gates_closed = lambda _: []
    ui.bigmap_plane_set = Mock(return_value=True)
    ui.teleports_activated = {south} if bad == 'inactive' else {north, south}
    ui.world_teleports = lambda _: [north, south]
    ui.world_open_sky_teleports = lambda p, nodes: [south] if bad == 'closed' else nodes
    ui.nav_walk = lambda _: None
    ui.route_run = Mock()
    monkeypatch.setattr(runner, 'minigame_targets', lambda *a, **k: targets)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(region_plan.ExplorePanelStore, 'for_config', lambda _: None)
    monkeypatch.setattr(region_plan, 'build_region_plan', lambda *args, **kw: [])
    monkeypatch.setattr(region_plan, 'log_region_plan', Mock())
    monkeypatch.setattr(region_plan, 'group_targets_by_decisions', lambda *a: [(None, targets)])
    planning = Mock(return_value=SimpleNamespace(legs=[], unreachable=[]))
    monkeypatch.setattr(runner, 'plan_route', planning)
    ui.sweep_minigame_types([6], planes=[100000], record=SimpleNamespace(filter=list, save=Mock()))
    # 12-15 06:04 and 08:12: the forced northern leg landed under the island both times.
    assert planning.call_count == 1
    assert planning.call_args.args[0] == targets


@pytest.mark.parametrize('bad', [None, 'trapped', 'unsteady', 'failed', 'unsafe', 'via', 'exception'])
def test_north_stop_rechecks_position_before_changing_landing_speed(monkeypatch, bad):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    north = Teleport.find(1000017)
    ui.teleports_activated = {north}
    ui.world_teleports = lambda _: [north]
    ui._collect_aerial_pass = True
    ui.nav_fly_has_stamina = False
    ui.minimap = SimpleNamespace(plane=100000, position=north.landing)
    target = minigame_spec(10191).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(totem_flight, '_stationary', lambda _: None if bad == 'unsteady' else north.landing)
    checked = Mock(return_value=bad != 'unsafe')
    monkeypatch.setattr(wind_ledge, 'upper_flight', checked)
    # The level read after an arrival has its own tests in test_wind_ledge.
    levels = []
    monkeypatch.setattr(wind_ledge, 'land_on_island', lambda ui, dest, walk: levels.append(dest) or 'arrive')
    settings = ui.FLY_DASH_REMAIN, ui.DASH_REMAIN
    calls = []

    def walk(self, via, dest, threshold, height):
        assert self is ui and not via and dest is stop
        assert threshold == 1.5 and height == target.height
        assert ui.FLY_DASH_REMAIN >= 80. and ui.DASH_REMAIN >= 15.
        calls.append(dest)
        if bad == 'exception':
            raise RuntimeError
        return 'stuck' if bad == 'failed' else 'arrive'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    if bad == 'trapped':
        assert ui.route_start(north, stop, trapped=True) is None
        return
    assert ui.route_start(north, stop) == (north, [])
    if bad == 'exception':
        with pytest.raises(RuntimeError):
            ui.route_walk([], stop)
    else:
        actual = ui.route_walk([(0., 0.)] if bad == 'via' else [], stop)
        assert actual == ('stuck' if bad else 'arrive')
    assert calls == ([stop] if bad in (None, 'exception', 'failed') else [])
    assert levels == ([stop] if bad is None else [])
    assert (ui.FLY_DASH_REMAIN, ui.DASH_REMAIN) == settings


def test_island_from_another_node_takes_the_ordinary_flight(monkeypatch):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    north, south = Teleport.find(1000017), Teleport.find(1000005)
    ui.teleports_activated = {north, south}
    ui.world_teleports = lambda _: [north, south]
    ui._collect_aerial_pass = True
    ui.nav_fly_has_stamina = False
    ui.minimap = SimpleNamespace(plane=100000, position=south.landing)
    target = minigame_spec(10191).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(wind_ledge, 'upper_flight', Mock(side_effect=AssertionError))
    # Every 10191 arrival now checks for a landing under the island (f9bec204): here it landed on top.
    monkeypatch.setattr(wind_ledge, '_under', lambda _ui: False)
    calls = []

    def walk(self, via, dest, threshold=None, height=None):
        calls.append((threshold, height))
        return 'arrive'

    monkeypatch.setattr(WorldCollectibles, 'route_walk', walk)
    assert ui.route_walk([], stop) == 'arrive'
    assert calls == [(None, None)]
