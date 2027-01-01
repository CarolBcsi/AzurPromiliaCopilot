"""PL20388: the third press restores the first switch. Rechecking cannot press it again."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_corner, monument_fork as fork
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk


def _surface():
    image = np.full((720, 1280, 3), 34, np.uint8)
    patch = image[583:650, 367:522]
    orange = (253, 195, 152)
    for row in range(40):
        x = round(86 - row * .38)
        patch[row, x:x+20] = orange
    for row in range(40, 67):
        left = round(np.interp(row, [40, 44, 49, 56, 66], [68, 51, 34, 15, 0]))
        right = round(np.interp(row, [40, 44, 49, 56, 66], [86, 102, 122, 134, 141]))
        width = 24 if row < 48 else 14
        patch[row, left:left+width] = patch[row, right:right+width] = orange
    return image


@pytest.mark.parametrize('bad', [
    None, 'left', 'right', 'separate', 'flat', 'blue', 'dim', 'glare', 'mirrored', 'solid', 'up', 'off', 'small',
])
def test_fork_needs_the_slanted_stem_and_both_luminous_arcs(bad):
    a = _surface()
    if bad == 'left':
        a[630:, :432] = 0
    if bad == 'right':
        a[630:, 477:] = 0
    if bad == 'separate':
        a[620:625] = 0
    if bad == 'flat':
        a[622:] = 0
        a[630:641, 369:520] = (253, 195, 152)
    if bad == 'blue':
        a[599:619, 370:476] = (72, 179, 250)
    if bad == 'dim':
        a[a[:, :, 0] > 170] = (179, 122, 91)
    if bad == 'glare':
        a[580:610, 361:406] = (253, 195, 152)
    if bad == 'mirrored':
        a[583:650, 367:522] = np.flip(a[583:650, 367:522], axis=1)
    if bad == 'solid':
        a[583:650, 367:522] = (253, 195, 152)
    if bad == 'up':
        a = np.roll(a, -15, axis=0)
    if bad == 'off':
        a = np.roll(a, 45, axis=1)
    if bad == 'small':
        a = a[:-6]
    assert (fork._fork(a) is not None) is (bad is None)
    if bad is None:
        assert monument.pillar_up(a) is None


def _board(monkeypatch, bad=None):
    spec = minigame_spec(20388)
    plan = solve_t13_monument_square(spec)
    ui = Mock()
    board = monument.MonumentSquare(ui, spec)
    board._active = lambda: bad != 'inactive'
    point = plan[2]['pos']
    if bad != 'already_up':
        board.raised.remove(point)
    if bad != 'first':
        board.tablets[0] = plan[1]['to_pos']
    if bad == 'other':
        board.spec = minigame_spec(20385)
    if bad == 'solved':
        board.solved = 1
    ui._has_nav_context.return_value = bad != 'no_nav'
    ui.is_in_main.return_value = True
    ui.appear.return_value = bad == 'popup'
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.index == 2 else []
    ui.field_special_kibo.return_value = 'special' if bad == 'special' else None
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_height_here.return_value = 234.23 if bad == 'lower' else 245.305
    ui.minimap.position = (896.52, -17.10)
    monkeypatch.setattr(fork, '_close_plate', lambda _: False)
    monkeypatch.setattr(fork, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'progress' else '0/2')

    def frames(**kw):
        for i in range(1, 2 if bad == 'one' else 3):
            ui.index = i
            image = _surface()
            image[186:256, 485:568] = 75 if bad in ('frozen', 'noise') else i*55
            if i == 2 and bad == 'noise':
                image[120:550:8, 240:1060:8] += 36
            if i == 2 and bad == 'moved_ring':
                image = np.roll(image, 10, axis=1)
            if i == 2 and bad == 'flash':
                image[410:550, 287:587] = (62, 165, 235)
            pos = (896.8, -17.1) if i == 2 and bad == 'drift' else ui.minimap.position
            ui.minimap.update.return_value = SimpleNamespace(
                position=pos, local=bad != 'global', plane=100000 if bad == 'plane' else spec.plane,
                similarity=.97, inlier=.56 if bad == 'weak' else .74, camera=320. if bad == 'camera' else 330.2)
            ui.device.image = image
            yield

    def rows(image):
        if bad == 'missing':
            return []
        if bad == 'stale':
            ui.device.image = image.copy()
        return [SimpleNamespace(ocr_text='推动' if bad == 'wrong' else '按压',
                                center=(818 if bad == 'shift' else 808, 364),
                                score=.88 if bad == 'confidence' else 1.)] * (2 if bad == 'double' else 1)

    ui.loop.side_effect = frames
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    return board, point


@pytest.mark.parametrize('bad', [
    None, 'other', 'solved', 'inactive', 'already_up', 'first', 'no_nav', 'popup', 'combat', 'wild', 'special',
    'gate', 'wall', 'lower', 'progress', 'one', 'frozen', 'noise', 'moved_ring', 'flash', 'drift', 'global',
    'plane', 'weak', 'camera', 'missing', 'stale', 'wrong', 'shift', 'confidence', 'double',
])
def test_manual_review_only_at_the_third_step_does_not_change_the_board(monkeypatch, bad):
    board, point = _board(monkeypatch, bad)
    original = set(board.raised)
    assert fork.verify_west_lift(board, point) is (bad is None)
    assert board.raised == original
    board.ui.device.click.assert_not_called()
    board.ui.camera_set.assert_not_called()
    board.ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('case', ['unreadable', 'ordinary', 'failed_press', 'not_blue', 'frozen'])
def test_third_switch_waits_for_a_verified_press_before_a_read_only_recheck(monkeypatch, case):
    board, point = _board(monkeypatch, 'frozen' if case == 'frozen' else None)
    ui = board.ui
    board._walk = Mock(return_value=True)
    board._row = Mock(side_effect=[True, case != 'failed_press'])
    ui.device.image = np.full((720, 1280, 3), 25, np.uint8)
    if case != 'not_blue':
        ui.device.image[390:521, 296:439] = (62, 165, 235)
    looks, colour = ui.loop.side_effect, [True]
    # The colour is read on two looks at the first picture, before the press
    ui.loop.side_effect = lambda **kw: range(2) if colour and colour.pop() else looks(**kw)
    monkeypatch.setattr(monument_corner, 'approach_corner', lambda *args: None)
    monkeypatch.setattr(monument, 'pillar_bypass', lambda *args: ())
    ordinary = case == 'ordinary'
    board._pillar_state = lambda _: True if ordinary else None
    check = Mock(wraps=fork.verify_west_lift)
    monkeypatch.setattr(fork, 'verify_west_lift', check)
    success = case in ('unreadable', 'ordinary')
    assert board._toggle(point) is success
    assert (point in board.raised) is success
    assert check.call_count == int(case in ('unreadable', 'frozen'))
    assert board._row.call_args_list == ([call(monument.PRESS)] if case == 'not_blue'
                                        else [call(monument.PRESS), call(monument.PRESS, click=True)])
    ui.device.click.assert_not_called()
