"""Ground approaches to the waterfall shelf and the covered rescue."""
import math
from contextlib import nullcontext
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


@pytest.fixture
def passage():
    target = minigame_spec(11010).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda plane=target.plane: load_walk(plane)
    ui.nav_gates_closed = lambda _: []
    ui.minimap = SimpleNamespace(plane=target.plane, position=(-88.86, 355.05))
    ui.nav_height_set(162.43, ui.minimap.position)
    ui.is_in_main = lambda: True
    ui.appear = lambda *a: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.device = SimpleNamespace(image=None)
    ui.joystick = nullcontext()
    return ui, stop


def _observe(ui, position):
    ui.minimap.position = position
    ui.nav_height_track(position)
    ui.minimap.result = SimpleNamespace(
        position=position, plane=ui.minimap.plane, local=True, similarity=.97, inlier=.65)


def test_11010_brakes_at_passage_and_verifies_arrival_on_the_lower_floor(passage):
    ui, stop = passage
    visited = []

    def walk(wp, end):
        assert end and wp.speed == 'walk' and wp.precise and wp.threshold == 1.15
        assert ui.is_world_dead in wp.expected_end
        assert 161.5 < wp.height < 166.
        visited.append(wp.position)
        # Feed intermediate fixes as the controller does during the long passage.
        for point in cage_route._samples(ui.minimap.position, wp.position, 1.5):
            _observe(ui, point)
        return ['arrive']

    ui._goto = walk
    assert cage_route.walk_to_covered_cage(ui, stop) == 'arrive'
    assert (-77.11, 352.19) in visited and (-65.2, 343.6) in visited
    assert math.dist(ui.minimap.position, stop.position) <= 3.6
    assert ui.nav_height_here(ui.minimap.position) == pytest.approx(164.56, abs=.2)


@pytest.mark.parametrize('bad, expected', [
    ('timeout', 'timeout'), ('stuck', 'stuck'), ('lost', 'lost'), ('combat', 'combat'),
    ('is_world_combat', 'combat'), ('is_world_dead', 'stuck'), ('global', 'stuck'),
    ('weak', 'stuck'), ('other_plane', 'stuck'), ('overshoot', 'stuck'), ('wrong_layer', 'stuck'),
    ('missing', 'stuck'), ('popup', 'stuck'), ('special', 'stuck'), ('wild', 'stuck'),
])
def test_11010_interrupt_or_unconfirmed_turn_never_reaches_the_cage(passage, bad, expected):
    ui, stop = passage
    visited, revived = [], []
    ui.handle_world_dead = lambda: revived.append(True)

    def walk(wp, end):
        visited.append(wp.position)
        _observe(ui, wp.position)
        if bad == 'global':
            ui.minimap.result.local = False
        elif bad == 'weak':
            ui.minimap.result.inlier = .3
        elif bad == 'other_plane':
            ui.minimap.result.plane = 101000
        elif bad == 'overshoot':
            _observe(ui, (-69.5, 351.5))
        elif bad == 'wrong_layer':
            ui.nav_height_set(139.2, wp.position)
        elif bad == 'missing':
            ui.minimap.result.position = None
        elif bad == 'popup':
            ui.appear = lambda *a: True
        elif bad == 'special':
            ui.field_special_kibo = lambda: 'shiny'
        elif bad == 'wild':
            ui.field_kibo_plates = lambda: [object()]
        else:
            return [bad]
        return ['arrive']

    ui._goto = walk
    assert cage_route.walk_to_covered_cage(ui, stop) == expected
    assert len(visited) == 1 and bool(revived) == (bad == 'is_world_dead')


@pytest.mark.parametrize('bad', ['other', 'staged', 'ambiguous', 'stale', 'riding', 'gate'])
def test_11010_walk_requires_a_verified_free_landing_and_clear_path(passage, bad):
    ui, stop = passage
    if bad == 'other':
        stop.target = replace(stop.target, ref=11011)
    elif bad == 'staged':
        stop.position = (-88.86, 355.05)
    elif bad == 'ambiguous':
        ui.minimap.position = (-63.7, 368.12)
        ui.nav_height_set(161.93, ui.minimap.position)
    elif bad == 'stale':
        ui.nav_height_set(139.2, ui.minimap.position)
    elif bad == 'riding':
        ui.nav_riding = True
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    ui._goto = lambda *a, **k: pytest.fail('walk started without a verified route')
    assert cage_route.walk_to_covered_cage(ui, stop) == 'stuck'
