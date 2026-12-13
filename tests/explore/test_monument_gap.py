"""Confirm the approach to a narrow entrance and the last two tablets in PL20388."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_gap, runner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('bad', [
    None, 'hp', 'no_row', 'ambiguous', 'wild', 'battle', 'gate', 'frozen', 'wrong_layer', 'unknown',
    'drift', 'stalled', 'bad_cone', 'global',
])
def test_20389_from_route_stop_only_the_isolated_north_approach_is_allowed(monkeypatch, bad):
    from tasks.map.control.waypoint import GotoController

    spec = minigame_spec(20389)
    step = solve_t13_monument_square(spec)[0]
    ui = Mock()
    ui.nav_walk.side_effect = load_walk
    ui.minimap.position = (1000.3, 1375.)
    ui.nav_height_here.return_value = 164. if bad == 'wrong_layer' else 171.91
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.nav_gate_at.return_value = False
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui._has_nav_context.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.FLEE_HP = .4
    ui.hp_ratio.side_effect = lambda: .82 if bad == 'hp' and ui.step >= 2 else .9
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.step >= 2 else []
    board = monument.MonumentSquare(ui, spec)
    board._walk = Mock(side_effect=AssertionError)
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(monument_gap, 'enemy_bars', lambda _: [1] if bad == 'battle' and ui.step >= 2 else [])

    def frames(**kw):
        for ui.step in range(42):
            ui.device.image = np.full((720, 1280, 3), 1 if bad == 'frozen' else ui.step % 4 * 39, np.uint8)
            yield

    def pulse(device, direction, ms):
        assert 180 <= ms <= 900
        x, y = ui.minimap.position
        r = math.radians(direction + 51. + GotoController.CONE_OFFSET)
        arc = ms * 1.3 / 1000.
        if bad == 'drift':
            ui.minimap.position = (991.93, 1368.35)
        elif bad != 'stalled':
            ui.minimap.position = x + arc * math.sin(r), y + arc * math.cos(r)
            assert math.dist(ui.minimap.position, (988.9, 1364.)) >= 7.

    def read(_):
        if bad == 'no_row':
            return []
        text = '推动' if bad == 'unknown' else '开启玩法'
        return [SimpleNamespace(ocr_text=text, center=(823, 364), button='start')] * (2 if bad == 'ambiguous' else 1)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=101000, camera=None if bad == 'bad_cone' else 51.,
        similarity=.92, inlier=.82)
    monkeypatch.setattr(monument_gap, 'walk_pulse', pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    assert board._pose(step, monument.START) is (bad is None)
    if bad is None:
        ui.device.click.assert_called_once_with('start')
        assert math.dist(ui.minimap.position, step['box_pos'][:2]) <= 2.35
    else:
        ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
    board._walk.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'south', 'hp', 'no_row', 'ambiguous', 'wild', 'battle', 'gate', 'frozen', 'wrong_layer', 'unknown',
])
def test_20389_start_from_east_never_enters_the_southern_gap(monkeypatch, bad):
    spec = minigame_spec(20389)
    step = solve_t13_monument_square(spec)[0]
    ui = Mock()
    ui.nav_walk.side_effect = load_walk
    ui.minimap.position = (992.67, 1369.27)
    ui.nav_height_here.return_value = 164. if bad == 'wrong_layer' else 171.91
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.nav_gate_at.return_value = False
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui._has_nav_context.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.FLEE_HP = .4
    ui.hp_ratio.side_effect = lambda: .82 if bad == 'hp' and ui.step >= 2 else .9
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.step >= 2 else []
    board = monument.MonumentSquare(ui, spec)
    board._walk = Mock()
    monkeypatch.setattr(monument_gap, 'enemy_bars', lambda _: [1] if bad == 'battle' and ui.step >= 2 else [])

    def frames(**kw):
        for ui.step in range(5):
            ui.device.image = np.full((720, 1280, 3), 1 if bad == 'frozen' else ui.step * 36, np.uint8)
            yield

    def locate(*a, **k):
        if board._walk.called:
            ui.minimap.position = (991.04, 1368.50) if bad == 'south' else (991.7, 1370.6)
        return SimpleNamespace(position=ui.minimap.position, local=True, plane=101000, similarity=.925, inlier=.82)

    def read(_):
        if not board._walk.called or bad == 'no_row':
            return []
        text = '推动' if bad == 'unknown' else '开启玩法'
        return [SimpleNamespace(ocr_text=text, center=(823, 364), button='start')] * (2 if bad == 'ambiguous' else 1)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    assert monument_gap.start_from_east(board, step) is (bad is None)
    if bad not in ('gate', 'wrong_layer', 'frozen'):
        board._walk.assert_called_once_with((991.7, 1370.6, 171.88), threshold=.45)
    else:
        board._walk.assert_not_called()
    if bad is None:
        ui.device.click.assert_called_once_with('start')
    else:
        ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'wrong_goal', 'frozen', 'gate', 'different_floor', 'wrong_progress', 'multiple', 'overlay',
    'shifted', 'no_split', 'dropped', 'missing_row', 'camera', 'wrong_board', 'jp', 'post_combat',
])
def test_20388_last_push_requires_measured_separation_after_the_step(monkeypatch, bad):
    spec = minigame_spec(20388)
    step = solve_t13_monument_square(spec)[-1]
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = False
    ui.nav_height_here.return_value = 234.8 if bad == 'different_floor' else 245.22
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.appear.side_effect = lambda button, **kw: button != monument.POPUP_CONFIRM or bad == 'overlay'
    board = monument.MonumentSquare(ui, spec)
    board.solved = 1
    board.tablets = [step['box_pos'], (907.143, -14.02, 245.22)]
    if bad == 'wrong_goal':
        board.goals.clear()
    if bad == 'wrong_board':
        board.spec = minigame_spec(20389)
    monkeypatch.setattr(monument, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    stepper = Mock()
    monkeypatch.setattr(monument_gap, 'walk_pulse', stepper)
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '0/2' if bad == 'wrong_progress' else '1/2')
    ui.is_field_combat.side_effect = lambda: stepper.called and bad == 'post_combat'
    frame = np.zeros((720, 1280, 3), np.uint8)
    seen = []

    def frames(**kw):
        for i in range(5):
            ui.device.image = frame.copy()
            if bad != 'frozen':
                ui.device.image[160:200, 320:350] = 45 * i
            yield

    def read(*a, **k):
        row = SimpleNamespace(ocr_text='推动', center=(809, 364), button='push')
        seen.append(stepper.called)
        if stepper.called and bad == 'missing_row':
            return []
        return [row] * (2 if bad == 'multiple' else 1)

    def locate(*a, **kw):
        pos = (905.45, -13.82)
        if stepper.called and bad != 'no_split':
            pos = (905.29, -14.) if bad != 'shifted' else (904.98, -14.40)
        return SimpleNamespace(position=pos, camera=275. if bad == 'camera' else 254.,
                               local=not (bad == 'dropped' and stepper.called), plane=spec.plane,
                               similarity=.975, inlier=.66)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    assert board._row(monument.PUSH, click=True, push=step) == (bad is None)
    assert stepper.call_count == int(bad in (None, 'no_split', 'shifted', 'dropped', 'missing_row', 'post_combat'))
    if bad is None:
        assert seen == [False, False, True, True]
        assert stepper.call_args.args[2] == 135
        ui.device.click.assert_called_once_with('push')
    else:
        ui.device.click.assert_not_called()
