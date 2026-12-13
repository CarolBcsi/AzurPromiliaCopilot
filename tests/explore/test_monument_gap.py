"""Reproduce the 4cm distance margin between the last two tablets in PL20388."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_gap, runner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk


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
