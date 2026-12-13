"""Ground approach to the upper waterfall shelf at rescue 20401."""
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import cage_route
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


@pytest.fixture
def waterfall():
    target = minigame_spec(20401).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = load_walk
    ui.nav_gates_closed = lambda _: []
    start = (-140.267, 88.819)
    ui.minimap = SimpleNamespace(plane=target.plane, position=start)
    ui.nav_height_set(248.57, start)
    plan = load_walk(target.plane).plan(start, stop.position, radius=3.6, heights=(248.57, target.height))
    return ui, stop, plan.points[:-1]


def test_20401_keeps_ground_route_across_the_last_four_pruned_bends(waterfall):
    ui, stop, via = waterfall
    mesh = ui.nav_walk(stop.target.plane).mesh
    # 15:38 walked to the cage. 19:08 flew from the same teleport, landed
    # below the cliff and then walked to within the 2-D arrival radius.
    assert cage_route._floor(mesh, (-119.32, 152.94)) == pytest.approx(240.55, abs=.05)
    assert cage_route._floor(mesh, (-118.33, 157.91)) == pytest.approx(231.60, abs=.05)
    assert math.dist((-118.33, 156.27), stop.position) < ui.route_threshold(stop)
    assert cage_route._floor(mesh, (-118.33, 156.27)) is None
    pruned = ui._cage_approach(via, stop)
    assert len(pruned) == 7 and pruned == via[:-4]
    assert cage_route.prefer_cage_walk(ui, stop, pruned)
    assert cage_route.prefer_cage_walk(ui, stop, via)


@pytest.mark.parametrize('bad', [
    'other', 'staged', 'lip', 'flight', 'plane', 'unknown', 'lower', 'stale', 'drop', 'detour', 'short', 'gate',
])
def test_20401_does_not_replace_other_approaches(waterfall, bad):
    ui, stop, via = waterfall
    if bad == 'other':
        stop.target = replace(stop.target, ref=20402)
    elif bad == 'staged':
        stop.position = via[-1]
    elif bad == 'lip':
        ui._last_fly_lip_target = (via[-1], stop.target.height)
    elif bad == 'flight':
        ui.nav_flying = True
    elif bad == 'plane':
        ui.minimap.plane = 100000
    elif bad == 'unknown':
        ui.minimap.position = None
    elif bad == 'lower':
        ui.minimap.position = (-118.33, 157.91)
    elif bad == 'stale':
        ui.nav_height_set(231.60, ui.minimap.position)
    elif bad == 'drop':
        via[1] = LinkPoint(*via[1], 'drop')
    elif bad == 'detour':
        via.pop(0)
    elif bad == 'short':
        via = via[:2]
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    assert not cage_route.prefer_cage_walk(ui, stop, via)


@pytest.mark.parametrize('bad', ['clear_margin', 'ambiguous', 'cliff'])
def test_20401_needs_an_unsafe_overshoot_and_a_continuous_walk(waterfall, monkeypatch, bad):
    ui, stop, via = waterfall
    actual = cage_route._floor

    def floor(mesh, point):
        if bad == 'clear_margin' and point[1] > stop.position[1]:
            return stop.target.height
        if bad != 'clear_margin' and 135. < point[1] < 137.:
            return None if bad == 'ambiguous' else 231.6
        return actual(mesh, point)

    monkeypatch.setattr(cage_route, '_floor', floor)
    assert not cage_route.prefer_cage_walk(ui, stop, via)
