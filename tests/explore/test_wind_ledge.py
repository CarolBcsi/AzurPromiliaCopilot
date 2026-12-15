"""Verify the high island separately from the valley below PL10191."""
import math
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.map.route.walk import load_walk
from tasks.explore.minigames import wind_chime, wind_ledge as ledge, wind_melody
from tasks.map.control.control import MapControl
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.route.planner import RouteStop
from tests.explore.test_wind_contact import _session

ORIGIN = (-91.69, 588.32)


@pytest.fixture
def field(monkeypatch):
    ui, spec = _session(monkeypatch, 10191)
    ui.joystick.is_down = ui.nav_interrupted.return_value = ui.is_world_dead.return_value = False
    ui.minimap.position = ui.fix.position = ORIGIN
    ui.fix.camera = 90.
    ui.tick = 0
    ui.coast = ui.yaw = 0.
    ui.moves = []
    ui.event = lambda: None
    ui.badge, ui.fx, ui.frozen = True, True, False
    ui.rows = [SimpleNamespace(center=(808, 364), score=.99, ocr_text='调查', button='fresh')]

    def frames(**kw):
        for _ in range(5):
            ui.tick += 1
            ui.event()
            image = np.full((720, 1280, 3), 42, np.uint8)
            if ui.badge:
                image[155:195, 632:654] = (230, 94, 58)
                image[155:195, 654:678] = 241
            if ui.fx:
                for x in range(556, 676, 22):
                    for y in range(310, 430, 30):
                        z = x + (0 if ui.frozen else 9*(ui.tick % 2))
                        image[y:y+5, z:z+5] = (218, 253, 105)
            image[115:193, 340:412] = 106 if ui.tick % 2 else 32
            ui.device.image = image
            yield

    def pulse(device, direction, ms):
        assert 0 < ms <= 1231 and device is ui.device
        x, z = ui.fix.position
        angle = math.radians(direction + ui.fix.camera + GotoController.CONE_OFFSET + ui.yaw)
        distance = ms * MotionModel.WALK_SPEED/1000 + ui.coast
        ui.minimap.position = ui.fix.position = x+distance*math.sin(angle), z+distance*math.cos(angle)
        ui.moves.append(ui.fix.position)

    ui.loop.side_effect = frames
    monkeypatch.setattr(ledge, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(ledge, 'chest_indicators', lambda _: [])
    monkeypatch.setattr(wind_melody, '_rows', lambda _: ui.rows)
    monkeypatch.setattr(ledge, 'walk_pulse', pulse)
    yield ui, spec, ui.nav_walk(spec.plane), wind_chime.flowers(spec)
    ui.nav_height_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.follower_set.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'wrong_board', 'wrong_start', 'order', 'lost', 'no_nav', 'height', 'unknown', 'old', 'no_badge',
    'no_light', 'missing', 'ambiguous', 'shifted', 'gate', 'hostile', 'plate', 'lock', 'late_plate',
    'chest', 'foreign', 'frozen', 'stale',
])
def test_10191_needs_the_actual_sprite_a_fresh_investigation_pair_and_independent_scene_evidence(
        field, monkeypatch, bad):
    ui, spec, walk, route = field
    start = ledge.SPRITE
    if bad == 'wrong_board':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'wrong_start':
        start = spec.pos
    if bad == 'order':
        route.reverse()
    if bad == 'lost':
        ui.fix.local = False
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad in ('height', 'unknown'):
        ui.nav_height_here.return_value = 103.58 if bad == 'height' else None
    if bad == 'old':
        ui.fix.position = (-93.16, 588.29)
    if bad == 'no_badge':
        ui.badge = False
    if bad == 'no_light':
        ui.fx = False
    if bad == 'missing':
        ui.rows.clear()
    if bad == 'ambiguous':
        ui.rows *= 2
    if bad == 'shifted':
        ui.rows[0].center = (806, 432)
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'hostile':
        ui.is_combo.return_value = True
    if bad == 'plate':
        ui.field_special_kibo.return_value = ('special',)
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'late_plate':
        ui.event = lambda: setattr(ui.field_special_kibo, 'return_value', 'rare' if ui.tick >= 3 else None)
    if bad == 'chest':
        monkeypatch.setattr(ledge, 'chest_indicators', lambda _: [object()])
    if bad == 'foreign':
        ui.appear.side_effect = lambda button, **kw: button == wind_chime.MG_STRONGHOLD_TREASURE
    if bad == 'frozen':
        ui.frozen = True
    if bad == 'stale':
        ui.rows[0].score = .82
    result = wind_melody.prepare(ui, spec, start, ORIGIN, route)
    assert isinstance(result, ledge.LedgeMelody) == (bad is None)
    if not bad:
        assert ui.tick >= 6
        ui.device.click.assert_called_once_with('fresh')
        # A click followed by no lit target never moves or credits the trail.
        assert not result.follow()
    else:
        ui.device.click.assert_not_called()
    assert not ui.moves


@pytest.mark.parametrize('coast', [0., .2, .4])
@pytest.mark.parametrize('yaw', [-3., 0., 3.])
def test_each_of_the_thirteen_verified_legs_and_the_original_chest_on_the_real_upper_mesh(field, coast, yaw):
    ui, spec, walk, route = field
    ui.coast, ui.yaw = coast, yaw
    run = ledge.LedgeMelody(ui, spec, walk, route)
    run.origin = ORIGIN
    assert wind_melody._surface(walk.mesh, ORIGIN, 10191) is None
    assert not ledge._lane(ui, walk, route[4][:2], route[5][:2])
    for stop in [*route, ledge.CHEST]:
        floor = ledge._upper(walk.mesh, stop[:2])
        assert floor is not None and abs(floor-stop[2]) < .4
        arrived = run._approach(ui.fix, stop)
        assert arrived and math.dist(arrived.position, stop[:2]) <= .95
    assert all(math.dist(p, ledge.GUARD) >= 4. for p in ui.moves)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['height', 'water', 'extra', 'no_floor', 'outside', 'lost_gate', 'lock'])
def test_no_movement_when_the_upper_layer_or_safety_is_lost(field, monkeypatch, bad):
    ui, spec, walk, route = field
    run = ledge.LedgeMelody(ui, spec, walk, route)
    run.origin = ORIGIN
    if bad in ('water', 'extra', 'no_floor'):
        mesh = SimpleNamespace(tags=[0, ledge.WATER_TAG if bad == 'water' else 0], vertex_y=[103., 246.],
                               candidates=lambda p: [0, 1], contains=lambda t, p: True,
                               height=lambda t, p: [125. if bad == 'extra' else 103.,
                                                    103. if bad == 'no_floor' else 246.][t])
        assert ledge._upper(mesh, ORIGIN) is None
        return
    if bad == 'outside':
        assert ledge._upper(walk.mesh, (-130., 574.)) is None
        return
    if bad == 'height':
        ui.nav_height_here.return_value = 103.58
    if bad == 'lost_gate':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    assert not run._frame() or bad == 'lost_gate'
    if bad == 'lost_gate':
        assert not run._approach(ui.fix, route[0])
    assert not ui.moves


@pytest.mark.parametrize('bad', [
    None, 'south', 'inactive', 'wrong_stop', 'wrong_plane', 'no_nav', 'stamina', 'unconfirmed',
    'gate', 'wall', 'height', 'roof', 'nearby', 'cave_changed', 'unsafe', 'lock', 'old_fix', 'no_flight',
])
def test_northern_departure_only_checks_the_already_activated_node_without_operating_it(field, monkeypatch, bad):
    ui, spec, walk, route = field
    node = ledge.Teleport.instances[1000017]
    target = spec.to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui.teleports_activated = {node} if bad != 'inactive' else set()
    ui.minimap.position = start = (-77.51, 448.35) if bad == 'south' else node.landing
    ui.minimap.map = object()
    ui.minimap.position_time = time.time() - (5. if bad == 'old_fix' else 0.)
    ui.nav_height_here.return_value = 246. if bad == 'height' else node.landing_height
    ui._last_fly_lip_target = None
    ui.nav_flying, ui.nav_fly_has_stamina = False, bad == 'stamina'
    ui._fly_plane_confirmed_set.return_value = set() if bad == 'unconfirmed' else {100000}
    ui.nav_fly_allowed.return_value = ui.collectible_flight_enabled.return_value = True
    ui.nav_has_roof_above.return_value = False
    ui.nav_flight_profile.side_effect = lambda *a, **k: MapControl.nav_flight_profile(ui, *a, **k)
    ui._nav_target_has_roof.return_value = bad == 'roof'
    ui._should_fly_shortcut.return_value = bad != 'no_flight'
    if bad == 'wrong_stop':
        stop.position = ledge.SPRITE[:2]
    if bad == 'wrong_plane':
        ui.minimap.plane = 101000
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: 2.8 < math.dist(p, target.position) < 3.1
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad in ('nearby', 'cave_changed'):
        hazard = Mock(kind='enemy_fixed', ref=508, height=246.,
                      position=(-92.8, 582.6) if bad == 'cave_changed' else (-64., 689.))
        monkeypatch.setattr(ledge, 'select_targets', lambda *a, **k: [hazard])
    if bad == 'unsafe':
        ui.field_special_kibo.return_value = ('special',)
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    assert ledge.upper_flight(ui, stop, start) == (bad is None)
    ui.device.click.assert_not_called()
    ui.minimap.update.assert_not_called()
    ui.loop.assert_not_called()
    assert not ui.moves


@pytest.mark.parametrize('bad', [
    None, 'wrong_layer', 'far', 'different_fix', 'plane', 'global', 'weak', 'gap', 'gate', 'water',
    'profile', 'old', 'wrong_node', 'wild',
])
def test_direct_teleport_can_use_only_the_unique_northern_floor_when_height_is_missing(field, monkeypatch, bad):
    from tasks.explore.minigames import totem_flight
    from tasks.explore.minigames.cage_route import _floor

    ui, spec, walk, _ = field
    node = ledge.Teleport.instances[1000017]
    target = spec.to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui.teleports_activated = {node}
    ui._last_fly_lip_target = None
    ui.nav_flying, ui.nav_fly_has_stamina = False, False
    ui._fly_plane_confirmed_set.return_value = {100000}
    ui.nav_fly_allowed.return_value = ui.collectible_flight_enabled.return_value = True
    ui._nav_target_has_roof.return_value = ui.nav_has_roof_above.return_value = False
    ui._should_fly_shortcut.return_value = True
    ui.nav_height_here.return_value = 175. if bad == 'wrong_layer' else None
    ui.nav_flight_profile.side_effect = lambda *a, **k: MapControl.nav_flight_profile(ui, *a, **k)
    ui.minimap.map = object()
    ui.fix.similarity, ui.fix.inlier = .955, .81
    ui.fix.position = ui.minimap.position = (-49.96, 740.04)
    ui.minimap.result = ui.fix
    # The first and second private frames were within 5cm of one
    # another. Exercise the original two-frame check before departure.
    actual = totem_flight._stationary(ui)
    assert actual == ui.fix.position and ui.minimap.update.call_count == 2
    assert _floor(walk.mesh, actual) == pytest.approx(109.593, abs=.005)
    if bad == 'far':
        actual = ui.fix.position = ui.minimap.position = (-49.55, 740.04)
    if bad == 'different_fix':
        ui.fix.position = (-49.93, 740.07)
    if bad == 'plane':
        ui.fix.plane = 101000
    if bad == 'global':
        ui.fix.local = False
    if bad == 'weak':
        ui.fix.inlier = .61
    if bad == 'gap':
        monkeypatch.setattr(ledge, '_floor', lambda mesh, p: None if p == node.landing else _floor(mesh, p))
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: p == node.landing
    if bad == 'water':
        original = walk.line
        monkeypatch.setattr(walk, 'line', lambda a, b:
                            SimpleNamespace(water=.1) if a == node.landing else original(a, b))
    if bad == 'profile':
        ui.nav_flight_profile.side_effect = lambda *a: (130., target.height, 250.)
    if bad == 'wrong_node':
        ui.teleports_activated = {ledge.Teleport.instances[1000005]}
    if bad == 'wild':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'old':
        ui.field_special_kibo.side_effect = AssertionError('No implicit refresh of a stale fix')
    ui.minimap.position_time = time.time() - (1.45 if bad == 'old' else 0.)
    assert ledge.upper_flight(ui, stop, actual) == (bad is None)
    assert ui.minimap.update.call_count == 2
    ui.device.click.assert_not_called()
    assert not ui.moves


# 06:05:17 arrival, RGB rows 136-145 x 158-171: the cream caret over the minimap star.
CARET = np.array([
    [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0],
    [0, 0, 0, 1, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0],
    [0, 0, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0],
], bool)


def _minimap(caret, position=(-91.66, 587.61)):
    image = np.full((720, 1280, 3), (34, 78, 72), np.uint8)
    image[145:167, 154:175] = (150, 205, 240)
    if caret:
        image[138:143, 158:172][CARET] = (213, 236, 210)
    return image, position


def test_the_star_caret_tells_the_grass_below_from_the_island():
    assert ledge.under_island(*_minimap(True)) is True
    assert ledge.under_island(*_minimap(False)) is False
    # The same star, a metre off on the tracker, is still found.
    assert ledge.under_island(_minimap(True)[0], (-92.4, 588.8)) is True
    assert ledge.under_island(_minimap(True)[0], (-60., 640.)) is None
    assert ledge.under_island(np.zeros((360, 640, 3), np.uint8), (-91.66, 587.61)) is None


def test_a_landing_under_the_island_flies_once_more_from_the_open_grass(monkeypatch):
    from contextlib import nullcontext

    ui = Mock()
    ui.loop = lambda **kw: range(6)
    ui._brake_before_landing = lambda *a: nullcontext()
    monkeypatch.setattr('tasks.explore.minigames.stronghold_arrival.brake_touchup', lambda ui: nullcontext())
    ui.is_in_main.return_value, ui.is_flying.return_value, ui.is_mounted.return_value = True, False, False
    images = iter([_minimap(True), _minimap(True), _minimap(False), _minimap(False)])

    def update(image, rotation=False):
        ui.device.image, position = next(images)
        return SimpleNamespace(position=position, local=True, similarity=.95, inlier=.8)

    ui.minimap.update = update
    ui._mg_move_to.return_value = True
    ui.nav_walk.return_value = load_walk(100000)
    ui.minimap.position = (-91.69, 587.66)
    stop = SimpleNamespace(target=SimpleNamespace(height=245.989))
    walks = []
    assert ledge.land_on_island(ui, stop, lambda *a, **k: walks.append((a, k)) or 'arrive') == 'arrive'
    # 08:12:52: the walk still held 246.2 from the flight, "no way to its layer at y 104.9".
    height, at = ui.nav_height_set.call_args[0]
    assert 103. <= height <= 105. and at == (-91.69, 587.66)
    assert ui._mg_move_to.call_args[0][1] == ledge.TAKEOFF
    assert walks == [(([], stop), {'threshold': 1.5, 'height': 245.989})]


def test_the_grass_under_the_boulder_is_the_takeoff_layer():
    walk = load_walk(100000)
    ui = SimpleNamespace(nav_walk=lambda plane: walk)
    # Only the island layer has a polygon right at the logged stop.
    here = (-91.69, 587.66)
    assert [round(float(walk.mesh.height(t, here)), 1) for t in walk.mesh.candidates(here)
            if walk.mesh.contains(t, here)] == [246.2]
    lower = ledge._lower_floor(ui, here)
    assert 103. <= lower <= 105.
    assert walk.mesh.reaches(here, ledge.TAKEOFF[:2], radius=2.5, heights=(lower, ledge.TAKEOFF[2]))
    assert not walk.mesh.reaches(here, ledge.TAKEOFF[:2], radius=2.5, heights=(246.2, ledge.TAKEOFF[2]))
