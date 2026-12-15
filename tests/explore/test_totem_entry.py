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
    ui.field_kibo_plates.return_value = []
    # Stacking attacks nothing: only a special kibo stops the entry, a plain plate is logged.
    ui.field_special_kibo.side_effect = lambda: ('special',) if case in ('rare', 'wild') or (
        case == 'plate_after' and pulse.called) else None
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
    'drift_row', 'unknown_then_build', 'passive', None,
])
def test_10219_northwest_landing_needs_two_fresh_build_rows_and_an_uncontested_pedestal(monkeypatch, bad):
    # The measured stance path, after the build row was not in reach on arrival (see test_10219_build_row_*).
    monkeypatch.setattr(totem_entry, '_build_row_in_reach', lambda *a: False)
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
    # Stacking attacks nothing: the former plate risks now come from a special kibo, a plain plate only logs
    # ('passive': a wild plate, a close plate and the weak meadow plate on every frame).
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad in ('special', 'wild', 'close', 'weak') or (
        bad == 'after_wild' and ui.i > 1) or (bad == 'after_weak' and ui.i == 3) else None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'passive' else []
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(totem_entry, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(totem_entry, 'game_lang', lambda: 'cn')
    monkeypatch.setattr('module.base.lang.game_lang', lambda: 'cn')
    monkeypatch.setattr(totem_entry, 'walk_pulse', Mock())
    monkeypatch.setattr(totem_entry, '_close_plate', lambda _: bad == 'passive')
    monkeypatch.setattr(totem_entry, 'enemy_bars', lambda _: [1] if bad == 'bar' else [])
    monkeypatch.setattr(totem_entry, 'boss_hp_ratio', lambda _: .9 if bad == 'boss' else None)

    def frames(**kw):
        assert not kw['skip_first']
        for ui.i in range(3 if bad == 'single' else 4):
            clock.now = .5 * ui.i + (2. if bad == 'stale' and ui.i == 3 else 0.)
            ui.device.image = np.full((720, 1280, 3), 30, np.uint8)
            ui.device.image[120:280, 240:420] = 50 if bad == 'frozen' else 50 * ui.i
            if bad in ('weak', 'passive') or (bad == 'after_weak' and ui.i == 3):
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
    # 15:23:42: the exact build row is in reach whatever the facing ('old_heading').
    assert result is (bad in (None, 'available', 'old_heading', 'passive'))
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


def _small_tent(x, y, w, dx, dy):
    import cv2

    image = np.full((720, 1280, 3), 38, np.uint8)
    template = _meadow_icons()[186:244, 787:844]
    tent = cv2.resize(template, (w, round(w * 58 / 57)), interpolation=cv2.INTER_AREA)
    u, v = x-dx, y-dy
    image[v:v+len(tent), u:u+w] = tent
    image[347:380, 740:930] = 230
    # Bright pixels on the white tent rim inside the putative level row.
    level = image[y-6:y+7, x-40:x-9]
    level[:] = 194, 109, 82
    if dy == 30:
        level[:10, :10] = level[:10, -10:] = 230, 219, 204
    else:
        level[:, 11:21] = 230, 219, 204
    return image


@pytest.mark.parametrize('point,scale,offset', [
    ((739, 316), 49, (16, 9)), ((731, 329), 47, (14, 12)), ((737, 321), 49, (16, 10)),
    ((736, 322), 49, (15, 11)), ((737, 320), 49, (16, 9)), ((746, 337), 49, (23, 30)),
])
def test_10219_build_seam_is_not_a_blanket_exclusion(monkeypatch, point, scale, offset):
    image = _small_tent(*point, scale, *offset)
    hit = SimpleNamespace(icon=point, similarity=.51)
    monkeypatch.setattr(totem_entry, 'kibo_plates', lambda *a, **k: [hit])
    assert totem_entry._meadow_plate(image)
    assert not totem_entry._meadow_plate(image, build=True)


@pytest.mark.parametrize('bad', [
    'shift', 'cyan', 'weak', 'lv8', 'other', 'obscured', 'no_rim', 'rim_text', 'incomplete', 'off_site',
])
def test_10219_uncertain_tent_or_any_other_plate_still_vetoes(monkeypatch, bad):
    x, y = 737, 320
    image = _small_tent(x, y, 49, 16, 9)
    hit = SimpleNamespace(icon=(x, y), similarity=.507)
    hits = [hit]
    if bad == 'shift':
        hit.icon = x+2, y
    if bad == 'cyan':
        image[y:y+2, x+2:x+4] = (51, 135, 174)
    if bad in ('weak', 'lv8'):
        hit.similarity = .54 if bad == 'weak' else .636
    if bad == 'other':
        hits.append(SimpleNamespace(icon=(988, 244), similarity=.47))
        image[244:246, 988:992] = 230
        image[244:246, 958:960] = 219
    if bad == 'obscured':
        image[311:329, 748:772] = 175
    if bad == 'no_rim':
        image[y-4:y+7, x-40:x-9] = 60
    if bad == 'rim_text':
        image[y:y+3, x-39:x-32] = 232
    if bad == 'incomplete':
        image[311:320, 721:770] = 70
    if bad == 'off_site':
        image = np.roll(image, 120, axis=1)
        hit.icon = x+120, y
    monkeypatch.setattr(totem_entry, 'kibo_plates', lambda *a, **k: hits)
    assert totem_entry._meadow_plate(image)
    assert totem_entry._meadow_plate(image, build=True)


@pytest.mark.parametrize('bad', [
    None, 'cold', 'one_after', 'all_slow', 'hidden', 'plate', 'other', 'missing', 'ordinary', 'stale',
])
def test_10219_northern_build_tent_needs_new_reads_after_a_slow_ocr(monkeypatch, bad):
    spec = minigame_spec(10219)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = Mock()
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.is_combo.return_value = False
    ui.is_auto_fighting.return_value = ui.is_field_combat.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.is_field_locked_on.return_value = ui.appear.return_value = False
    ui.hp_ratio.return_value = 1.
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 127.785
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'ordinary' and ui.index == 1 else []
    ui.minimap.update.return_value = SimpleNamespace(plane=100000, local=True, position=(-277.59, -506.04),
                                                     camera=343., rotation=153., similarity=.98, inlier=.73)
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(totem_entry, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(totem_entry, 'walk_pulse', Mock())

    def frames(**kw):
        for i in range(3):
            clock.now = float(i)
            ui.index = i
            image = _small_tent(737, 320, 49, 16, 9)
            image[150:200, 300:370] = 60*i
            if i == 1 and bad == 'hidden':
                image[311:328, 750:760] = 46
            ui.device.image = image
            yield

    def rows(image):
        if bad == 'all_slow' or (ui.index == 0 and bad == 'cold') or (ui.index == 1 and bad == 'one_after'):
            clock.now += .7
        if bad == 'missing':
            return []
        if bad == 'stale':
            ui.device.image = image.copy()
        text = '拆除祖赞卡之梯' if ui.index == 1 and bad == 'other' else '搭建祖赞卡之梯'
        return [SimpleNamespace(ocr_text=text, center=(848, 365), score=1., button=ui.index)]

    def plates(image, **kw):
        hits = [SimpleNamespace(icon=(737, 320), similarity=.507)]
        if bad == 'plate' and ui.index == 1:
            hits.append(SimpleNamespace(icon=(988, 244), similarity=.47))
            image[244:247, 988:992] = 230
            image[244:247, 958:960] = 219
        return hits

    ui.loop.side_effect = frames
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(totem_entry, 'kibo_plates', plates)
    # A plain plate, also the weak meadow one beside a hidden tent, is logged and the build goes on.
    passive = (None, 'cold', 'hidden', 'plate', 'ordinary')
    assert totem_entry._meadow_entry(ui, spec, base) is (bad in passive)
    if bad in passive:
        ui.device.click.assert_called_once_with(2 if bad == 'cold' else 1)
    else:
        ui.device.click.assert_not_called()
    totem_entry.walk_pulse.assert_not_called()


@pytest.mark.parametrize('case', ['ok', 'one_read', 'demolish', 'special', 'bar', 'far', 'off_slot', 'passive'])
def test_10219_build_row_in_reach_opens_without_the_stance(monkeypatch, case):
    """08:19 wave cl: 搭建祖赞卡之梯 offered at (-277.55,-505.91) with the camera at 321, outside 335±12."""
    spec = minigame_spec(10219)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.appear.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.is_field_combat.return_value = False
    ui.field_special_kibo.return_value = 'rare' if case == 'special' else None
    ui.field_kibo_plates.return_value = [1] if case == 'passive' else []
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.update.return_value = SimpleNamespace(
        position=(-280.0, -503.0) if case == 'far' else (-277.55, -505.91), local=True, plane=spec.plane)
    ui.loop.side_effect = lambda **kw: iter(range(1 if case == 'one_read' else 3))
    monkeypatch.setattr(totem_entry, 'enemy_bars', lambda _: [1] if case == 'bar' else [])
    monkeypatch.setattr(totem_entry, '_close_plate', lambda _: False)

    def rows(_):
        out = [SimpleNamespace(ocr_text='搭建祖赞卡之梯', center=(849, 412 if case == 'off_slot' else 364),
                               score=1., button='build')]
        if case == 'demolish':
            out.append(SimpleNamespace(ocr_text='拆除祖赞卡之梯', center=(849, 412), score=1., button='x'))
        return out

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    opened = case in ('ok', 'passive', 'off_slot')
    assert totem_entry._build_row_in_reach(ui, spec, base) is opened
    if opened:
        ui.device.click.assert_called_once_with('build')
    else:
        ui.device.click.assert_not_called()
