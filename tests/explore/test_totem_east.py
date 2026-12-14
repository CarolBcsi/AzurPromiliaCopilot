"""Approach the shelf from the verified upper layer after the last step carries past the base."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, totem_entry as entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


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
    ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
    ui.field_kibo_plates.return_value = [1] if bad == 'plate' else []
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
