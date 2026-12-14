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


@pytest.mark.parametrize('bad', [
    'available', 'empty', 'single', 'frozen', 'stale', 'shift', 'yaw', 'unknown', 'old_heading', 'wrong_side',
    'after_drift', 'lower', 'gate', 'wall', 'bar', 'wild', 'special', 'close', 'weak', 'after_weak', 'after_wild',
    'combat', 'boss', 'hp', 'popup', 'flight', 'overlay', 'wrong_plane', 'global', 'low_fix', 'late', 'cached',
    'reset', 'remove', 'remove_then_build', 'rebuild', 'short', 'low_score', 'other', 'double', 'off_row',
    'drift_row', 'unknown_then_build', None,
])
def test_10219_northwest_landing_needs_two_fresh_build_rows_and_an_uncontested_pedestal(monkeypatch, bad):
    spec = minigame_spec(10219)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = Mock()
    ui.is_in_main.return_value = ui._has_nav_context.return_value = ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .1 if bad == 'hp' else 1.
    ui.is_flying.return_value = bad == 'flight'
    ui.is_mounted.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_field_locked_on.return_value = False
    ui._mg_is_challenge_hud.return_value = bad == 'overlay'
    ui._mg_move_to.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 120. if bad == 'lower' else 127.785
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.appear.side_effect = lambda button: button == totem_entry.POPUP_CONFIRM and bad == 'popup'
    ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' or (bad == 'after_wild' and ui.i > 1) else []
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(totem_entry, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(totem_entry, 'game_lang', lambda: 'cn')
    monkeypatch.setattr('module.base.lang.game_lang', lambda: 'cn')
    monkeypatch.setattr(totem_entry, 'walk_pulse', Mock())
    monkeypatch.setattr(totem_entry, '_close_plate', lambda _: bad == 'close')
    monkeypatch.setattr(totem_entry, 'enemy_bars', lambda _: [1] if bad == 'bar' else [])
    monkeypatch.setattr(totem_entry, 'boss_hp_ratio', lambda _: .9 if bad == 'boss' else None)

    def frames(**kw):
        assert not kw['skip_first']
        for ui.i in range(3 if bad == 'single' else 4):
            clock.now = .5 * ui.i + (2. if bad == 'stale' and ui.i == 3 else 0.)
            ui.device.image = np.full((720, 1280, 3), 30, np.uint8)
            ui.device.image[120:280, 240:420] = 50 if bad == 'frozen' else 50 * ui.i
            if bad == 'weak' or (bad == 'after_weak' and ui.i == 3):
                ui.device.image[240:248, 984:992] = 210
                ui.device.image[240:244, 956:967] = 219
            ui.device.click.assert_not_called()
            yield

    def weak(image, *, area, similarity):
        assert area == (475, 157, 1178, 360) and similarity == .47
        return [SimpleNamespace(icon=(988, 244), similarity=.636)]

    def fix(image, rotation):
        assert rotation
        turned = bad == 'available' or ui.i >= 2
        pos = (-277.02, -506.63) if turned else (-277.60, -506.04)
        if bad == 'shift' and ui.i == 1:
            pos = (-277.94, -505.94)
        if bad == 'wrong_side' or (bad == 'after_drift' and ui.i >= 2):
            pos = (-275.6, -506.04)
        return SimpleNamespace(
            local=bad != 'global', plane=101000 if bad == 'wrong_plane' else spec.plane, position=pos,
            camera=168. if bad == 'yaw' else 335., similarity=.51 if bad == 'low_fix' else .98, inlier=.68,
            rotation=None if bad == 'unknown' else 155. if turned and bad != 'old_heading' else 337.)

    def rows(image):
        def line(text, x=849):
            return SimpleNamespace(ocr_text=text, center=(x, 364), score=.7 if bad == 'low_score' else 1.,
                                   button=f'row{ui.i}')

        if bad == 'remove_then_build' and ui.i == 0:
            return [line('拆除祖赞卡之梯')]
        if bad == 'unknown_then_build' and ui.i == 0:
            return [line('Lv.8', 974)]
        if (ui.i < 2 and bad != 'available') or bad == 'empty':
            return []
        if bad == 'late':
            clock.now += .7
        if bad == 'cached':
            ui.device.image = image.copy()
        text = {'remove': '拆除祖赞卡之梯', 'reset': '重置', 'rebuild': '重新搭建祖赞卡之梯',
                'other': '调查', 'short': '搭建祖赞卡'}.get(bad, '搭建祖赞卡之梯')
        row = line(text, 820 if bad == 'off_row' else 857 if bad == 'drift_row' and ui.i == 3 else 849)
        return [row, line('拆除祖赞卡之梯')] if bad == 'double' else [row]

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    monkeypatch.setattr(totem_entry, 'kibo_plates', weak)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    result = runner.WorldMinigames._t16_start(ui, spec, base)
    assert result is (bad in (None, 'available'))
    if result:
        ui.device.click.assert_called_once_with('row1' if bad == 'available' else 'row3')
    else:
        ui.device.click.assert_not_called()
    if bad in ('available', 'frozen', 'shift', 'wrong_side', 'remove_then_build', 'unknown_then_build',
               'wild', 'special', 'close', 'weak', 'combat', 'unknown', 'lower', 'wall', 'gate', 'bar', 'hp',
               'yaw', 'overlay', 'flight', 'boss', 'popup', 'wrong_plane', 'global', 'low_fix'):
        totem_entry.walk_pulse.assert_not_called()
    else:
        totem_entry.walk_pulse.assert_called_once_with(ui.device, pytest.approx(-188., abs=2.), 125)
    ui._mg_move_to.assert_called_once()
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()


def test_10220_checked_board_retains_its_existing_route(monkeypatch):
    spec = minigame_spec(10220)
    ui = Mock()
    ui.loop.return_value = range(2)
    ui.is_in_main.return_value = True
    ui.appear.return_value = ui.is_field_combat.return_value = False
    monkeypatch.setattr('module.base.lang.game_lang', lambda: 'cn')
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *args, **kw: ('搭建祖赞卡之梯', 'original'))
    monkeypatch.setattr(totem_entry, 'face_pedestal', Mock(side_effect=AssertionError))
    assert runner.WorldMinigames._t16_start(ui, spec, spec.object_world_pos(spec.objects_by_tag('base')[0]))
    ui.device.click.assert_called_once_with('original')
    totem_entry.face_pedestal.assert_not_called()


def _meadow_icons():
    from assets.combat.team.asset import SLOT_2
    from assets.explore.totem_entry.asset import MG_MEADOW_ORNAMENT, MG_MEADOW_TENT
    from module.base.button import get_button

    image = np.full((720, 1280, 3), 38, np.uint8)
    for asset in (SLOT_2, MG_MEADOW_TENT, MG_MEADOW_ORNAMENT):
        template = get_button(asset).templates[0]
        x1, y1, x2, y2 = template.area
        image[y1:y2, x1:x2] = template.image
    image[190:192, 1151:1154] = 220
    image[190, 1153] = 20
    return image


@pytest.mark.parametrize('bad', [
    None, 'tent_shift', 'tent_half', 'tent_colour', 'tent_trim', 'ornament_shift', 'ornament_half',
    'ornament_colour', 'slot', 'level', 'glyph', 'strong', 'lv8', 'other_weak',
])
def test_10219_excludes_only_complete_aligned_icon_details(monkeypatch, bad):
    image = _meadow_icons()
    # 14:02:54: two false candidates inside the same tent and a third
    # at slot 2. Keep the original number of white glyph and level pixels.
    hits = [SimpleNamespace(icon=point, similarity=sim) for point, sim in (
        ((806, 195), .565), ((814, 220), .522), ((1163, 195), .496))]
    if bad == 'tent_shift':
        hits[0].icon = (807, 195)
    if bad == 'tent_half':
        image[186:244, 817:844] = 215
    if bad == 'tent_colour':
        image[193:198, 802:807] = (28, 178, 240)
    if bad == 'tent_trim':
        image[240:244, 800:825] = 38
    if bad == 'ornament_shift':
        hits[2].icon = (1164, 195)
    if bad == 'ornament_half':
        image[186:205, 1154:1163] = 38
    if bad == 'ornament_colour':
        image[194:199, 1160:1166] = 240
    if bad == 'slot':
        image[190:201, 1223:1232] = 80
    if bad == 'level':
        image[191:198, 1126:1131] = 208
    if bad == 'glyph':
        image[193:196, 1154:1157] = 246
    if bad == 'strong':
        hits[0].similarity = .636
    if bad in ('lv8', 'other_weak'):
        x, y = (988, 244) if bad == 'lv8' else (695, 259)
        hits.append(SimpleNamespace(icon=(x, y), similarity=.636 if bad == 'lv8' else .47))
        image[y:y+2, x:x+4] = 230
        image[y:y+2, x-30:x-28] = 219
    for hit in hits:
        x, y = hit.icon
        assert np.count_nonzero(image[y-9:y+10, x-9:x+10].min(axis=2) > 175) >= 8
        assert np.count_nonzero(image[y-6:y+7, x-40:x-9].min(axis=2) > 175) >= 4
    detector = Mock(return_value=hits)
    monkeypatch.setattr(totem_entry, 'kibo_plates', detector)
    assert totem_entry._meadow_plate(image) is (bad is not None)
    detector.assert_called_once_with(image, area=(475, 157, 1178, 360), similarity=.47)
