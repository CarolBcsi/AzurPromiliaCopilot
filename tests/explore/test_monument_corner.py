"""Reproduce the two stops beside the first moved tablet, with the real upper board mesh."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_corner as corner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk

STARTS = {20386: (749.69, -147.12), 20388: (891.49, -9.74)}


def _session(monkeypatch, pl, bad=None, speed=1.3):
    spec = minigame_spec(pl)
    ui = Mock()
    board = monument.MonumentSquare(ui, spec)
    steps = solve_t13_monument_square(spec)
    if pl == 20388:
        board.raised.remove(steps[0]['pos'])
    slide = steps[1]
    moved = min(range(2), key=lambda i: math.dist(board.tablets[i][:2], slide['box_pos'][:2]))
    board.tablets[moved] = slide['to_pos']
    target = slide['to_pos'] if pl == 20386 else steps[2]['pos']
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.appear.return_value = False
    ui.nav_height_here.return_value = target[2]
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_walk.side_effect = load_walk
    board._active = Mock(return_value=True)
    ui.minimap.position = STARTS[pl]
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, camera=102., similarity=.95, inlier=.73)
    monkeypatch.setattr(corner, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(corner, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(corner, '_close_plate', lambda _: False)
    monkeypatch.setattr(corner, '_protected', lambda _: False)

    def frames(**kw):
        for i in range(50):
            ui.device.image[120:180, 400:468] = 50 if bad == 'frozen' else 70 * (i % 3)
            if i == 2:
                if bad == 'layer':
                    ui.nav_height_here.return_value = target[2] - 11.
                if bad == 'plate':
                    monkeypatch.setattr(corner, '_protected', lambda _: True)
                if bad == 'popup':
                    ui.appear.return_value = True
                if bad == 'gate':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad == 'inactive':
                    board._active.return_value = False
                if bad == 'combat':
                    ui.is_field_combat.return_value = True
                if bad == 'jump':
                    ui.minimap.position = STARTS[pl][0] + 4., STARTS[pl][1]
            yield

    def pulse(device, direction, ms):
        assert 180 <= ms <= 900
        yaw = math.radians(direction + 102. + GotoController.CONE_OFFSET)
        distance = ms * speed / 1000 if bad != 'blocked' else 0.
        x, y = ui.minimap.position
        ui.minimap.position = x + distance * math.sin(yaw), y + distance * math.cos(yaw)

    ui.loop.side_effect = frames
    monkeypatch.setattr(corner, 'walk_pulse', Mock(side_effect=pulse))
    return board, target, steps


@pytest.mark.parametrize('pl', [20386, 20388])
@pytest.mark.parametrize('speed', [1., 1.15, 1.3, 1.6])
def test_short_steps_reach_an_isolated_inspection_without_jumping(monkeypatch, pl, speed):
    board, target, _ = _session(monkeypatch, pl, speed=speed)
    assert corner.approach_corner(board, target) is True
    assert 1. <= math.dist(board.ui.minimap.position, target[:2]) <= 2.35
    assert 3 <= corner.walk_pulse.call_count <= 14
    board.ui._mg_move_to.assert_not_called()
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20386, 20388])
@pytest.mark.parametrize('bad', ['layer', 'plate', 'popup', 'gate', 'inactive', 'combat', 'jump', 'blocked', 'frozen'])
def test_stop_after_a_single_interrupted_step(monkeypatch, pl, bad):
    board, target, _ = _session(monkeypatch, pl, bad)
    assert corner.approach_corner(board, target) is False
    assert corner.walk_pulse.call_count == int(bad != 'frozen')
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20386, 20388])
def test_departure_must_not_cross_the_stone_or_run_on_the_wrong_board(monkeypatch, pl):
    board, target, _ = _session(monkeypatch, pl)
    box, _ = corner._route(board, target)
    here = STARTS[pl]
    past = tuple(3 * b - 2 * h for b, h in zip(box, here))
    assert not corner._clear(board, here, past, box)
    monkeypatch.setattr(corner, 'game_lang', lambda: 'jp')
    assert corner.approach_corner(board, target) is None
    corner.walk_pulse.assert_not_called()


@pytest.mark.parametrize('pl', [20386, 20388])
@pytest.mark.parametrize('reached', [True, False])
def test_integration_uses_original_prompt_checks_and_no_fallback(monkeypatch, pl, reached):
    board, target, steps = _session(monkeypatch, pl)
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(corner, 'approach_corner', Mock(return_value=reached))
    board._inspect_object = Mock(return_value=False)
    board._row = Mock(return_value=False)
    board._walk = Mock(return_value=True)
    if pl == 20386:
        assert not board._verify_landing(target, steps[2:])
        board._walk.assert_called_once_with(target, threshold=1.8)
    else:
        assert not board._toggle(target)
        board._walk.assert_not_called()
    corner.approach_corner.assert_called_once_with(board, target)
    assert board._inspect_object.called == reached
    board.ui.device.click.assert_not_called()
