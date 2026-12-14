"""Replay the off-centre 1207m beside PL20386's first slide."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from module.base.button import get_button
from tasks.explore.minigames import monument_east as east, monument_east_pin as pin, runner
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_monument_east import _session

LANDING = (756.33, -149.67)


def _stamp(a, x=911, y=233):
    a[y-16:y+16, x-16:x+16] = get_button(MG_NEST_DISTANCE_STAR).templates[0].image


def _row():
    return SimpleNamespace(center=(912, 267), box=(886, 256, 938, 278), score=.99992, ocr_text='1207m')


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'marker', 'star', 'other', 'shape', 'strong', 'camera', 'shift', 'stale',
    'single', 'early_push', 'late_plate', 'late_lock', 'changed_score', 'new_prompt', 'unexpected',
])
def test_011830_discard_the_foliage_frame_then_require_two_clear_views(monkeypatch, bad):
    board, first, second = _session(monkeypatch, (755.7, -149.78))
    ui = board.ui
    ui.camera = 355.
    if bad != 'star':
        _stamp(ui.device.image, 721, 232)
    original = east.walk_pulse.side_effect
    after = []

    def pulse(device, direction, ms):
        if len(ui.history) == 1:
            ui.minimap.position = (756.54, -149.74) if bad != 'shift' else (756.90, -149.74)
            ui.history.append(ui.minimap.position)
            return
        if len(ui.history) == 2:
            assert len(after) >= 3
        original(device, direction, ms)

    def rows(image):
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.99, button=f'row{ui.index}')
        if ui.aim_reads:
            return [] if bad == 'new_prompt' else [action]
        if len(ui.history) != 2:
            return []
        after.append(ui.index)
        if len(after) == 1 or bad == 'duplicate':
            return [SimpleNamespace(ocr_text='调查' if bad == 'other' else '柔',
                                    center=(946, 241), score=.92 if bad == 'strong' else .64,
                                    box=(930, 208, 978, 270) if bad == 'shape' else (898, 190, 994, 293))]
        if bad == 'early_push':
            return [action]
        if bad == 'unexpected':
            return [SimpleNamespace(ocr_text='按压', center=(808, 364), score=.99)]
        if bad == 'marker':
            return [SimpleNamespace(ocr_text='1207m', center=(854, 265)), action]
        return []

    frames = ui.loop.side_effect

    def views(**kw):
        for value in frames(**kw):
            if len(ui.history) == 2:
                if bad == 'camera':
                    ui.camera = 340.
                if bad == 'stale':
                    ui.device.image[120:180, 400:480] = 90
                if len(after) == 2:
                    if bad == 'single':
                        return
                    if bad == 'late_plate':
                        ui.field_kibo_plates.return_value = [object()]
                    if bad == 'late_lock':
                        ui.is_field_locked_on.return_value = True
                    if bad == 'changed_score':
                        monkeypatch.setattr(east.OCR_MONUMENT_PROGRESS, 'ocr_single_line', lambda _: '1/2')
            yield value

    ui.loop.side_effect = views
    east.walk_pulse.side_effect = pulse
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert east.push_second(board, first, second) is (bad is None)
    if bad:
        ui.device.click.assert_not_called()
        if bad != 'new_prompt':
            east.walk_pulse.assert_called_once()
    else:
        assert len(after) == 3 and ui.aim_reads == 2
        ui.device.click.assert_called_once_with(f'row{ui.index}')
    assert not board.solved
    ui.field_fight.assert_not_called()
    ui.joystick.jump.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'layout', 'away', 'stance', 'angle', 'no_camera', 'other_distance', 'unit', 'score',
    'small', 'tall', 'action', 'misaligned', 'right', 'star_high', 'star_left', 'missing', 'dim', 'shape', None,
])
def test_20386_shifted_distance_needs_both_compass_glyphs(monkeypatch, bad):
    spec, point, heading = minigame_spec(20386), LANDING, 335.7
    a = np.zeros((720, 1280, 3), np.uint8)
    if bad != 'missing':
        _stamp(a, 908 if bad == 'star_left' else 911, 229 if bad == 'star_high' else 233)
    row = _row()
    if bad == 'jp':
        monkeypatch.setattr(pin, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(20385)
    if bad == 'layout':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'away':
        point = (747.24, -148.81)
    if bad == 'stance':
        point = (756.3, -142.6)
    if bad == 'angle':
        heading = 250.
    if bad == 'no_camera':
        heading = None
    if bad == 'other_distance':
        row.ocr_text = '987m'
    if bad == 'unit':
        row.ocr_text = '1207'
    if bad == 'score':
        row.score = .82
    if bad == 'small':
        row.box = (892, 256, 930, 278)
    if bad == 'tall':
        row.box = (886, 252, 938, 282)
    if bad == 'action':
        row.ocr_text = '开启玩法'
    if bad == 'misaligned':
        row.center = (914, 269)
    if bad == 'right':
        row.center = (960, 267)
    if bad == 'dim':
        a = a // 2
    if bad == 'shape':
        a = a[:540]
    assert pin.east_pin(a, spec, point, heading, row) is (bad is None)


@pytest.mark.parametrize('bad', [
    'no_pin', 'duplicate', 'extra_action', 'unknown', 'old_push', 'wrong_progress', 'wild', 'lost', 'low',
    'frozen', 'stalled', 'no_new_row', 'ambiguous', 'single', None,
])
def test_20386_departure_can_only_resume_the_original_measured_east_approach(monkeypatch, bad):
    board, first, second = _session(monkeypatch, LANDING, bad={
        'stalled': 'stuck', 'wrong_progress': 'wrong_count', 'single': 'single', 'lost': 'global',
    }.get(bad))
    ui = board.ui
    ui.camera = 335.7
    _stamp(ui.device.image)
    if bad == 'no_pin':
        ui.device.image[:] = 0
    if bad == 'wild':
        ui.field_kibo_plates.return_value = [object()]
    if bad == 'frozen':
        ui.loop.side_effect = lambda **kwargs: range(4)

    def rows(image):
        distance = _row()
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.99, button=f'row{ui.index}')
        if ui.aim_reads:
            if bad == 'no_new_row':
                return []
            if bad == 'ambiguous':
                return [action, action]
            return [action]
        if bad == 'duplicate':
            return [distance, distance]
        if bad == 'extra_action':
            return [distance, SimpleNamespace(center=(807, 364), ocr_text='按压', score=.99)]
        if bad == 'unknown':
            distance.ocr_text = '重新挑战'
        if bad == 'old_push':
            return [distance, action]
        if bad == 'low':
            distance.score = .89
        assert image is ui.device.image
        return [distance]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    result = east.push_second(board, first, second)
    if bad:
        assert result is False
        ui.device.click.assert_not_called()
        if bad not in ('stalled', 'no_new_row', 'ambiguous', 'single'):
            east.walk_pulse.assert_not_called()
    else:
        assert result is True and ui.aim_reads == 2
        ui.device.click.assert_called_once_with(f'row{ui.index}')
        assert 4 <= east.walk_pulse.call_count <= 9
        assert east._at_stance(board, second, first['box_pos'], ui.minimap.position)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.joystick.jump.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'angle', 'range', 'unit', 'score', 'right', 'top', 'small', 'no_star', 'misaligned', 'dim', 'wrong_action',
])
def test_212933_further_east_marker_needs_the_star_and_a_reachable_distance(monkeypatch, bad):
    monkeypatch.setattr(pin, 'game_lang', lambda: 'cn')
    image = np.zeros((720, 1280, 3), np.uint8)
    if bad != 'no_star':
        _stamp(image, 939 if bad == 'misaligned' else 942, 234)
    row = SimpleNamespace(center=(943, 267), box=(918, 256, 968, 278), score=.9999, ocr_text='1207m')
    if bad == 'range':
        row.ocr_text = '1206m'
    if bad == 'unit':
        row.ocr_text = '1207'
    if bad == 'score':
        row.score = .97
    if bad == 'right':
        row.center, row.box = (951, 267), (926, 256, 976, 278)
        _stamp(image, 951, 233)
    if bad == 'top':
        row.center, row.box = (943, 262), (918, 251, 968, 273)
        _stamp(image, 942, 228)
    if bad == 'small':
        row.box = (922, 256, 964, 278)
    if bad == 'dim':
        image //= 2
    if bad == 'wrong_action':
        row.ocr_text = '推动'
    assert pin.east_pin(image, minigame_spec(20386), (755.67, -149.66),
                        339. if bad == 'angle' else 334.7, row) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'old_push', 'extra_action', 'second_marker', 'bad_range', 'weak', 'jam', 'wild', 'locked', 'count',
    'single', 'mixed', 'late', 'no_contact',
])
def test_212933_requires_the_original_two_new_push_readings_after_the_turn(monkeypatch, bad):
    board, first, second = _session(monkeypatch, (755.66, -149.68), bad={
        'jam': 'stuck', 'wild': 'wild', 'count': 'wrong_count', 'single': 'single', 'late': 'gap',
    }.get(bad))
    ui = board.ui
    ui.camera = 334.7
    _stamp(ui.device.image, 942, 234)
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True

    def rows(image):
        action = SimpleNamespace(ocr_text='推动', center=(808, 364), score=.99, button=f'row{ui.index}')
        if ui.aim_reads:
            if bad == 'no_contact':
                return []
            if bad == 'mixed' and ui.aim_reads == 2:
                action.ocr_text = '按压'
            return [action]
        x, y = ui.minimap.position
        marker = SimpleNamespace(center=(943, 267), box=(918, 256, 968, 278),
                                 score=.9999, ocr_text=f'{1207-round(y+149.68)}m')
        if bad == 'weak':
            marker.score = .96
        if bad == 'extra_action':
            return [marker, SimpleNamespace(center=(811, 364), ocr_text='调查', score=.99)]
        if bad == 'old_push':
            return [marker, action]
        if bad == 'second_marker':
            return [marker, marker]
        if bad == 'bad_range':
            marker.ocr_text = '1218m'
        return [marker]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert east.push_second(board, first, second) is (bad is None)
    if bad:
        ui.device.click.assert_not_called()
        if bad in ('old_push', 'extra_action', 'second_marker', 'bad_range', 'weak', 'locked', 'count'):
            east.walk_pulse.assert_not_called()
    else:
        assert 4 <= east.walk_pulse.call_count <= 9 and ui.aim_reads == 2
        ui.device.click.assert_called_once_with(f'row{ui.index}')
    ui.field_fight.assert_not_called()
    ui.joystick.jump.assert_not_called()
