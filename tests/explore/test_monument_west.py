"""PL20386's fourth push must not walk through the tablet moved by the third."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import monument, monument_west
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk


def _board(monkeypatch, start=(753.1, -157.3)):
    spec = minigame_spec(20386)
    plan = solve_t13_monument_square(spec)
    ui = Mock()
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.is_field_combat.return_value = False
    ui.appear.side_effect = lambda button, **kw: button != monument.POPUP_CONFIRM
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 237.3
    ui.nav_flight_clear_of_gates.return_value = True
    ui.minimap.position = start
    ui.loop.side_effect = lambda **kwargs: range(2)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, similarity=.96, inlier=.72)
    board = monument.MonumentSquare(ui, spec)
    for step in plan[:3]:
        i = min(range(2), key=lambda j: math.dist(board.tablets[j][:2], step['box_pos'][:2]))
        board.tablets[i] = step['to_pos']
    monkeypatch.setattr(monument_west, 'game_lang', lambda: 'cn')

    def walk(point, threshold):
        ui.minimap.position = point[:2]
        return True

    board._walk = Mock(side_effect=walk)
    return board, plan


@pytest.mark.parametrize('start', [(752.4, -157.4), (753.1, -157.3)])
def test_20386_real_ground_clears_both_moved_tablets(monkeypatch, start):
    board, plan = _board(monkeypatch, start)
    obstacle = plan[2]['to_pos']
    old = monument.approach_flank((753.1, -157.3), plan[3])
    assert math.dist(old[:2], obstacle[:2]) < .5
    assert monument_west.approach_fourth(board, plan[3]) is True
    pts = [call.args[0][:2] for call in board._walk.call_args_list]
    assert pts == list(monument_west.WEST_PATH)
    for a, b in zip([start, *pts], [*pts, plan[3]['stand_pos'][:2]]):
        for i in range(31):
            pos = tuple(u + (v - u) * i / 30 for u, v in zip(a, b))
            assert min(math.dist(pos, t[:2]) for t in board.tablets) >= 1.7
    board.ui.device.click.assert_not_called()
    board.ui.joystick.camera_turn.assert_not_called()


@pytest.mark.parametrize('bad', [
    'wrong_layer', 'wall', 'water', 'detour', 'single', 'global', 'plane', 'combat', 'inactive', 'popup',
    'occupied', 'old_tablet', 'no_nav', 'overshoot', 'cross_tablet', 'fly',
])
def test_20386_unverified_corner_must_not_fall_back_to_the_blocked_leg(monkeypatch, bad):
    board, plan = _board(monkeypatch)
    ui = board.ui
    walk = load_walk(101000)
    if bad == 'wrong_layer':
        ui.nav_height_here.return_value = 229.
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'water':
        monkeypatch.setattr(walk, 'line', lambda *args: SimpleNamespace(water=True))
    if bad == 'detour':
        monkeypatch.setattr(walk.mesh, 'route', lambda *a, **kw: SimpleNamespace(status='no_route'))
    if bad == 'single':
        ui.loop.side_effect = lambda **kw: range(1)
    if bad in ('global', 'plane'):
        ui.minimap.update.side_effect = lambda *a, **kw: SimpleNamespace(
            local=bad != 'global', plane=100000, position=ui.minimap.position, similarity=.95, inlier=.7)
    if bad == 'combat':
        ui.is_field_combat.return_value = True
    if bad == 'inactive':
        ui.appear.side_effect = lambda *a, **kw: False
    if bad == 'popup':
        ui.appear.side_effect = lambda *a, **kw: True
    if bad == 'occupied':
        board.raised.add((749.5, -154.9, 237.056))
    if bad == 'old_tablet':
        board.tablets[0] = plan[2]['box_pos']
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'overshoot':
        board._walk.side_effect = lambda *a, **k: False
    if bad == 'cross_tablet':
        ui.minimap.position = (749.1, -151.4)
    if bad == 'fly':
        ui.is_flying.return_value = True
    assert monument_west.approach_fourth(board, plan[3]) is False
    assert board._walk.call_count == int(bad == 'overshoot')
    ui.device.click.assert_not_called()


def test_20386_only_applies_after_the_third_slide_on_cn(monkeypatch):
    board, plan = _board(monkeypatch)
    for i in (0, 1, 2, 4):
        assert monument_west.approach_fourth(board, plan[i]) is None
    monkeypatch.setattr(monument_west, 'game_lang', lambda: 'jp')
    assert monument_west.approach_fourth(board, plan[3]) is None
    board._walk.assert_not_called()
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('clear', [True, False])
def test_20386_pose_preserves_independent_prompt_and_direction_checks(monkeypatch, clear):
    board, plan = _board(monkeypatch)
    step = plan[3]
    ui = board.ui
    ui.minimap.result.position = step['stand_pos'][:2]
    ui.camera_set.return_value = True
    board._row = Mock(return_value=True)
    ui.nav_flight_clear_of_gates.return_value = clear
    assert board._pose(step, monument.PUSH) is clear
    if clear:
        assert [c.args[0][:2] for c in board._walk.call_args_list] == [*monument_west.WEST_PATH, step['stand_pos'][:2]]
        board._row.assert_called_once_with(monument.PUSH, click=True, push=step)
    else:
        board._row.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'drift', 'blocked', 'lost'])
def test_20386_allow_for_measured_release_errors_before_fourth_push(monkeypatch, bad):
    board, plan = _board(monkeypatch, (752.21, -157.27))
    board.solved = 1
    step, ui = plan[3], board.ui
    target = step['stand_pos'][:2]
    # Both local fixes were within the .9 m corner tolerance, but
    # neither had a legal direct final leg from the old corner.
    for p in ((746.50, -153.03), (746.47, -153.04)):
        assert math.dist(p, target) > 5.
        assert not monument._switch_leg(ui, board.spec, p, target, step['stand_pos'][2], board.tablets)
    errors = [(-.53, .28), (-.18, -.64)]
    path = [ui.minimap.position]

    def arrive(point, threshold):
        if not errors:
            assert point == step['stand_pos']
            ui.minimap.position = target
            ui.minimap.result.position = target
            return True
        dx, dz = errors.pop(0)
        if not errors:
            if bad == 'drift':
                dz = -1.05
            elif bad == 'blocked':
                ui.nav_flight_clear_of_gates.return_value = False
            elif bad == 'lost':
                ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(position=None, local=False)
        ui.minimap.position = point[0] + dx, point[1] + dz
        path.append(ui.minimap.position)
        return True

    board._walk.side_effect = arrive
    ui.camera_set.return_value = True
    board._row = Mock(return_value=True)
    assert board._pose(step, monument.PUSH) is (bad is None)
    assert not errors
    if bad:
        board._row.assert_not_called()
        ui.camera_set.assert_not_called()
    else:
        assert all(math.dist(a, b) <= 5. for a, b in zip(path, [*path[1:], target]))
        board._row.assert_called_once_with(monument.PUSH, click=True, push=step)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('angle', range(0, 360, 45))
def test_20386_corner_tolerance_keeps_both_west_legs_direct(monkeypatch, angle):
    board, plan = _board(monkeypatch)
    target = plan[3]['stand_pos']
    first, second = monument_west.WEST_PATH
    radians = math.radians(angle)
    for corner, end in ((first, second), (second, target[:2])):
        for error in (.65, .9):
            here = corner[0] + error * math.cos(radians), corner[1] + error * math.sin(radians)
            assert monument._switch_leg(board.ui, board.spec, here, end, target[2], board.tablets)
