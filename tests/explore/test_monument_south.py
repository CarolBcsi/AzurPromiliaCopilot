"""PL20385. A tracked distance can obstruct the camera but never count as a push."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.ocr.ocr import BoxedResult
from tasks.explore.minigames import monument, monument_corner as corner, monument_south as south, runner
from tasks.map.control.joystick import CONTACT_CAMERA
from tests.explore.test_monument_corner import _session

STOP = (118.82, 1221.69)
TRACK = BoxedResult((880, 282, 927, 307), '637m', .99)
PRESS = BoxedResult((787, 327, 830, 353), '按压', .99)
PUSH = BoxedResult((788, 376, 829, 403), '推动', .99)
ALONE = BoxedResult((787, 351, 829, 378), '推动', .99)
MOVED_PIN = BoxedResult((913, 511, 962, 536), '637m', .98)


@pytest.fixture
def field(monkeypatch):
    board, box, steps = _session(monkeypatch, 20385)
    ui = board.ui
    ui.minimap.position = STOP
    ui.yaw = 82.2
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.is_field_locked_on.return_value = False
    ui.joystick.is_down = False
    ui.clock = 0.
    ui.now = 0
    ui.frames = [70, 140]
    ui.change = lambda i: None
    ui.rows = [TRACK, PRESS, PUSH]
    ui.count = '0/2'
    monkeypatch.setattr(south, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(south, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line', lambda _: ui.count)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: ui.rows)
    monkeypatch.setattr(corner, 'approach_corner', lambda *a: True)
    ui.device.touch_send = Mock()

    def frames(**kw):
        assert not kw['skip_first']
        for i, level in enumerate(ui.frames):
            ui.clock += .6
            ui.device.image[120:180, 400:468] = level
            if ui.device.touch_send.called:
                ui.rows = [ALONE]
                ui.minimap.position = (118.76, 1221.54)
                ui.yaw = 32.2
            ui.change(i)
            yield None

    ui.loop.side_effect = frames
    yield board, box, steps
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    corner.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'angle', 'hidden', 'drift', 'wrong_row', 'swapped', 'another', 'weak', 'late', 'single',
    'frozen', 'gate', 'lost_health', 'wrong_floor', 'progress', 'locked', 'wild', 'wrong_tablet', 'no_turn',
])
def test_stone_is_independent_of_two_available_actions_and_cannot_trigger_a_click(field, monkeypatch, bad):
    board, box, _ = field
    ui = board.ui
    ui.minimap.position = (118.72, 1221.52)
    ui.frames = [60, 130, 195] if bad == 'single' else [60, 130, 195, 220 if bad != 'frozen' else 195]
    stamp = south.get_button(south.MG_TABLET_FRONT).templates[0].image
    ui.rows = [BoxedResult(PRESS.box, '推动', .999), BoxedResult(PUSH.box, '按压', .999)]
    if bad == 'no_turn':
        ui.yaw = 15.

    def change(i):
        if i < 2:
            return
        ui.yaw = 24. if bad == 'angle' else 15.
        image = ui.device.image.copy()
        dx = 10 if bad == 'drift' and i == 3 else 0
        if bad != 'hidden':
            image[195:294, 590+dx:676+dx] = stamp
        ui.device.image = image
        if bad == 'swapped':
            ui.rows = [PUSH, PRESS]
        if bad == 'another':
            ui.rows = [*ui.rows, ALONE]
        if bad == 'wrong_row':
            ui.rows[1] = BoxedResult(PUSH.box, '退出', .999)
        if bad == 'weak':
            ui.rows[0] = BoxedResult(PRESS.box, '推动', .78)
        if bad == 'late':
            def refresh(_):
                ui.device.image = ui.device.image.copy()
                return '0/2'
            monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line', refresh)
        if bad == 'progress':
            ui.count = '1/2'
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'lost_health':
            ui.hp_ratio.return_value = .7
        if bad == 'wrong_floor':
            ui.nav_height_here.return_value = 240.
        if bad == 'locked':
            ui.is_field_locked_on.return_value = True
        if bad == 'wild':
            monkeypatch.setattr(corner, '_protected', lambda _: True)
        if bad == 'wrong_tablet':
            board.solved = 1

    ui.change = change
    assert corner.verify_south(board, box) is (bad is None)
    ui.device.touch_send.assert_not_called()


@pytest.mark.parametrize('bad', [
    'no_pin', 'no_unit', 'off_pin', 'outside', 'extra', 'wrong_action', 'second_push', 'misplaced', 'weak', None,
])
def test_distance_must_cover_the_original_drag_origin(bad):
    pin = {
        'no_unit': BoxedResult(TRACK.box, '637', .99),
        'off_pin': MOVED_PIN,
        'outside': BoxedResult((901, 282, 911, 307), '637m', .99),
        'weak': BoxedResult(TRACK.box, '637m', .75),
    }.get(bad, TRACK)
    action = {
        'wrong_action': BoxedResult(PRESS.box, '调查', .99),
        'second_push': BoxedResult(PRESS.box, '推动', .99),
        'misplaced': BoxedResult((790, 290, 830, 312), '按压', .99),
    }.get(bad, PRESS)
    rows = [action, PUSH] if bad == 'no_pin' else [action, PUSH, pin]
    if bad == 'extra':
        rows.append(PRESS)
    assert bool(south._overlap(rows)) == (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'swap', 'miss_pin', 'pin_no_unit', 'hidden', 'changes', 'one_frame', 'drift', 'old_pin', 'positive',
])
def test_left_marker_and_reordered_offers_require_a_second_view_after_turning(field, bad):
    board, box, _ = field
    ui = board.ui
    ui.minimap.position = (118.73, 1221.62)
    pin = BoxedResult((860, 282, 908, 307), '637m' if bad != 'pin_no_unit' else '637', .999)
    if bad == 'miss_pin':
        pin = BoxedResult((860, 282, 898, 307), '637m', .999)
    offers = [BoxedResult(PRESS.box, '推动', .999), BoxedResult(PUSH.box, '按压', .999)]
    ui.rows = [pin, *offers]
    if bad == 'swap':
        ui.rows = [pin, PRESS, PUSH]
    if bad == 'old_pin':
        ui.rows = [TRACK, *offers]
    ui.frames = [60, 130, 195, 220]
    stamp = south.get_button(south.MG_TABLET_FRONT).templates[0].image

    def change(i):
        if not ui.device.touch_send.called:
            if bad == 'changes' and ui.joystick.camera_turn.called and i == 0:
                ui.rows = [TRACK, PRESS, PUSH]
            return
        ui.rows = offers
        ui.yaw = 15.
        if bad == 'positive':
            ui.count = '1/2'
        if bad == 'hidden' or bad == 'one_frame' and i == 1:
            ui.device.image[195:294, 590:686] = 0
        else:
            ui.device.image[195:294, 590:686] = 0
            dx = 10 if bad == 'drift' and i % 2 else 0
            ui.device.image[195:294, 590+dx:676+dx] = stamp

    ui.change = change
    assert corner.verify_south(board, box) is (bad is None)
    assert ui.device.touch_send.call_count == int(bad not in ('swap', 'miss_pin', 'pin_no_unit', 'changes', 'old_pin'))
    assert board.solved == 0


@pytest.mark.parametrize('bad', [
    'jp', 'stale_board', 'solved', 'second_step', 'wrong_position', 'already_turned', 'unrelated', 'locked',
    'low_hp', 'held', 'frozen', 'empty', 'single', 'wrong_count', 'plate', 'popup', 'moved', 'gate', 'late',
    'changed_pin', 'extra_action', 'stale_image',
])
def test_ambiguous_frames_never_send_a_camera_gesture(field, monkeypatch, bad):
    board, box, _ = field
    ui = board.ui
    first = corner._observation(board, box)
    if bad == 'jp':
        monkeypatch.setattr(south, 'game_lang', lambda: 'jp')
    if bad == 'stale_board':
        board.tablets.pop()
    if bad == 'solved':
        board.solved = 1
    if bad == 'second_step':
        board.raised.remove(south.SWITCH)
    if bad == 'wrong_position':
        first = (118.03, 1221.64), first[1], first[2]
    if bad == 'already_turned':
        first = first[0], 32., first[2]
    if bad == 'unrelated':
        box = south.SWITCH
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'low_hp':
        ui.hp_ratio.return_value = .7
    if bad == 'held':
        ui.joystick.is_down = True
    if bad == 'frozen':
        ui.frames = [0, 0]
    if bad == 'empty':
        ui.frames = []
    if bad == 'single':
        ui.rows = [TRACK, PUSH]
    if bad == 'wrong_count':
        ui.count = '1/2'

    def change(_):
        if bad == 'plate':
            monkeypatch.setattr(corner, '_protected', lambda _: True)
        if bad == 'popup':
            ui.appear.return_value = True
        if bad == 'moved':
            ui.minimap.position = (118.40, 1221.58)
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'late':
            ui.clock += 3.
        if bad == 'changed_pin':
            ui.rows = [BoxedResult(TRACK.box, '728m', .99), PRESS, PUSH]
        if bad == 'extra_action':
            ui.rows.append(ALONE)
        if bad == 'stale_image':
            def changed(image):
                ui.device.image = image.copy()
                return ui.rows

            monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', changed)

    ui.change = change
    before = board.solved
    assert not south.clear_marker_turn(board, box, first)
    assert board.solved == before
    ui.device.touch_send.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'pin_below', 'late', 'frozen', 'same_bearing', 'another_action', 'wrong_count', 'no_row', 'double',
    'weak', 'only_one', 'lost_position', 'moved', 'plate', 'gate', 'off_board', 'camera_drift', 'wrong_floor',
])
def test_original_south_check_first_and_one_drag_only_after_no_effect(field, monkeypatch, bad):
    board, target, _ = field
    ui = board.ui
    ui.frames = [60, 130, 200, 30]

    def change(i):
        if not ui.device.touch_send.called:
            return
        if bad == 'pin_below':
            ui.rows = [ALONE, MOVED_PIN]
            ui.yaw = 309.9
        if bad == 'late':
            monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                                lambda _: setattr(ui, 'clock', ui.clock + 1.5) or '0/2')
        if bad == 'frozen':
            ui.device.image[120:180, 400:468] = 90
        if bad == 'same_bearing':
            ui.yaw = 82.
        if bad == 'another_action':
            ui.rows = [PRESS]
        if bad == 'wrong_count':
            ui.count = '1/2'
        if bad == 'no_row' or bad == 'only_one' and i:
            ui.rows = []
        if bad == 'double':
            ui.rows = [PRESS, PUSH]
        if bad == 'weak':
            ui.rows = [BoxedResult(ALONE.box, '推动', .78)]
        if bad == 'lost_position':
            ui.minimap.position = None
        if bad == 'moved':
            ui.minimap.position = (118.12, 1221.61)
        if bad == 'plate':
            monkeypatch.setattr(corner, '_close_plate', lambda _: True)
        if bad == 'gate':
            ui.nav_flight_clear_of_gates.return_value = False
        if bad == 'off_board':
            board._active.return_value = False
        if bad == 'camera_drift' and i % 2:
            ui.yaw = 18.
        if bad == 'wrong_floor':
            ui.nav_height_here.return_value = 243.

    ui.change = change
    assert corner.verify_south(board, target) is (bad in (None, 'pin_below'))
    assert board.solved == 0
    ui.joystick.camera_turn.assert_called_once()
    ui.device.touch_send.assert_called_once()
    gesture = ui.device.touch_send.call_args.kwargs['builder']
    assert gesture.commands[0].startswith(f'd {CONTACT_CAMERA} 832 240 ')
    assert f'u {CONTACT_CAMERA}\n' in gesture.commands
    assert all(int(s.split()[3]) == 240 for s in gesture.commands if s.startswith(('d ', 'm ')))
