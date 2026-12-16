"""Replay PL20386's first release and require the second tablet to be isolated before a tap."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_corner, monument_east as east, runner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED


def _session(monkeypatch, start=east.STARTS[0], speed=1.3, bad=None):
    ui = Mock()
    spec = minigame_spec(20386)
    board = monument.MonumentSquare(ui, spec)
    plan = solve_t13_monument_square(spec)
    board.tablets[1] = plan[0]['to_pos']
    first, second = plan[:2]
    ui.appear.return_value = ui.is_field_locked_on.return_value = False
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_height_here.return_value = 237.21
    ui.minimap.position = start
    ui.camera = 343.5
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    board._active = Mock(return_value=True)
    board._walk = board._row = Mock(side_effect=AssertionError)
    ui.history = [start]
    ui.index = ui.aim_reads = 0
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(east, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(east, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(monument_corner, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(monument_corner, '_close_plate', lambda _: False)

    def frames(**kw):
        for ui.index in range(32):
            clock.now += .7
            ui.device.image[120:180, 400:480] = 60 * (ui.index % 3)
            if ui.joystick.camera_turn.called:
                ui.aim_reads += 1
                if ui.aim_reads == 2:
                    if bad == 'single':
                        return
                    if bad == 'gap':
                        clock.now += 3.
                    if bad == 'drift':
                        ui.minimap.position = (754.73, -143.91)
                    if bad == 'popup':
                        ui.appear.return_value = True
                    if bad == 'combat':
                        ui.is_combo.return_value = True
                    if bad == 'wild':
                        ui.field_kibo_plates.return_value = [1]
                    if bad == 'special':
                        ui.field_special_kibo.return_value = 'rare'
                    if bad == 'lost':
                        ui.camera = None
                    if bad == 'closed':
                        board._active.return_value = False
                if bad == 'frozen':
                    ui.device.image[120:180, 400:480] = 100
                if bad == 'gap' and ui.aim_reads > 2:
                    return
            ui.device.click.assert_not_called()
            yield

    def fix(*args, **kw):
        return SimpleNamespace(position=ui.minimap.position, camera=ui.camera, local=bad != 'global',
                               plane=101000, similarity=.96, inlier=.61)

    def pulse(device, direction, ms):
        assert 180 <= ms <= 900
        if bad == 'stuck':
            return
        yaw = math.radians(direction + ui.camera + east.GotoController.CONE_OFFSET)
        gap = ms * speed / 1000
        x, y = ui.minimap.position
        ui.minimap.position = x + gap * math.sin(yaw), y + gap * math.cos(yaw)
        ui.history.append(ui.minimap.position)

    def turn(delta):
        assert delta < 0 and not ui.device.click.called
        if bad != 'unturned':
            ui.camera = 246.

    def rows(image):
        waypoint = SimpleNamespace(ocr_text='1207m', center=(856, 265))
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.99, button=f'row{ui.index}')
        if bad == 'origin_prompt' and ui.index == 0:
            return [action]
        if bad == 'unknown':
            waypoint.ocr_text = '重新挑战'
        if bad == 'off_pin':
            waypoint.center = (813, 496)
        if ui.aim_reads == 0:
            return [waypoint]
        if bad == 'late':
            clock.now += 1.4
        if bad == 'extra':
            return [action, waypoint, action]
        if bad == 'other':
            action.ocr_text = '按压'
        if bad == 'weak':
            action.score = .7
        if bad == 'shift':
            action.center = (808, 390)
        return [action]

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    ui.joystick.camera_turn.side_effect = turn
    monkeypatch.setattr(east, 'walk_pulse', Mock(side_effect=pulse))
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(east.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'wrong_count' else '0/2')
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'height':
        ui.nav_height_here.return_value = 229.
    return board, first, second


@pytest.mark.parametrize('start', [*east.STARTS, (755.62, -149.76)])
@pytest.mark.parametrize('speed', [1., 1.15, 1.3, 1.6])
def test_20386_short_steps_on_measured_mesh_and_single_new_push(monkeypatch, start, speed):
    board, first, second = _session(monkeypatch, start, speed)
    assert east.push_second(board, first, second) is True
    ui = board.ui
    assert ui.aim_reads == 2
    ui.device.click.assert_called_once_with(f'row{ui.index}')
    assert 4 <= east.walk_pulse.call_count <= 9
    for a, b in zip(ui.history, ui.history[1:]):
        for n in range(21):
            p = tuple(u + (v-u) * n / 20 for u, v in zip(a, b))
            assert min(math.dist(p, q[:2]) for q in (*board.tablets, first['box_pos'])) >= 1.4
    assert math.dist(ui.minimap.position, first['box_pos'][:2]) > 2.8
    assert math.dist(ui.minimap.position, east.STANCE) <= .55
    assert monument.push_aligned(ui.minimap.position, second)
    assert not board.solved
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'no_row', 'single_before', 'single', 'mixed', 'gap', 'late', 'frozen', 'special', 'locked', 'changed',
    'closed', 'terrain', 'gate', 'height', 'other_floor', 'stale', 'drift', 'jam', 'too_close',
])
def test_234305_two_push_rows_at_outer_stance_stop_before_the_extra_pulse(monkeypatch, bad):
    board, first, second = _session(monkeypatch, (755.74, -149.77), bad=bad)
    ui = board.ui
    ui.camera = 345.5
    positions = [(757.2, -149.53), (757.23, -148.13), (756.53, -147.25),
                 (756.54, -145.69), (756.35, -144.84)]
    if bad == 'too_close':
        positions[-1] = (754.97, -144.79)
    edge_reads = []

    def pulse(device, direction, ms):
        assert not ui.device.click.called and not ui.joystick.camera_turn.called
        assert 180 <= ms <= 900
        # A sixth step reached (754.97,-144.79), just 1.01 m from the stone.
        ui.minimap.position = positions[len(ui.history)-1]
        ui.history.append(ui.minimap.position)
        if ui.minimap.position == positions[-1]:
            ui.camera = 347.5
            if bad == 'locked':
                ui.is_field_locked_on.return_value = True
            if bad == 'terrain':
                ui.nav_flight_clear_of_gates.return_value = False
            if bad == 'gate':
                ui.nav_gate_at.side_effect = lambda plane, p: p == east.CORNERS[-1]
            if bad == 'late':
                tick = east.time.monotonic

                def slow_check(*args):
                    if ui.aim_reads:
                        monkeypatch.setattr(east.time, 'monotonic', lambda: tick() + 1.4)
                    return True

                ui.nav_flight_clear_of_gates.side_effect = slow_check
            if bad == 'other_floor':
                monkeypatch.setattr(east, '_floor', lambda mesh, p: 229.)

    def rows(image):
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.999, button=f'row{ui.index}')
        if len(ui.history) < 5:
            return [SimpleNamespace(ocr_text='1207m', center=(856, 265))]
        if len(ui.history) == 5:
            return [SimpleNamespace(ocr_text='1203m', center=(841, 265)), action]
        if ui.aim_reads:
            if bad == 'mixed' and ui.aim_reads == 2:
                action.ocr_text = '按压'
            if bad == 'stale':
                ui.device.image = image.copy()
            return [action]
        edge_reads.append(ui.index)
        if bad == 'no_row' or (bad == 'single_before' and len(edge_reads) > 1):
            return []
        return [SimpleNamespace(ocr_text='1202m', center=(841, 265)), action]

    def progress(_):
        return '1/2' if bad == 'changed' and ui.aim_reads else '完成遗碑方阵修复石柱0/2'

    if bad == 'jam':
        ui.joystick.camera_turn.side_effect = None
    monkeypatch.setattr(east, 'walk_pulse', Mock(side_effect=pulse))
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(east.OCR_MONUMENT_PROGRESS, 'ocr_single_line', progress)
    assert east.push_second(board, first, second) is (bad is None)
    if bad:
        ui.device.click.assert_not_called()
        if bad in ('no_row', 'single_before', 'terrain', 'gate', 'locked', 'other_floor', 'too_close'):
            ui.joystick.camera_turn.assert_not_called()
    else:
        assert len(edge_reads) == 2 and ui.aim_reads == 2
        assert east.walk_pulse.call_count == len(positions) and ui.history[1:] == positions
        ui.joystick.camera_turn.assert_called_once()
        ui.device.click.assert_called_once_with(f'row{ui.index}')
    assert not board.solved and second['box_pos'] in board.tablets
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.joystick.jump.assert_not_called()


@pytest.mark.parametrize('point, expected', [
    ((756.35, -144.84), True), ((756.43, -144.86), True),
    ((756.35, -145.), False), ((756.46, -144.84), False), ((754.97, -144.79), False),
])
def test_234305_outer_stance_requires_both_reach_and_axis(monkeypatch, point, expected):
    board, first, second = _session(monkeypatch)
    assert east._at_stance(board, second, first['box_pos'], point) is expected


@pytest.mark.parametrize('bad', [
    'single', 'gap', 'drift', 'popup', 'combat', 'wild', 'special', 'lost', 'closed', 'frozen', 'global',
    'stuck', 'unturned', 'origin_prompt', 'unknown', 'off_pin', 'late', 'extra', 'other', 'weak', 'shift',
    'wrong_count', 'gate', 'height',
])
def test_20386_ambiguous_second_side_never_pushes_or_jumps(monkeypatch, bad):
    board, first, second = _session(monkeypatch, bad=bad)
    assert east.push_second(board, first, second) is False
    if bad in ('global', 'origin_prompt', 'unknown', 'off_pin', 'wrong_count', 'gate', 'height'):
        east.walk_pulse.assert_not_called()
    board.ui.device.click.assert_not_called()
    board.ui._mg_move_to.assert_not_called()
    board.ui.joystick.jump.assert_not_called()
    board.ui.field_fight.assert_not_called()


@pytest.mark.parametrize('issue', ['other', 'old', 'wrong_target', 'no_nav', 'raised', 'solved', 'jp', 'shifted'])
def test_scope_is_limited_to_the_first_verified_release(monkeypatch, issue):
    board, first, second = _session(monkeypatch)
    if issue == 'other':
        board.spec = minigame_spec(20385)
    if issue == 'old':
        board.tablets[1] = first['box_pos']
    if issue == 'wrong_target':
        second = dict(second, to_pos=first['box_pos'])
    if issue == 'no_nav':
        board.ui._has_nav_context.return_value = False
    if issue == 'raised':
        board.raised.add(second['to_pos'])
    if issue == 'solved':
        board.solved = 1
    if issue == 'jp':
        monkeypatch.setattr(east, 'game_lang', lambda: 'jp')
    if issue == 'shifted':
        board.ui.minimap.position = (754.7, -143.18)
    expected = None if issue in ('other', 'wrong_target', 'jp', 'shifted') else False
    assert east.push_second(board, first, second) is expected
    board.ui.device.click.assert_not_called()
    east.walk_pulse.assert_not_called()


@pytest.mark.parametrize('case', ['first_failed', 'blocked', 'pushed', 'fallback'])
def test_20386_main_loop_rechecks_the_slide_and_retains_landing_validation(monkeypatch, case):
    board, _, _ = _session(monkeypatch)
    plan = solve_t13_monument_square(board.spec)
    board.tablets = monument.MonumentSquare(board.ui, board.spec).tablets
    board._pose = Mock(return_value=True)
    board._check_slide = Mock(return_value=case != 'first_failed')
    board._verify_landing = Mock(return_value=False)
    probe = Mock(return_value={'blocked': False, 'fallback': None}.get(case, True))
    monkeypatch.setattr(east, 'push_second', probe)
    assert board.run(plan) == FAILED
    assert probe.call_count == int(case != 'first_failed')
    # 05:33:16: an unverified landing no longer ends the plan; the remaining pushes check their own rows.
    # The start and every push of the plan; the fallback probe adds one more pose.
    expected = {'first_failed': 2, 'blocked': 2, 'pushed': len(plan), 'fallback': len(plan) + 1}
    assert board._pose.call_count == expected[case]
    if case in ('pushed', 'fallback'):
        board._verify_landing.assert_any_call(plan[1]['to_pos'], plan[2:])
    else:
        board._verify_landing.assert_not_called()
    board.ui.device.click.assert_not_called()
