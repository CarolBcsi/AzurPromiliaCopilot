"""PL20389: do not fall through to the southern dash after the second flight."""
import math
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_gap as gap, runner
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk

STOP = (1001.82, 1374.43)
ENCOUNTER = (988.9, 1364.)


@pytest.fixture
def entry(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20389)
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 171.915
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_gate_at.return_value = False
    ui.minimap.position = STOP
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui._has_nav_context.return_value = True
    ui.is_field_locked_on.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_field_combat.return_value = ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.appear.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.FLEE_HP = .4
    ui.hp_ratio.return_value = .831
    ui.tick = ui.error = ui.coast = 0
    ui.speed = 1.3
    ui.steps = []
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        plane=101000, position=ui.minimap.position, local=True, camera=201., similarity=.92, inlier=.82)
    ui.row = SimpleNamespace(ocr_text='开启玩法', center=(823, 364), button='start')

    def frames(**kw):
        for ui.tick in range(52):
            ui.device.image[120:240, 240:420] = ui.tick % 4 * 59
            yield None

    def pulse(device, direction, ms):
        assert ui.tick >= 2 and device is ui.device and 180 <= ms <= 900
        angle = math.radians(direction + 201. + GotoController.CONE_OFFSET + ui.error)
        distance = ms * ui.speed / 1000 + ui.coast
        x, z = ui.minimap.position
        pos = x + distance * math.sin(angle), z + distance * math.cos(angle)
        assert math.dist(pos, ENCOUNTER) >= 7.
        ui.minimap.position = pos
        ui.steps.append(pos)

    ui.loop.side_effect = frames
    monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1] if ui.tick < 1 else [])
    monkeypatch.setattr(gap, 'walk_pulse', pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [ui.row])
    board = monument.MonumentSquare(ui, spec)
    board._walk = Mock(side_effect=AssertionError('No unverified shortcut to the southern side'))
    yield ui, board, solve_t13_monument_square(spec)[0]
    board._walk.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'gate', 'lost_height', 'bar', 'wild', 'other', 'miss'])
def test_20389_rim_landing_turns_before_crossing_the_northern_strip(entry, monkeypatch, bad):
    ui, board, step = entry
    ui.minimap.position = (1001.01, 1375.16)
    height = step['box_pos'][2]
    assert not gap._northern_leg(board, ui.minimap.position, gap._NORTH[0], height)
    assert not gap._northern_leg(board, ui.minimap.position, gap._NORTHEAST[0], height)
    assert gap._northern_leg(board, ui.minimap.position, gap._RIM_ROUTE[0], height)
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: math.dist(p, gap._RIM_ROUTE[0]) < .2
    if bad == 'lost_height':
        ui.nav_height_here.return_value = None
    if bad == 'bar':
        monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1])
    if bad == 'wild':
        ui.field_kibo_plates.return_value = [1]
    if bad == 'other':
        ui.row.ocr_text = '按压'
    if bad == 'miss':
        ui.speed = 0.
    assert bool(board._pose(step, monument.START)) == (bad is None)
    if bad:
        ui.device.click.assert_not_called()
        if bad not in ('other', 'miss'):
            assert not ui.steps
    else:
        assert math.dist(ui.steps[0], gap._RIM_ROUTE[0]) < .4
        assert min(math.dist(p, ENCOUNTER) for p in ui.steps) > 7.
        ui.device.click.assert_called_once_with('start')


def test_original_saddle_stop_could_not_reach_the_interaction_without_leaving_the_safe_strip(entry):
    ui, board, step = entry
    assert math.dist(STOP, (1000.3, 1375.)) > 1.6
    assert math.dist((991.98, 1368.73), ENCOUNTER) < 5.65
    p = STOP
    for target in gap._NORTHEAST:
        assert gap._northern_leg(board, p, target, step['box_pos'][2])
        assert _floor(ui.nav_walk(101000).mesh, p) == pytest.approx(171.915, abs=.05)
        p = target
    assert math.dist(p, ENCOUNTER) > 7.5
    assert 1.4 < math.dist(p, step['box_pos'][:2]) < 2.35
    assert all(math.dist(p, tablet[:2]) > 3. for tablet in board.tablets[1:])


@pytest.mark.parametrize('error', [-5., 0., 5.])
@pytest.mark.parametrize('coast', [0., .15])
def test_two_clean_frames_before_the_first_pulse_and_two_exact_rows_before_entry(entry, error, coast):
    ui, board, step = entry
    ui.error, ui.coast = error, coast
    assert board._pose(step, monument.START)
    assert 5 <= len(ui.steps) <= 14
    assert min(math.dist(p, ENCOUNTER) for p in ui.steps) > 7.
    assert math.dist(ui.steps[-1], step['box_pos'][:2]) <= 2.35
    ui.device.click.assert_called_once_with('start')


@pytest.mark.parametrize('case', [
    'hit', 'lost_health', 'sustained', 'in_route', 'locked', 'mount', 'combat', 'wild', 'special',
    'gate', 'height', 'popup', 'unknown', 'old', 'ambiguous', 'single', 'wrong', 'drift', 'clock',
])
def test_never_use_a_damaged_or_uncertain_visit_as_a_start(entry, monkeypatch, case):
    ui, board, step = entry
    if case == 'hit':
        ui.hp_ratio.side_effect = lambda: .82 if ui.tick >= 1 else .831
    if case == 'lost_health':
        ui.hp_ratio.side_effect = lambda: .78 if ui.steps else .831
    if case == 'sustained':
        monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1])
    if case == 'in_route':
        monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1] if ui.steps or ui.tick < 1 else [])
    if case == 'locked':
        ui.is_field_locked_on.return_value = True
    if case == 'mount':
        ui.is_mounted.return_value = True
    if case == 'combat':
        ui.is_field_combat.return_value = True
    if case == 'wild':
        ui.field_kibo_plates.return_value = [object()]
    if case == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if case == 'gate':
        ui.nav_gate_at.return_value = True
    if case == 'height':
        ui.nav_height_here.return_value = 164.
    if case == 'popup':
        ui.appear.return_value = True
    if case == 'unknown':
        ui.row.ocr_text = '推动'
    if case == 'old':
        ui.loop.side_effect = lambda **kw: range(4)
    if case == 'ambiguous':
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [ui.row, ui.row])
    if case == 'single':
        rows = iter([[ui.row]])
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: next(rows, []))
    if case == 'wrong':
        ui.row.center = (810, 410)
    if case == 'drift':
        monkeypatch.setattr(gap, 'walk_pulse', lambda *_: setattr(ui.minimap, 'position', (991.98, 1368.73)))
    if case == 'clock':
        monkeypatch.setattr(gap, 'time', SimpleNamespace(monotonic=Mock(side_effect=[0., 4.1])))
    assert not board._pose(step, monument.START)
    ui.device.click.assert_not_called()
    if case in ('hit', 'locked', 'mount', 'sustained', 'combat', 'height', 'gate', 'wild', 'special', 'clock'):
        assert not ui.steps
    if case in ('lost_health', 'in_route'):
        assert len(ui.steps) == 1
        assert ui._mg_settle.call_args_list == [call(.45)]
