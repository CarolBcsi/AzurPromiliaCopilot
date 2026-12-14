"""PL20237: the north detour after 0 and 1 is only an approach to 3, not permission to toggle it."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import fire_third as third
from tasks.explore.minigames import runner
from tasks.explore.minigames.data import minigame_spec, solve_t09_pillar_toggles
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_fire_altar import _altar

SECOND = (281.27, 614.60)
FLANK = (281.55180721872625, 618.5099724916139, 279.701)
NORTH = (282.00, 619.76)
SPEC = minigame_spec(20237)
PLAN = solve_t09_pillar_toggles(SPEC)
FIRES = [SPEC.object_world_pos(o) for o in SPEC.objects_by_tag('sz')]


def _session(monkeypatch, speed=1.3, bad=None):
    ui = _altar(SPEC, monkeypatch)
    ui.device.image = np.full((720, 1280, 3), 85, np.uint8)
    ui.nav_walk = load_walk
    ui.nav_gate_at = lambda *a: bad == 'gate'
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'wall'
    ui.nav_height_here = lambda _: 271.19 if bad == 'lower' else 279.65
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: .75 if bad == 'hit' else 1.
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: bad == 'combat'
    ui.is_field_locked_on = lambda: bad == 'lock'
    ui.is_mounted = ui.is_flying = lambda: bad == 'mount'
    ui.field_special_kibo = lambda: ('shiny',) if bad == 'special' else None
    ui.field_kibo_plates = lambda: [object()] if bad == 'wild' or (bad == 'late_wild' and ui.pulses) else []
    ui.minimap.position = NORTH
    ui.camera = 201.5
    ui.rotation = 210.
    ui.pulses = []
    ui.frames = ui.time = 0
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=100000 if bad == 'plane' else SPEC.plane,
        similarity=.98, inlier=.3 if bad == 'weak' else .65, camera=None if bad == 'camera' else ui.camera,
        rotation=225. if bad == 'facing' else ui.rotation)
    ui.appear = lambda a, **kw: (a == third.POPUP_CONFIRM and bad == 'popup') or (
        a == third.MG_SUBMAP_CHALLENGE_CHECK and bad != 'header') or (a == third.MG_SUBMAP_RESTART and bad != 'reset')

    def frames(**kw):
        assert not kw['skip_first']
        for i in range(1 if bad == 'single' else 23):
            ui.time += 23. if bad == 'expired' else .5
            ui.frames += 1
            if bad != 'frozen':
                ui.device.image[120:280, 240:420] = ui.frames * 40 % 256
            if bad == 'jump' and i == 1:
                ui.minimap.position = (282., 618.)
            yield None

    def pulse(device, direction, ms):
        assert device is ui.device and 85 <= ms <= 330 and ui.frames >= 2 * (len(ui.pulses) + 1)
        ui.pulses.append(ms)
        if bad == 'stall':
            return
        ui.rotation = (direction + ui.camera + GotoController.CONE_OFFSET) % 360.
        phi = math.radians(ui.rotation)
        x, z = ui.minimap.position
        length = 2. if bad == 'late_jump' else ms * speed / 1000
        ui.minimap.position = (x + length * math.sin(phi), z + length * math.cos(phi))
        ui.time += ms / 1000.
        assert math.dist(ui.minimap.position, FIRES[2][:2]) >= 2.

    def rows(_):
        if bad == 'no_row' or (bad != 'early' and math.dist(ui.minimap.position, FIRES[3][:2]) > 1.65):
            return []
        return [SimpleNamespace(ocr_text='调查详情' if bad == 'wrong' else '调查',
                                center=(808, 340 if bad == 'offset' else 364), score=.99,
                                button='investigate')] * (2 if bad == 'two' else 1)

    ui.loop = frames
    monkeypatch.setattr(third, 'time', SimpleNamespace(monotonic=lambda: ui.time))
    monkeypatch.setattr(third, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(third, '_close_plate', lambda _: bad == 'large')
    monkeypatch.setattr(third, 'enemy_bars', lambda _: [object()] if bad == 'enemy' else [])
    monkeypatch.setattr(third, 'walk_pulse', pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    return ui


@pytest.mark.parametrize('speed', [1., 1.15, 1.3, 1.55, 1.8])
def test_20237_measured_overshoot_reaches_only_the_third_stance(monkeypatch, speed):
    ui = _session(monkeypatch, speed)
    assert third.reach_third(ui, SPEC, load_walk(SPEC.plane), SECOND, FLANK, PLAN[2])
    assert 3 <= len(ui.pulses) <= 7
    assert .95 <= math.dist(ui.minimap.position, FIRES[3][:2]) <= 1.65
    assert math.dist(ui.minimap.position, FIRES[2][:2]) > 2.45
    assert not ui.moves and not ui.clicked and not ui.chest_count


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'node', 'second', 'flank', 'unknown', 'old_stop', 'lower', 'gate', 'wall', 'weak', 'camera',
    'plane', 'global', 'hit', 'combat', 'mount', 'lock', 'enemy', 'special', 'wild', 'large', 'late_wild', 'popup',
    'header', 'reset', 'expired', 'frozen', 'single', 'jump', 'stall', 'late_jump', 'water', 'unsafe',
    'facing', 'no_row', 'early', 'wrong', 'offset', 'two',
])
def test_no_hidden_or_neighbouring_fire_can_receive_a_tap(monkeypatch, bad):
    ui = _session(monkeypatch, bad=bad)
    walk = load_walk(SPEC.plane)
    if bad == 'unknown':
        ui._has_nav_context = lambda: False
    if bad == 'old_stop':
        ui.minimap.position = (282.99, 616.49)
    if bad == 'water':
        monkeypatch.setattr(walk, 'line', lambda *a: SimpleNamespace(water=1.))
    if bad == 'unsafe':
        monkeypatch.setattr(third, '_floor', lambda *a: None)
    spec = minigame_spec(20239) if bad == 'other' else SPEC
    here = FIRES[0][:2] if bad == 'second' else SECOND
    flank = (285.05, 615.59, 271.25) if bad == 'flank' else FLANK
    node = PLAN[1] if bad == 'node' else PLAN[2]
    assert not third.reach_third(ui, spec, walk, here, flank, node)
    assert not ui.moves and not ui.clicked and not ui.chest_count
    if bad not in ('no_row', 'facing', 'wrong', 'offset', 'two'):
        assert len(ui.pulses) <= int(bad in ('late_wild', 'late_jump', 'stall'))


def test_north_shelf_and_both_off_axis_stops_use_different_layers():
    walk = load_walk(SPEC.plane)
    assert third._floor(walk.mesh, NORTH) == pytest.approx(279.65, abs=.05)
    assert third._floor(walk.mesh, third.STANCE) == pytest.approx(279.7, abs=.05)
    assert math.dist(NORTH, FIRES[2][:2]) < math.dist(NORTH, FIRES[3][:2])
    assert third._floor(walk.mesh, (285.05, 615.59)) is None or abs(
        third._floor(walk.mesh, (285.05, 615.59)) - 279.7) > 4.


@pytest.mark.parametrize('bad', [
    None, 'other', 'camera', 'frozen', 'late_wild', 'wild', 'large', 'lower', 'header', 'reset', 'global',
    'weak', 'special', 'enemy', 'mount', 'combat', 'popup', 'single', 'wrong_row', 'stall', 'late_jump', 'gate',
    'facing', 'wrong_angle', 'wrong_fire', 'lock', 'jp', 'wall',
])
def test_20237_after_coasting_turn_only_at_the_last_bowl(monkeypatch, bad):
    ui = _session(monkeypatch, bad=bad)
    ui.minimap.position = third.DRIFT if bad != 'other' else NORTH
    ui.camera = 358. if bad != 'wrong_angle' else 130.
    ui.rotation = 85.
    node = PLAN[1] if bad == 'wrong_fire' else PLAN[2]
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr',
                        lambda _: [SimpleNamespace(center=(896, 364 if bad == 'wrong_row' else 473))])
    assert bool(third.face_third(ui, SPEC, load_walk(SPEC.plane), node)) is (bad is None)
    assert ui.pulses == ([125] if bad in (None, 'late_wild', 'stall', 'late_jump') else [])
    assert not ui.moves and not ui.clicked and not ui.chest_count


@pytest.mark.parametrize('bad', [
    None, 'unverified', 'wrong_landing', 'stalled', 'row_lost', 'reset', 'no_chest', 'late_plate',
])
def test_fresh_plan_only_reaches_the_third_bowl_after_two_confirmed_investigations(monkeypatch, bad):
    ui = _session(monkeypatch, bad='stall' if bad == 'stalled' else None)
    ui.minimap.position = (275.55, 616.24)
    old_loop = ui.loop
    recovered = []
    request = Mock(wraps=third.reach_third)

    def frames(skip_first, timeout):
        if isinstance(timeout, float):
            yield from range(4)
        else:
            yield from old_loop(skip_first=skip_first, timeout=timeout)

    def move(plane, pos, **kw):
        assert plane == SPEC.plane and not kw['allow_fly']
        ui.moves.append(pos)
        if pos == FIRES[0]:
            ui.minimap.position = (278.94, 613.08)
        elif pos == FIRES[1]:
            ui.minimap.position = SECOND
        elif pos == ui.chest:
            ui.minimap.position = ui.chest[:2]
        else:
            assert pos[:2] == pytest.approx(FLANK[:2], abs=.04)
            assert len(ui.clicked) == 2
            ui.minimap.position = (282.99, 616.49) if bad == 'wrong_landing' else NORTH
            return False
        return True

    def appear(button, **kw):
        if button not in (third.MG_SUBMAP_CHALLENGE_CHECK, third.MG_SUBMAP_RESTART):
            return False
        return (0 < len(ui.clicked) < 3 or (bad == 'unverified' and not ui.clicked)) and not (
            bad == 'reset' and ui.pulses)

    def rows(_):
        if len(ui.clicked) == 2:
            if math.dist(ui.minimap.position, FIRES[3][:2]) > 1.65:
                return []
            recovered.append(ui.minimap.position)
            if bad == 'row_lost' and len(recovered) > 2:
                return []
        return [SimpleNamespace(center=(808, 364), score=.99, ocr_text='调查', button='investigate')]

    ui.loop = frames
    ui.appear = appear
    ui.field_kibo_plates = lambda: [object()] if bad == 'late_plate' and len(recovered) >= 2 else []
    ui._mg_move_to = move
    ui.interact_until_gone = Mock(return_value=bad != 'no_chest')
    monkeypatch.setattr(runner, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(third, 'reach_third', request)
    result = ui.solve_t09_spirit_steps(SPEC)
    assert result == (DONE if bad is None else FAILED)
    assert request.call_count == int(bad != 'unverified')
    assert ui.clicked == ['investigate'] * (3 if bad in (None, 'no_chest') else 2)
    assert FIRES[3] not in ui.moves
    assert ui.chest_count == int(bad is None)
    if bad in (None, 'no_chest'):
        assert len(recovered) == 3 and ui.moves[-1] == ui.chest
    else:
        ui.interact_until_gone.assert_not_called()
