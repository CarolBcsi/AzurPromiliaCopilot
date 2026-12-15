"""Reproduce the stops beside a moved tablet with the real upper board mesh."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_corner as corner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk

STARTS = {20385: (117.25, 1223.39), 20386: (749.69, -147.12), 20388: (891.49, -9.74)}


@pytest.mark.parametrize('bad', [None, 'other', 'before', 'blocked', 'plate', 'different_tablet'])
def test_20388_western_stop_below_the_first_slide_uses_the_checked_bends(monkeypatch, bad):
    board, target, _ = _session(monkeypatch, 20388, bad)
    ui = board.ui
    ui.minimap.position = (891.39, -10.51) if bad != 'other' else (891.49, -11.19)
    ui.yaw = 349.
    if bad == 'before':
        board.raised.add(target)
    if bad == 'different_tablet':
        board.tablets = [p if p[0] < 900 else (906., -6., 245.78) for p in board.tablets]
    outcome = corner.approach_corner(board, target)
    if bad in ('other', 'before', 'different_tablet'):
        assert outcome is None
        corner.walk_pulse.assert_not_called()
    elif bad:
        assert outcome is False
        corner.walk_pulse.assert_called_once()
    else:
        assert outcome is True
        assert math.dist(ui.minimap.position, target[:2]) <= 2.35
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


def _session(monkeypatch, pl, bad=None, speed=1.3):
    spec = minigame_spec(pl)
    ui = Mock()
    board = monument.MonumentSquare(ui, spec)
    steps = solve_t13_monument_square(spec)
    if pl == 20388:
        board.raised.remove(steps[0]['pos'])
    slide = steps[0 if pl == 20385 else 1]
    moved = min(range(2), key=lambda i: math.dist(board.tablets[i][:2], slide['box_pos'][:2]))
    board.tablets[moved] = slide['to_pos']
    target = steps[2]['pos'] if pl == 20388 else slide['to_pos']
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
    ui.yaw = 118. if pl == 20385 else 102.
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, camera=ui.yaw, similarity=.95, inlier=.73)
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
        yaw = math.radians(direction + ui.yaw + GotoController.CONE_OFFSET)
        distance = ms * speed / 1000 if bad != 'blocked' else 0.
        x, y = ui.minimap.position
        ui.minimap.position = x + distance * math.sin(yaw), y + distance * math.cos(yaw)

    ui.loop.side_effect = frames
    monkeypatch.setattr(corner, 'walk_pulse', Mock(side_effect=pulse))
    return board, target, steps


@pytest.mark.parametrize('pl', [20385, 20386, 20388])
@pytest.mark.parametrize('speed', [1., 1.15, 1.3, 1.6])
def test_short_steps_reach_an_isolated_inspection_without_jumping(monkeypatch, pl, speed):
    board, target, _ = _session(monkeypatch, pl, speed=speed)
    assert corner.approach_corner(board, target) is True
    assert 1. <= math.dist(board.ui.minimap.position, target[:2]) <= 2.35
    assert 3 <= corner.walk_pulse.call_count <= 14
    board.ui._mg_move_to.assert_not_called()
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'gate', 'layer', 'protected', 'stalled'])
def test_003410_western_straight_replaces_a_redundant_pulse_only_on_a_clear_leg(monkeypatch, bad):
    board, target, _ = _session(monkeypatch, 20388)
    ui = board.ui
    ui.minimap.position = (891.46, -10.52)
    ui.yaw = 349.
    path = [(890.86, -11.24), (892.31, -12.15), (893.24, -12.07)]
    advance = corner.walk_pulse.side_effect
    sent = []

    def pulse(device, direction, ms):
        sent.append((direction, ms))
        if len(sent) <= len(path):
            ui.minimap.position = path[len(sent)-1]
            if len(sent) == 3:
                ui.yaw = 352.
                if bad == 'gate':
                    ui.nav_gate_at.side_effect = lambda plane, p: p == (895., -15.7)
                if bad == 'layer':
                    ui.nav_height_here.return_value = 233.98
                if bad == 'protected':
                    monkeypatch.setattr(corner, '_protected', lambda _: True)
            return
        if bad != 'stalled':
            advance(device, direction, ms)

    corner.walk_pulse.side_effect = pulse
    assert corner.approach_corner(board, target) is (bad is None)
    if bad not in (None, 'stalled'):
        assert len(sent) == 3
    else:
        heading = corner.bearing(path[-1], (895., -15.7)) - 352. - GotoController.CONE_OFFSET
        assert sent[3] == (pytest.approx(heading), 900)
        if bad == 'stalled':
            assert len(sent) == 4
        else:
            assert math.dist(ui.minimap.position, target[:2]) <= 2.35
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('point,expected', [
    ((893.24, -12.07), True), ((893.30, -12.12), True), ((893.40, -12.07), False),
    ((893.24, -11.91), False), ((893.42, -12.12), False),
])
def test_003410_only_the_middle_bend_on_the_measured_line(monkeypatch, point, expected):
    board, target, _ = _session(monkeypatch, 20388)
    _, route = corner._route(board, target)
    gap = math.dist(point, route[1])
    assert corner._past_bend(board, route[1:], point, gap) is expected
    assert not corner._past_bend(board, route, point, gap)
    board.raised.add(target)
    assert not corner._past_bend(board, route[1:], point, gap)


@pytest.mark.parametrize('pl', [20385, 20386, 20388])
@pytest.mark.parametrize('bad', ['layer', 'plate', 'popup', 'gate', 'inactive', 'combat', 'jump', 'blocked', 'frozen'])
def test_stop_after_a_single_interrupted_step(monkeypatch, pl, bad):
    board, target, _ = _session(monkeypatch, pl, bad)
    assert corner.approach_corner(board, target) is False
    assert corner.walk_pulse.call_count == int(bad != 'frozen')
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20385, 20386, 20388])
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
        corner.approach_corner.assert_called_once_with(board, target)
        assert board._inspect_object.called == reached
    else:
        # 10:11: the pulsed corner walk stalled. Switches are walked to with the navigator now.
        assert not board._toggle(target)
        corner.approach_corner.assert_not_called()
        assert board._walk.called
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('speed', [1., 1.15, 1.3, 1.6])
@pytest.mark.parametrize('yaw', [310., 355.])
def test_20385_inspect_first_slide_from_south_before_the_long_prompt_wait(monkeypatch, speed, yaw):
    board, box, steps = _session(monkeypatch, 20385, speed=speed)
    ui = board.ui
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    board._walk = Mock(return_value=True)
    board._row = Mock(side_effect=AssertionError)
    board._toggle = Mock(side_effect=AssertionError)
    assert not corner._clear(board, STARTS[20385], (118.5, 1221.39), box)
    ui.joystick.camera_turn.side_effect = lambda _: setattr(ui, 'yaw', yaw)
    rows = [SimpleNamespace(ocr_text='推动', center=(808, 364))]
    if yaw == 310.:
        rows.append(SimpleNamespace(ocr_text='637m', center=(937, 523)))
    read = Mock(return_value=rows)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', read)
    monkeypatch.setattr(corner.OCR_MONUMENT_PROGRESS, 'ocr_single_line', lambda _: '完成遗碑方阵修复石柱0/2')
    assert board._verify_landing(box, steps[1:])
    board._walk.assert_called_once_with(box, threshold=1.8)
    assert read.call_count == 2 and ui.joystick.camera_turn.call_count == 1
    assert math.dist(ui.minimap.position, corner.SOUTH_STANCE) <= .65
    assert corner._clear(board, ui.minimap.position, monument._WEST_CORNERS[0], box)
    assert steps[1]['pos'] in board.raised and not board.solved
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'lost', 'no_prompt', 'double', 'overlap', 'switch', 'off_center', 'wrong_count',
    'heading', 'camera_change', 'west_limit', 'drift', 'layer', 'gate', 'auto', 'bar', 'plate', 'popup', 'no_hud',
])
def test_20385_no_fallback_when_the_southern_view_is_inconclusive(monkeypatch, bad):
    board, box, steps = _session(monkeypatch, 20385)
    ui = board.ui
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    board._walk = Mock(return_value=True)
    board._row = Mock(side_effect=AssertionError)
    board._toggle = Mock(side_effect=AssertionError)

    def arrived(*args):
        ui.minimap.position = (118.74, 1221.52)
        ui.yaw = 355.2
        return True

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            ui.device.image[120:180, 400:468] = 50 if bad == 'frozen' else i * 75
            ui.frame = i
            if bad == 'heading':
                ui.yaw = 91.
            if i:
                if bad == 'lost':
                    ui.minimap.position = None
                if bad == 'west_limit':
                    # The last two old readings had a prompt, but they
                    # were .66–.67m from the verified return origin.
                    ui.minimap.position = (118.70, 1220.96)
                if bad == 'camera_change':
                    ui.yaw = 310.
                if bad == 'drift':
                    ui.minimap.position = (118.35, 1221.52)
                if bad == 'layer':
                    ui.nav_height_here.return_value = 243.3
                if bad == 'gate':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad == 'auto':
                    ui.is_auto_fighting.return_value = True
                if bad == 'bar':
                    monkeypatch.setattr(corner, 'enemy_bars', lambda _: [1])
                if bad == 'plate':
                    monkeypatch.setattr(corner, '_close_plate', lambda _: True)
                if bad == 'popup':
                    ui.appear.return_value = True
                if bad == 'no_hud':
                    board._active.return_value = False
            yield

    def rows(_):
        hit = SimpleNamespace(ocr_text='推动', center=(808, 364))
        if ui.frame:
            if bad == 'no_prompt':
                return []
            if bad == 'double':
                return [hit, hit]
            if bad == 'overlap':
                return [hit, SimpleNamespace(ocr_text='按压', center=(809, 390))]
            if bad == 'switch':
                hit.ocr_text = '按压'
            if bad == 'off_center':
                hit.center = (808, 340)
        return [hit]

    ui.loop.side_effect = frames
    monkeypatch.setattr(corner, 'approach_corner', arrived)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(corner.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'wrong_count' else '0/2')
    assert not board._verify_landing(box, steps[1:])
    board._walk.assert_called_once_with(box, threshold=1.8)
    corner.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('case', ['jp', 'other', 'solved', 'lowered', 'shifted', 'wrong_tablet'])
def test_20385_only_the_measured_first_landing_can_start_the_detour(monkeypatch, case):
    board, box, steps = _session(monkeypatch, 20385 if case != 'other' else 20386)
    if case == 'jp':
        monkeypatch.setattr(corner, 'game_lang', lambda: 'jp')
    if case == 'solved':
        board.solved = 1
    if case == 'lowered':
        board.raised.remove(steps[1]['pos'])
    if case == 'shifted':
        board.ui.minimap.position = (115.43, 1220.12)
    if case == 'wrong_tablet':
        board.tablets.remove(box)
        board.tablets.append(steps[0]['box_pos'])
    assert corner.verify_south(board, box) is None
    corner.walk_pulse.assert_not_called()
    board.ui.joystick.camera_turn.assert_not_called()
    board.ui.device.click.assert_not_called()


def test_20385_lost_navigation_on_a_supported_device_stops_the_detour(monkeypatch):
    board, box, steps = _session(monkeypatch, 20385)
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    board.ui._has_nav_context.return_value = False
    board._walk = Mock(return_value=True)
    board._row = Mock(side_effect=AssertionError)
    assert not board._verify_landing(box, steps[1:])
    board._walk.assert_called_once_with(box, threshold=1.8)
    corner.walk_pulse.assert_not_called()
    board.ui.joystick.camera_turn.assert_not_called()
    board.ui.device.click.assert_not_called()
