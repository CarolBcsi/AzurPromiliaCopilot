"""Reproduce the two sides of the PL20386 third push at 00:36:08 and 00:36:28."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from module.base.button import get_button
from tasks.explore.minigames import monument, monument_third as third, runner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED

START = (752.40, -158.02)
END = (752.22, -157.03)


def _session(monkeypatch, clock, bad=None, end=END):
    ui = Mock()
    spec = minigame_spec(20386)
    board = monument.MonumentSquare(ui, spec)
    plan = solve_t13_monument_square(spec)
    board.tablets[1] = plan[1]['to_pos']
    board._active = Mock(return_value=True)
    ui.is_in_main.return_value = ui._has_nav_context.return_value = ui.is_hp_bar.return_value = True
    ui.appear.return_value = ui.is_world_dead.return_value = ui.is_field_locked_on.return_value = False
    ui.is_field_combat.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.joystick.is_down = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.hp_ratio.return_value = 1.
    ui.nav_height_here.return_value = 237.21
    ui.nav_walk.side_effect = load_walk
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_gate_at.return_value = False
    ui.minimap.position = START
    ui.camera_set.return_value = True
    ui.minimap.result.position = START
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=101000,
        camera=310. if bad == 'camera' else 340.4, similarity=.92, inlier=.57)
    board._walk = Mock(return_value=True)
    board._row = Mock(side_effect=AssertionError)
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(third, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(third, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    monkeypatch.setattr(third, 'walk_pulse', Mock())

    def frames(**kw):
        for ui.i in range(3 if bad == 'single' else 4):
            clock.tick(3. if bad == 'gap' and ui.i == 3 else .6)
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            if bad != 'no_star':
                ui.device.image[217:249, 880:912] = get_button(MG_NEST_DISTANCE_STAR).templates[0].image
            ui.device.image[200:280, 400:480] = 50 if bad == 'frozen' else ui.i * 55
            if ui.i == 2:
                ui.minimap.position = START if bad == 'stuck' else end
            if ui.i == 3:
                if bad == 'west':
                    ui.minimap.position = (751.41, -157.2)
                if bad == 'side':
                    ui.minimap.position = (753.08, -156.39)
                if bad == 'inside':
                    ui.minimap.position = (752.40, -156.44)
                if bad == 'locked':
                    ui.is_field_locked_on.return_value = True
                if bad == 'low_hp':
                    ui.hp_ratio.return_value = .7
                if bad == 'lost':
                    board._active.return_value = False
                if bad == 'battle':
                    ui.is_field_combat.return_value = True
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if bad == 'layer':
                    ui.nav_height_here.return_value = 236.2
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
            yield

    ui.loop.side_effect = frames

    def rows(image):
        pin = SimpleNamespace(ocr_text='1214m' if ui.i >= 2 else '1215m', score=.99, center=(897, 266))
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.99, button=f'row{ui.i}')
        if bad == 'wrong_pin':
            pin.ocr_text = '1217m'
        if ui.i < 2:
            return [pin, action] if bad == 'old' else [pin]
        if bad == 'mixed' and ui.i == 3:
            action.ocr_text = '按压'
        if bad == 'weak':
            action.score = .7
        if bad == 'late':
            clock.tick(1.4)
        if bad == 'stale':
            ui.device.image = image.copy()
        return [action, action, pin] if bad == 'extra' else [pin] if bad == 'empty' else [action, pin]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(third.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'count' else '完成遗碑方阵修复石柱0/2')
    return board, plan


@pytest.mark.parametrize('point', [END, (752.17, -157.42), (752.21, -157.56)])
def test_003608_one_short_input_then_two_fresh_rows(monkeypatch, clock, point):
    board, plan = _session(monkeypatch, clock, end=point)
    ui = board.ui
    assert not monument.push_aligned(START, plan[2])
    assert board._pose(plan[2], monument.PUSH)
    heading = third.bearing(START, third._END) - 340.4 - third.GotoController.CONE_OFFSET
    third.walk_pulse.assert_called_once_with(ui.device, pytest.approx(heading), 320)
    ui.device.click.assert_called_once_with('row3')
    assert math.dist(point, plan[2]['box_pos'][:2]) >= 1.4
    assert board.solved == 0 and board.tablets[1] == plan[1]['to_pos']
    ui.field_fight.assert_not_called()
    ui.joystick.jump.assert_not_called()


@pytest.mark.parametrize('bad', [
    'wall', 'global', 'camera', 'single', 'gap', 'no_star', 'frozen', 'stuck', 'west', 'side', 'inside',
    'locked', 'low_hp', 'lost', 'battle', 'plate', 'special', 'layer', 'gate', 'wrong_pin', 'old', 'mixed',
    'weak', 'late', 'stale', 'extra', 'empty', 'count',
])
def test_003628_no_push_or_fallback_on_an_unverified_stop(monkeypatch, clock, bad):
    board, plan = _session(monkeypatch, clock, bad)
    assert not board._pose(plan[2], monument.PUSH)
    assert third.walk_pulse.call_count == int(bad not in (
        'wall', 'global', 'camera', 'no_star', 'wrong_pin', 'old', 'count', 'frozen'))
    board._walk.assert_called_once()
    board.ui.device.click.assert_not_called()
    board.ui.joystick.jump.assert_not_called()
    board.ui.field_fight.assert_not_called()


def test_003628_slide_still_requires_the_ordinary_progress_check(monkeypatch, clock):
    board, plan = _session(monkeypatch, clock)
    board.tablets = monument.MonumentSquare(board.ui, board.spec).tablets
    original = board._pose
    board._pose = lambda step, actions: original(step, actions) if step == plan[2] else True
    board._verify_landing = Mock(return_value=True)
    board._check_slide = Mock(side_effect=[True, True, False])
    monkeypatch.setattr('tasks.explore.minigames.monument_east.push_second', lambda *args: True)
    assert board.run(plan) == FAILED
    board._check_slide.assert_called_with(plan[2])
    board.ui.device.click.assert_called_once_with('row3')
    assert plan[2]['to_pos'] not in board.tablets and not board.solved
