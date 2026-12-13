"""Reproduce the two PL20126 particles without keeping any account screenshots."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames import purification_glints as glints
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import SKIP


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20126)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    a = ui.device.image
    a[147:176, 330:420] = (97, 112, 149)
    a[161:165, 404:407] = (137, 152, 189)
    a[464:493, 426:516] = (135, 143, 179)
    a[478:482, 500:503] = (165, 173, 209)
    a[480, 500:503] = (179, 187, 223)
    ui.plates = [SimpleNamespace(icon=(405, 161), similarity=.717), SimpleNamespace(icon=(501, 478), similarity=.703)]
    ui.field_kibo_plates.return_value = ui.plates
    ui.field_special_kibo.return_value = None
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button, **kw: button == camps.MG_SUBMAP_CHALLENGE_CHECK
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = ui.is_field_combat.return_value = False
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_field_locked_on.return_value = False
    ui.nav_gate_at.return_value = False
    fix = SimpleNamespace(plane=101000, position=(424., 95.6), similarity=.935, inlier=.65, local=True, camera=270.)
    ui.minimap.update.return_value = fix
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(glints, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', Mock(return_value='0'))
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', Mock(return_value='3'))
    yield ui, spec, fix
    ui.camera_set.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'missing', 'jp', 'later', 'total', 'weak', 'strong', 'no_icon', 'third', 'upper_glyph', 'lower_glyph',
    'dark_label', 'cyan', 'neutral', 'contrast', 'solid', 'misplaced', 'drift', 'plane', 'stale', 'low', 'heading',
    'gate', 'popup', 'no_hud', 'combat', 'bar', 'lock', 'combo', 'special', 'close', 'mounted', 'flying',
    'reversed', None,
])
def test_20126_ambiguous_pairs_always_leave_and_exact_pair_can_only_wait(field, monkeypatch, bad):
    ui, spec, fix = field
    a = ui.device.image
    if bad == 'other':
        spec = minigame_spec(20128)
    if bad == 'missing':
        spec = None
    if bad == 'jp':
        monkeypatch.setattr(glints, 'game_lang', lambda: 'jp')
    if bad == 'later':
        camps.OCR_WAVE_CURRENT.ocr_single_line.return_value = '1'
    if bad == 'total':
        camps.OCR_WAVE_TOTAL.ocr_single_line.return_value = ''
    if bad in ('weak', 'strong'):
        ui.plates[1].similarity = .689 if bad == 'weak' else .726
    if bad == 'no_icon':
        del ui.plates[0].icon
    if bad == 'third':
        ui.plates.append(ui.plates[0])
    if bad == 'upper_glyph':
        a[161:164, 405:408] = (245, 245, 251)
    if bad == 'lower_glyph':
        a[478:480, 500:503] = (179, 187, 223)
    if bad == 'dark_label':
        a[155:164, 365:389] = (50, 60, 75)
    if bad == 'cyan':
        a[473:485, 492] = (45, 154, 223)
    if bad == 'neutral':
        a[480, 500] = (176, 176, 176)
    if bad == 'contrast':
        a[155:165, 396:400] = (133, 148, 185)
    if bad == 'solid':
        a[147:176, 330:420] = (97, 112, 149)
    if bad == 'misplaced':
        ui.plates[1].icon = (548, 515)
    if bad == 'drift':
        fix.position = (426., 95.6)
    if bad == 'plane':
        fix.plane = 100000
    if bad == 'stale':
        fix.local = False
    if bad == 'low':
        fix.similarity = .67
    if bad == 'heading':
        fix.camera = 152.
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'popup':
        ui.appear.side_effect = lambda *a, **k: True
    if bad == 'no_hud':
        ui.appear.side_effect = lambda *a, **k: False
    if bad == 'combat':
        ui.is_field_combat.return_value = True
    if bad == 'bar':
        monkeypatch.setattr(glints, 'enemy_bars', lambda _: [1])
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'combo':
        ui.is_combo.return_value = True
    if bad == 'special':
        ui.field_special_kibo.return_value = 'special'
    if bad == 'close':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'flying':
        ui.is_flying.return_value = True
    if bad == 'reversed':
        ui.plates.reverse()
    assert camps._purification_guard(ui, spec) == ('wait_pair' if bad in (None, 'reversed') else SKIP)
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('event', [
    'ordinary', 'no_prior', 'prior_combat', 'not_opening', 'persistent', 'partial', 'frozen', 'repeated', 'wild',
    'special', 'close', 'popup', 'off_hud', 'off_map', 'changed', 'lost', 'complete', 'clean',
])
def test_20126_no_action_or_credit_until_three_clean_frames_and_two_new_hud_reads(field, monkeypatch, event):
    ui, spec, fix = field
    reads = []
    ui.field_fight.return_value = 'avoid'
    count = 4 if event in ('partial', 'repeated') else 5

    def frames(**kw):
        assert kw['timeout'] == (12. if event == 'not_opening' else 18.)
        for i in range(0 if event != 'no_prior' else 1, 3 + count):
            ui.tick = i
            ui.device.image[120:180, 640:740] = 45 if event == 'frozen' else (i * 32) % 255
            pair = i in (1, 2) or (i == 4 and event == 'repeated') or (i >= 3 and event == 'persistent')
            ui.field_kibo_plates.return_value = ui.plates if pair else []
            ui.is_combo.return_value = bool((i >= 3 and not pair) or (i == 0 and event == 'prior_combat'))
            if i == 5:
                if event == 'wild':
                    ui.field_kibo_plates.return_value = [SimpleNamespace(icon=(405, 161), similarity=.88)]
                if event == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if event == 'close':
                    monkeypatch.setattr(camps, '_close_plate', lambda _: True)
                if event == 'popup':
                    ui.appear.side_effect = lambda *a, **k: True
                if event == 'off_hud':
                    ui.is_in_main.return_value = False
                if event == 'off_map':
                    fix.local = False
            ui.field_fight.assert_not_called()
            yield

    def current(_):
        reads.append(ui.tick)
        if ui.tick >= 6:
            return {'changed': '1', 'lost': '', 'complete': '3'}.get(event, '0')
        return '0'

    ui.loop.side_effect = frames
    camps.OCR_WAVE_CURRENT.ocr_single_line.side_effect = current
    if event in ('ordinary', 'not_opening'):
        site = None if event == 'ordinary' else spec
        assert camps._observe(ui, 3, event != 'not_opening', False, site) == (SKIP, None)
    else:
        assert camps.clear_camp(ui, spec) == SKIP
    ui.loop.assert_called_once()
    if event == 'clean':
        assert reads == [0, 1, 2, 6, 7]
        ui.field_fight.assert_called_once_with(provoke=False, timeout=100, shiny_action='abort')
    else:
        ui.field_fight.assert_not_called()
