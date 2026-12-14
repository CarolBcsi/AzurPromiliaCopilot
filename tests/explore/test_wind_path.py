"""Verify the CN flower 8–9 rock shelf without treating canal water or the tree as ground."""
import math
from dataclasses import replace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import wind_melody as melody, wind_path as path
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import BLOCKED, OBSTACLE, STEEP, WATER, WalkGrid, load_walk


def _point(along, side=.46):
    return (path.EIGHTH[0] + along*path.DX + side*path.DZ,
            path.EIGHTH[1] + along*path.DZ - side*path.DX)


@pytest.fixture
def field(monkeypatch):
    spec = path.minigame_spec(10114)
    walk = load_walk(spec.plane)
    flowers = [spec.object_world_pos(o) for o in spec.objects_by_tag('flc')]
    ui = Mock()
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_interrupted.return_value = ui.is_world_dead.return_value = ui.joystick.is_down = False
    ui.nav_blocked_cells.return_value = set()
    ui.nav_gate_at.return_value = None
    ui.nav_height_here.return_value = path.SEVENTH[2]
    ui.safe = True
    ui.hazard = False
    ui.coast = ui.yaw = 0.
    ui.fix = MinimapResult(plane=100000, position=path.SEVENTH[:2], camera=66.,
                           similarity=.91, inlier=.78, local=True)
    ui.stops = []
    route = melody.Melody(ui, spec, walk, flowers)
    route._settled = Mock(side_effect=lambda *a: ui.fix)

    def pulse(device, heading, duration):
        assert device is ui.device and 0 < duration <= 808
        x, z = ui.fix.position
        theta = math.radians(heading + ui.fix.camera + GotoController.CONE_OFFSET + ui.yaw)
        length = duration * MotionModel.WALK_SPEED/1000 + ui.coast
        pos = x + length*math.sin(theta), z + length*math.cos(theta)
        ui.fix = replace(ui.fix, position=pos)
        ui.stops.append(pos)

    monkeypatch.setattr(path, 'walk_pulse', Mock(side_effect=pulse))
    monkeypatch.setattr(path, '_quiet', lambda ui: ui.safe)
    monkeypatch.setattr(path, 'entry_risk', lambda ui: ui.hazard)
    monkeypatch.setattr(path, 'game_lang', lambda: 'cn')
    yield route, ui
    ui.nav_height_set.assert_not_called()
    ui.nav_height_track.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('coast', [0., .2, .4])
@pytest.mark.parametrize('yaw', [0., -3., 3.])
def test_east_side_rechecks_each_pulse_and_measures_the_original_flower(field, coast, yaw):
    route, ui = field
    ui.coast, ui.yaw = coast, yaw
    assert route.walk.line(path.EIGHTH[:2], path.NINTH[:2]).blocked > 4.
    for stop in (path.EIGHTH, path.NINTH):
        arrived = route._approach(ui.fix, stop)
        assert arrived and math.dist(arrived.position, stop[:2]) <= .95
    assert route._settled.call_count == len(ui.stops) == path.walk_pulse.call_count
    assert all(.23 <= path._along(p)[1] <= .69 for p in ui.stops if path._along(p)[0] > 1.15)
    assert route._approach(arrived, route.path[9]) is None


def test_measured_shelf_never_covers_the_canal_or_the_lower_and_upper_layers(field):
    route, _ = field
    mesh = route.walk.mesh
    # Height samples on scene 100 rock 4606, .46m east of the line.
    for length, expected in ((2., 108.58), (4., 108.74), (6.5, 108.67), (8., 108.36)):
        assert melody._surface(mesh, _point(length), 10114) == pytest.approx(expected, abs=.05)
    assert path.rock_surface(mesh, path.SEVENTH[:2], 10114) is None
    assert path.rock_surface(mesh, _point(6., 0.), 10114) is None
    assert path.rock_surface(mesh, _point(6., 1.), 10114) is None
    for flower in (route.path[9], route.path[10], route.path[14]):
        assert melody._surface(mesh, flower[:2], 10114) is None
    assert melody._surface(mesh, (-33.61, 737.3), 10114) is None
    assert path.rock_surface(mesh, _point(4.), 20219) is None
    assert path.rock_surface(None, _point(4.), 10114) is None
    assert path.rock_surface(mesh, (math.nan, 721.), 10114) is None


@pytest.mark.parametrize('kind', [WATER, OBSTACLE, STEEP, BLOCKED])
def test_changed_grid_cannot_be_overridden_by_the_static_rock(field, kind):
    route, ui = field
    base = route.walk
    classes = base.classes.copy()
    a, b = path.SEVENTH[:2], _point(0.)
    i, j = base.cell_of(-24., 721.9)
    assert classes[j, i] != kind
    classes[j, i] = kind
    route.walk = WalkGrid(classes, base.cell, base.origin, plane=100000)
    assert not path.rock_lane(ui, route.spec, route.walk, a, b)


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'changed', 'order', 'context', 'global', 'weak', 'camera', 'stale_height', 'low_floor',
    'learned', 'gate', 'wall', 'plate', 'enemy', 'combat', 'held', 'deadline', 'interrupted', 'dead',
    'lost_after', 'wild_after', 'overshoot', 'stuck', 'late_gate',
])
def test_the_rock_cannot_override_a_protection_or_credit_a_missing_landing(field, bad, monkeypatch):
    route, ui = field
    ui.fix = replace(ui.fix, position=_point(0.))
    if bad == 'other':
        route.spec = path.minigame_spec(20219)
    if bad == 'jp':
        monkeypatch.setattr(path, 'game_lang', lambda: 'jp')
    if bad == 'changed':
        route.spec = replace(route.spec, objects=route.spec.objects[:-1])
    if bad == 'order':
        ui.fix = replace(ui.fix, position=path.SEVENTH[:2])
    if bad == 'context':
        ui._has_nav_context.return_value = False
    if bad == 'global':
        ui.fix = replace(ui.fix, local=False)
    if bad == 'weak':
        ui.fix = replace(ui.fix, similarity=.65)
    if bad == 'camera':
        ui.fix = replace(ui.fix, camera=None)
    if bad in ('stale_height', 'low_floor'):
        ui.nav_height_here.return_value = 112. if bad == 'stale_height' else 101.5
    if bad == 'learned':
        ui.nav_blocked_cells.return_value = {route.walk.cell_of(*_point(4.))}
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: math.dist(p, _point(3.)) < .2
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'plate':
        ui.hazard = True
    if bad == 'enemy':
        monkeypatch.setattr(path, 'select_targets', lambda *a, **k: [Mock(position=_point(4.))])
    if bad == 'combat':
        ui.safe = False
    if bad == 'held':
        ui.joystick.is_down = True
    if bad == 'deadline':
        route.deadline = 0.
    if bad == 'interrupted':
        ui.nav_interrupted.return_value = True
    if bad == 'dead':
        ui.is_world_dead.return_value = True
    if bad == 'lost_after':
        route._settled.side_effect = lambda *a: None
    if bad == 'wild_after':
        monkeypatch.setattr(path, 'entry_risk', lambda ui: bool(ui.stops))
    if bad == 'overshoot':
        ui.yaw = 70.
    if bad == 'stuck':
        path.walk_pulse.side_effect = None
    if bad == 'late_gate':
        ui.nav_gate_at.side_effect = lambda plane, p: bool(ui.stops)
    assert not path.approach_rock(route, ui.fix, path.NINTH)
    assert path.walk_pulse.call_count == int(bad in ('lost_after', 'wild_after', 'overshoot', 'stuck', 'late_gate'))
