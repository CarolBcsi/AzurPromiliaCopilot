"""Approach the shelf from the verified upper layer after the last step carries past the base."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, totem_entry as entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('bad', [
    None, 'low', 'gate', 'frozen', 'no_tent', 'wrong_tent', 'faint', 'combat', 'wild', 'held',
    'weak', 'rare', 'one', 'drift', 'overlay', 'wrong', 'late', 'late_label', 'plate_after', 'wrong_turn',
    'reset', 'compressed', 'part', 'extra_action', 'camera', 'single_action',
])
def test_170212_confirm_the_upper_tent_then_recheck_the_rotated_action(monkeypatch, bad):
    import cv2

    ui = Mock()
    spec = minigame_spec(10222)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    for fn in (ui.appear, ui._mg_is_challenge_hud, ui.is_combo, ui.is_auto_fighting, ui.is_flying,
               ui.is_mounted, ui.is_field_locked_on):
        fn.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.joystick.is_down = bad == 'held'
    ui.hp_ratio.return_value = .7 if bad == 'faint' else 1.
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_height_here.return_value = 212.8 if bad == 'low' else 255.759
    ui.nav_flight_clear_of_gates.return_value = True
    pulse = Mock()
    # Stacking attacks nothing: only a special kibo stops it, a plain plate is logged.
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad in ('rare', 'wild') or (
        bad == 'plate_after' and pulse.called) else None
    ui.field_kibo_plates.return_value = []
    timer = SimpleNamespace(now=0.)
    monkeypatch.setattr(entry, 'time', SimpleNamespace(monotonic=lambda: timer.now))
    monkeypatch.setattr(entry, 'walk_pulse', pulse)
    monkeypatch.setattr(entry, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(entry, '_close_plate', lambda _: False)
    tile = entry.get_button(entry.MG_MEADOW_TENT).templates[0].image
    tile = cv2.resize(tile, None, fx=.46, fy=.46, interpolation=cv2.INTER_AREA)

    def frames(**kw):
        for i in range({'one': 1, 'single_action': 3}.get(bad, 4)):
            timer.now += .5
            image = np.full((720, 1280, 3), 25 if bad == 'frozen' else 25+40*i, np.uint8)
            if bad == 'compressed' and i == 3:
                image.fill(106)
            if bad != 'no_tent':
                x = 891 if bad == 'wrong_tent' else 877
                image[222:222+tile.shape[0], x:x+tile.shape[1]] = tile
            ui.device.image = image
            p = (648.7, -257.31)
            if bad == 'drift' and i % 2:
                p = (648.56, -257.31)
            if pulse.called:
                p = (648.45, -257.9)
            ui.minimap.update.return_value = SimpleNamespace(
                plane=spec.plane, position=p, local=True, similarity=.956, inlier=.55 if bad == 'weak' else .67,
                rotation=200. if pulse.called and bad != 'wrong_turn' else 296.,
                camera=145. if bad == 'camera' else 139.7)
            yield

    def rows(image):
        if bad == 'overlay':
            ui.device.image = image.copy()
        if bad == 'late' or (bad == 'late_label' and pulse.called):
            timer.now += 1.3
        if not pulse.called:
            return [SimpleNamespace(ocr_text='未知' if bad == 'wrong' else '10', center=(982, 482), score=1.)]
        text = {'reset': '重置', 'part': '搭建祖赞卡'}.get(bad, '搭建祖赞卡之梯')
        found = [SimpleNamespace(ocr_text=text, center=(848, 364), score=1., button='build')]
        if bad == 'extra_action':
            found.append(SimpleNamespace(ocr_text='确认', center=(960, 482), score=1.))
        return found

    ui.loop.side_effect = frames
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    ok = bad is None
    assert entry.face_pedestal(ui, spec, base) is ok
    if ok or bad in ('wrong_turn', 'reset', 'single_action', 'part', 'late_label', 'plate_after', 'extra_action',
                     'compressed'):
        pulse.assert_called_once_with(ui.device, pytest.approx(63.7, abs=1.), 160)
    else:
        pulse.assert_not_called()
    assert ui.device.click.call_count == int(ok)


@pytest.mark.parametrize('bad', [
    None, 'once', 'frozen', 'plane', 'low', 'gate', 'stale', 'low_hp', 'lock', 'facing', 'away', 'drift',
    'mount', 'combat', 'special', 'plate', 'demo', 'gate_after', 'lost', 'no_row', 'reset', 'single_read',
])
def test_eastern_shelf_turn_is_followed_by_two_independent_build_rows(monkeypatch, bad):
    ui = Mock()
    spec = minigame_spec(10222)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    for fn in (ui.appear, ui._mg_is_challenge_hud, ui.is_combo, ui.is_auto_fighting, ui.is_flying):
        fn.return_value = False
    ui.is_mounted.return_value = bad == 'mount'
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_field_locked_on.return_value = bad == 'lock'
    ui.hp_ratio.return_value = .1 if bad == 'low_hp' else 1.
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_height_here.return_value = {'low': 212.8, 'stale': None}.get(bad, 255.759)
    ui.nav_flight_clear_of_gates.return_value = True
    ui.field_special_kibo.return_value = 'rare' if bad in ('special', 'plate') else None
    ui.field_kibo_plates.return_value = []
    pulse = Mock()
    monkeypatch.setattr(entry, 'walk_pulse', pulse)
    monkeypatch.setattr(entry, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(entry, '_close_plate', lambda _: False)

    def frames(**kw):
        for i in range({'once': 1, 'single_read': 3}.get(bad, 4)):
            ui.device.image = np.full((720, 1280, 3), 30 if bad == 'frozen' else 30 + 40*i, np.uint8)
            p = (648.62, -257.33) if i == 0 else (648.62, -257.36)
            if bad == 'drift' and i % 2:
                p = (648.82, -257.36)
            if i >= 2 and pulse.called:
                p = (648.45, -257.9)
                ui.nav_flight_clear_of_gates.return_value = bad != 'gate_after'
            ui.minimap.update.return_value = SimpleNamespace(
                plane=101000 if bad == 'plane' else spec.plane, position=p, local=True, similarity=.95,
                inlier=.65, rotation=200. if bad == 'facing' or pulse.called else 311.,
                camera=240. if bad == 'away' else 124.)
            yield

    def rows(_):
        if bad == 'demo':
            return [SimpleNamespace(ocr_text='拆除祖赞卡之梯', center=(848, 364))]
        if not pulse.called or bad == 'no_row':
            return [SimpleNamespace(ocr_text='108m', center=(974, 498))]
        return [SimpleNamespace(ocr_text='重置' if bad == 'reset' else '搭建祖赞卡之梯',
                                center=(938 if bad == 'lost' else 848, 364), button='build')]

    ui.loop.side_effect = frames
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert entry.face_pedestal(ui, spec, base) is (bad is None)
    if bad in (None, 'gate_after', 'lost', 'no_row', 'reset', 'single_read'):
        pulse.assert_called_once_with(ui.device, pytest.approx(78., abs=2.), 160)
    else:
        pulse.assert_not_called()
    assert ui.device.click.call_count == int(bad is None)
