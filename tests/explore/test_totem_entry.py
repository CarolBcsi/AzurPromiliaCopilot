"""Approach the base from the observed rear-facing positions without resetting a tower."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, totem_entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('pl,here,yaw,facing,duration,heading', [
    (10222, (647.92, -257.92), 230., 308., 160, -50.),
    (10223, (238.61, 89.53), 308., 123., 110, -10.),
    (10223, (237.16, 90.12), 309., 314., 80, -195.),
])
@pytest.mark.parametrize('case', [
    'ok', 'available', 'still_empty', 'one_read', 'one_build', 'frozen', 'moving', 'yaw', 'turned',
    'overlay', 'popup', 'battle', 'wild', 'rare', 'gate', 'lower', 'global', 'plane', 'unknown',
    'reset', 'remove', 'remove_then_build', 'mixed', 'shifted', 'wrong_text', 'off_centre', 'plate_after',
])
def test_t16_face_base_once_then_require_a_stable_build_row(
        monkeypatch, pl, here, yaw, facing, duration, heading, case):
    spec = minigame_spec(pl)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = Mock()
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_field_combat.return_value = case == 'battle'
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui._mg_is_challenge_hud.return_value = False
    ui.nav_height_here.return_value = 212.8 if case == 'lower' else spec.pos[2]
    ui.nav_flight_clear_of_gates.return_value = case != 'gate'
    ui.nav_walk.side_effect = load_walk
    ui.field_special_kibo.return_value = ('special',) if case == 'rare' else None
    ui.appear.side_effect = lambda a: ((case == 'overlay' and a == totem_entry.MG_TOTEM_TITLE)
                                      or (case == 'popup' and a == totem_entry.POPUP_CONFIRM))
    pulse = Mock()
    monkeypatch.setattr(totem_entry, 'walk_pulse', pulse)
    monkeypatch.setattr(totem_entry, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(totem_entry, '_close_plate', lambda _: False)
    ui.field_kibo_plates.side_effect = lambda: [1] if case == 'wild' or (case == 'plate_after' and pulse.called) else []
    i = 0

    def frames(skip_first, **kw):
        nonlocal i
        assert not skip_first
        for i in range({'one_read': 1, 'one_build': 3}.get(case, 5)):
            ui.device.image = np.full((720, 1280, 3), 25 if case == 'frozen' else 25 + i, np.uint8)
            yield None

    def fix(image, rotation):
        assert rotation
        position = (here[0] + .4 * (i % 2), here[1]) if case == 'moving' else here
        return SimpleNamespace(position=position, plane=101000 if case == 'plane' else spec.plane,
                               local=case != 'global', similarity=.96, inlier=.73,
                               camera=yaw + (40 * (i % 2) if case == 'yaw' else 0),
                               rotation=None if case == 'unknown' else facing + 180 if case == 'turned' else facing)

    def row(text, x=849):
        return SimpleNamespace(ocr_text=text, center=(x, 364), button=text)

    def rows(image):
        if case in ('remove', 'reset') or (case == 'remove_then_build' and i == 0):
            return [row('重置' if case == 'reset' else '拆除祖赞卡之梯')]
        if case == 'mixed':
            return [row('搭建祖赞卡之梯'), row('拆除祖赞卡之梯')]
        if case == 'available':
            return [row('搭建祖赞卡之梯')]
        if not pulse.called or case == 'still_empty':
            return [SimpleNamespace(ocr_text='107m', center=(975, 496))]
        x = 872 if case == 'off_centre' else 841 if case == 'shifted' and i % 2 else 849
        return [row('搭建祖赞卡' if case == 'wrong_text' else '搭建祖赞卡之梯', x)]

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    result = runner.WorldMinigames._t16_start(ui, spec, base)
    assert result is (case in ('ok', 'available'))
    ui._mg_move_to.assert_called_once_with(spec.plane, base, threshold=2.2, allow_fly=False, timeout=12.)
    if case in ('ok', 'still_empty', 'one_build', 'shifted', 'wrong_text', 'off_centre', 'plate_after'):
        pulse.assert_called_once_with(ui.device, pytest.approx(heading, abs=2.), duration)
    else:
        pulse.assert_not_called()
    if result:
        ui.device.click.assert_called_once_with('搭建祖赞卡之梯')
    else:
        ui.device.click.assert_not_called()
    ui.appear_then_click.assert_not_called()
    ui.camera_set.assert_not_called()


def test_t16_jp_uses_original_localized_entry(monkeypatch):
    spec = minigame_spec(10222)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = Mock()
    ui.loop.return_value = range(2)
    ui.is_in_main.return_value = True
    ui.appear.return_value = ui.is_field_combat.return_value = False
    monkeypatch.setattr('module.base.lang.game_lang', lambda: 'jp')
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('搭建祖赞卡之梯', 'jp'))
    monkeypatch.setattr(totem_entry, 'face_pedestal', lambda *a: pytest.fail('must not change the JP route'))
    assert runner.WorldMinigames._t16_start(ui, spec, base)
    ui.device.click.assert_called_once_with('jp')
