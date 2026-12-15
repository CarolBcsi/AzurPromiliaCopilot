"""Use the northwest approach on PL20389 without entering the gap between the three tablets."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument_gap as gap, runner
from tasks.map.control.waypoint import GotoController
from tests.explore.test_monument_northeast import entry as entry


@pytest.mark.parametrize('bad, accepted', [
    (None, True), ('no_icon', True), ('displaced', True), ('low_confidence', True), ('near', True),
    ('shift', True), ('layout_1009', True),
    ('wrong_text', False), ('second_action', False), ('other_offer', False),
])
def test_start_row_ignores_the_distance_label_wherever_it_sits(entry, monkeypatch, bad, accepted):
    """10:09:15: with another character on the field the 407m label was at (928, 527), not (958, 512)."""
    from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
    from module.base.button import get_button

    ui, board, _ = entry
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = ui.joystick.is_down = False
    ui.hp_ratio.return_value = 1.
    ui.nav_height_here.return_value = 171.915
    fix = SimpleNamespace(similarity=.89, inlier=.8, camera=54., position=(988.56, 1372.58))
    image = ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    if bad != 'no_icon':
        tile = get_button(MG_NEST_DISTANCE_STAR).templates[0].image
        x = 935 if bad == 'displaced' else 941
        image[461:493, x:x+32] = tile
    row = SimpleNamespace(ocr_text='推动' if bad == 'other_offer' else '开启玩法', center=(824, 364), score=.999)
    text = {'wrong_text': '未知', 'near': '4m', 'second_action': '开启玩法'}.get(bad, '407m')
    centre = {'shift': (824, 408), 'layout_1009': (928, 527)}.get(bad, (958, 512))
    label = SimpleNamespace(ocr_text=text, center=centre, score=.9 if bad == 'low_confidence' else .999)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row, label])
    assert gap._west_row(board, fix, image, gap.time.monotonic()) is (row if accepted else None)
    ui.device.click.assert_not_called()


def _play(entry, monkeypatch, bad=None, speed=1.3, coast=0., bias=0.):
    ui, board, step = entry
    ui.minimap.position = (986.102, 1376.605)
    positions = [
        (986.16, 1376.65), (987.04, 1377.49), (986.98, 1376.54), (986.93, 1375.09),
        (986.98, 1374.08), (987.79, 1373.35), (988.58, 1372.54),
    ]
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = ui.joystick.is_down = False
    ui.hp_ratio.return_value = 1.
    ui.clock = 0.
    ui.tick = 0
    ui.calls = []
    monkeypatch.setattr(gap, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(gap, 'enemy_bars', lambda img: [1] if bad == 'enemy' and ui.tick == 15 else [])
    monkeypatch.setattr(gap, '_alert_plate', lambda img: bad == 'alert' and ui.tick == 15)
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'plate' and ui.tick == 15 else []
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.tick == 15 else None
    ui.nav_flight_clear_of_gates.side_effect = lambda plane, a, b: bad != 'wall' or b != gap._WEST_STEP
    ui.nav_height_here.side_effect = lambda _: 160. if bad == 'layer' and ui.tick == 13 else 171.915
    ui.is_field_locked_on.side_effect = lambda: bad == 'lock' and ui.tick == 13
    ui.appear.side_effect = lambda button, **kw: bad == 'dialog' and ui.tick == 15
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, camera=75. if bad == 'camera' and ui.tick == 13 else 52.9,
        similarity=.835 if bad == 'weak' and ui.tick == 15 else .88, inlier=.84,
        plane=101000, local=not (bad == 'global' and ui.tick == 15))

    def frames(**kw):
        for ui.tick in range(13 if bad == 'single' else 15 if bad == 'single_new' else 16):
            ui.clock += 2.2 if bad == 'late' and ui.tick == 13 else .61
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:280, 270:420] = 100 if bad == 'frozen' and ui.tick >= 12 else (ui.tick % 3) * 70
            if ui.tick == 13:
                ui.minimap.position = (988.62, 1372.51)
            if bad == 'hp' and ui.tick == 15:
                ui.hp_ratio.return_value = .95
            if bad == 'held' and ui.tick == 15:
                ui.joystick.is_down = True
            yield

    def pulse(device, direction, ms):
        assert not ui.device.click.called and device is ui.device
        ui.calls.append((direction, ms))
        if len(ui.calls) < 7:
            ui.minimap.position = positions[len(ui.calls)]
            return
        assert len(ui.calls) == 7 and 300 <= ms <= 520
        theta = math.radians(direction + 52.9 + GotoController.CONE_OFFSET + bias)
        p = ui.minimap.position
        length = ms * speed / 1000. + coast
        ui.minimap.position = (p[0] + length*math.sin(theta), p[1] + length*math.cos(theta))
        if bad == 'stuck':
            ui.minimap.position = p
        if bad == 'wrong_direction':
            ui.minimap.position = (989.33, 1372.45)

    def rows(image):
        if bad == 'changed' and ui.tick == 13:
            ui.device.image = image.copy()
        if bad == 'slow' and ui.tick == 13:
            ui.clock += 1.3
        if bad == 'miss' and ui.tick >= 14:
            return []
        row = SimpleNamespace(ocr_text='推动' if bad == 'push' else '开启玩法', button=f'row{ui.tick}',
                              score=.88 if bad == 'confidence' else 1., center=(824, 364))
        return [row] * (2 if bad == 'two' else 1)

    ui.loop.side_effect = frames
    monkeypatch.setattr(gap, 'walk_pulse', pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', Mock(side_effect=rows))
    return gap.start_from_east(board, step)


@pytest.mark.parametrize('speed,coast,bias', [(1.2, 0., 0.), (1.3, 0., 0.), (1.3, .18, 5.), (1.5, .15, -5.)])
def test_003851_short_step_only_after_a_pair_then_repeat_the_start_check(entry, monkeypatch, speed, coast, bias):
    ui, board, step = entry
    assert _play(entry, monkeypatch, speed=speed, coast=coast, bias=bias)
    assert len(ui.calls) == 7
    assert math.dist((988.62, 1372.51), step['box_pos'][:2]) > 2.35
    assert 1.4 <= math.dist(ui.minimap.position, step['box_pos'][:2]) <= 2.35
    assert all(math.dist(ui.minimap.position, t[:2]) >= 3. for t in board.tablets[1:])
    assert math.dist(ui.minimap.position, gap._SOUTH) > 7.
    ui.device.click.assert_called_once_with('row15')


@pytest.mark.parametrize('bad', [
    'single', 'single_new', 'late', 'frozen', 'stuck', 'wrong_direction', 'slow', 'changed', 'camera', 'weak',
    'layer', 'global', 'lock', 'dialog', 'hp', 'held', 'enemy', 'plate', 'rare', 'alert', 'wall',
    'confidence', 'two', 'push', 'miss',
])
def test_003859_stall_or_interrupted_read_never_clicks_or_repeats(entry, monkeypatch, bad):
    ui, _, _ = entry
    assert _play(entry, monkeypatch, bad) is False
    assert 6 <= len(ui.calls) <= 7
    ui.device.click.assert_not_called()
    ui.joystick.jump.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'without_marker', 'coast', 'single', 'low_confidence', 'other_label', 'second_row', 'not_far',
    'shifted', 'frozen', 'lost_stance', 'wall', 'bar', 'health', 'locked', 'wild', 'alert', 'late',
    'no_movement', 'too_far', 'one_after', 'lost_after', 'push', 'crossed',
])
def test_023516_north_pair_changes_only_the_last_step_and_never_opens_from_three_metres(entry, monkeypatch, bad):
    ui, board, step = entry
    before = [(987.84, 1379.94), (987.75, 1378.52), (987.05, 1377.46), (986.95, 1376.59),
              (986.94, 1375.19), (987.09, 1374.14), (987.77, 1373.30), (989.33, 1373.29)]
    ui.minimap.position = before[0]
    ui.hp_ratio.return_value = 1.
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = ui.joystick.is_down = False
    ui.clock = 0.
    monkeypatch.setattr(gap, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1] if bad == 'bar' and ui.tick == 17 else [])
    monkeypatch.setattr(gap, '_alert_plate', lambda _: bad == 'alert' and ui.tick == 15)
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.tick == 17 else []
    ui.is_field_locked_on.side_effect = lambda: bad == 'locked' and ui.tick == 15
    ui.nav_flight_clear_of_gates.side_effect = lambda plane, a, b: bad != 'wall' or b != gap._WEST_STEP
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, camera=52., similarity=.86, inlier=.804, plane=101000, local=True)

    def frames(**kw):
        for ui.tick in range({'single': 15, 'one_after': 17}.get(bad, 18)):
            ui.clock += .71
            image = np.zeros((720, 1280, 3), np.uint8)
            image[120:240, 240:420] = 60 if bad == 'frozen' and ui.tick >= 14 else 60 * (ui.tick % 3)
            ui.device.image = image
            if ui.tick == 15:
                ui.minimap.position = (989.56, 1373.32) if bad == 'lost_stance' else (989.34, 1373.32)
            if ui.tick == 17 and bad == 'health':
                ui.is_hp_bar.return_value = False
            yield

    def pulse(device, direction, ms):
        assert not ui.device.click.called and device is ui.device
        ui.steps.append((ui.tick, direction, ms))
        if len(ui.steps) < len(before):
            ui.minimap.position = before[len(ui.steps)]
            return
        assert len(ui.steps) == 8 and ui.tick == 15 and ms == 620
        p = ui.minimap.position
        assert 2.95 < math.dist(p, step['box_pos'][:2]) < 3.1
        theta = math.radians(direction + 52. + GotoController.CONE_OFFSET)
        length = {'coast': 1.10, 'too_far': .42, 'no_movement': 0., 'crossed': 1.75}.get(bad, ms * .0013)
        ui.minimap.position = p[0] + length*math.sin(theta), p[1] + length*math.cos(theta)

    def rows(image):
        if bad == 'late' and ui.tick == 15:
            ui.clock += 1.26
        if bad == 'lost_after' and ui.tick == 17:
            return []
        row = SimpleNamespace(ocr_text='推动' if bad == 'push' and ui.tick == 17 else '开启玩法',
                              center=(823, 365), score=1., button=ui.tick)
        if bad == 'without_marker':
            return [row]
        text = {'other_label': '未知', 'not_far': '4m', 'second_row': '开启玩法'}.get(bad, '408m')
        marker = SimpleNamespace(ocr_text=text, center=(823, 410) if bad == 'shifted' else (974, 496),
                                 score=.9 if bad == 'low_confidence' else .994)
        return [marker, row]

    ui.loop.side_effect = frames
    monkeypatch.setattr(gap, 'walk_pulse', pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    # Any bare distance label is ignored, wherever it sits and however confident (10:09:15).
    success = bad in (None, 'without_marker', 'coast', 'low_confidence', 'not_far', 'shifted')
    assert gap.start_from_east(board, step) is success
    if success:
        ui.device.click.assert_called_once_with(17)
        assert len(ui.steps) == 8
        assert 1.4 <= math.dist(ui.minimap.position, step['box_pos'][:2]) <= 2.35
    else:
        assert len(ui.steps) in (7, 8)
        ui.device.click.assert_not_called()
