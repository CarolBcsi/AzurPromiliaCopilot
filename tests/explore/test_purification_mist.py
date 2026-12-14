"""Reproduce the two landing flashes from geometry and colour, with no private images."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from tasks.explore.minigames import camps
from tasks.explore.minigames import purification_mist as mist
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import SKIP


def _flash(pl):
    a = np.zeros((720, 1280, 3), np.uint8)
    if pl == 20126:
        a[182:211, 699:789] = (76, 91, 128)
        a[196:200, 772:776] = (120, 135, 174)
        a[205:208, 784:787] = (133, 149, 189)
        a[206, 785:787] = (184, 209, 250)
    else:
        a[106:135, 267:357] = (74, 90, 130)
        a[120:126, 339:342] = (145, 161, 202)
        a[108:137, 435:525] = (91, 105, 145)
        a[121:129, 508:513] = (144, 156, 196)
        a[122:124, 508:513] = (207, 220, 247)
        a[205:234, 692:782] = (76, 91, 127)
        a[216:220, 756:758] = (110, 125, 163)
    return a


@pytest.fixture(params=[20126, 20128])
def arrival(request, monkeypatch):
    pl = request.param
    ui = Mock()
    spec = minigame_spec(pl)
    ui.device.image = _flash(pl)
    position, angle, centres = mist._LANDINGS[pl]
    fix = SimpleNamespace(plane=101000, position=position, camera=angle, local=True, similarity=.978, inlier=.68)
    ui.minimap.update.return_value = fix
    ui.field_special_kibo.return_value = None
    ui.plates = [SimpleNamespace(icon=p, similarity=.707) for p in centres]
    ui.field_kibo_plates.return_value = ui.plates
    ui.is_in_main.return_value = True
    for fn in (ui.is_field_combat, ui.is_combo, ui.is_auto_fighting, ui.is_mounted, ui.is_flying,
               ui.is_field_locked_on, ui.nav_gate_at):
        fn.return_value = False
    ui.hud = pl == 20126
    ui.popup = None
    ui.appear.side_effect = lambda button, **kw: button == ui.popup or (button == mist.MG_SUBMAP_CHALLENGE_CHECK
                                                                        and ui.hud)
    ui.now = 0.
    clock = SimpleNamespace(monotonic=lambda: ui.now)
    monkeypatch.setattr(camps, 'time', clock)
    monkeypatch.setattr(mist, 'time', clock)
    monkeypatch.setattr(mist, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', Mock(return_value='0'))
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', Mock(return_value='3'))
    yield ui, spec, fix
    for fn in (ui.device.click, ui.camera_set, ui._mg_move_to, ui.field_attack, ui.interact_until_gone,
               ui._mg_claim_all_rewards):
        fn.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'other', 'stale', 'jp', 'position', 'angle', 'weak', 'plane', 'global', 'gate', 'popup', 'reward',
    'bar', 'boss', 'combo', 'auto', 'battle', 'mounted', 'flying', 'lock', 'special', 'close', 'hud', 'strong',
    'missing_icon', 'other_hit', 'shift', 'duplicate', 'cyan', 'level', 'glyph', 'flat',
])
def test_suspect_plates_can_only_start_a_pause_in_the_measured_view(arrival, monkeypatch, bad):
    ui, spec, fix = arrival
    p = ui.plates[0]
    x, y = p.icon
    if bad == 'other':
        spec = minigame_spec(20127)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'jp':
        monkeypatch.setattr(mist, 'game_lang', lambda: 'jp')
    if bad == 'position':
        fix.position = fix.position[0] + .5, fix.position[1]
    if bad == 'angle':
        fix.camera += 20
    if bad == 'weak':
        fix.inlier = .55
    if bad == 'plane':
        fix.plane = 100000
    if bad == 'global':
        fix.local = False
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'popup':
        ui.popup = POPUP_CONFIRM
    if bad == 'reward':
        ui.popup = GET_REWARD
    if bad == 'bar':
        monkeypatch.setattr(mist, 'enemy_bars', lambda _: [1])
    if bad == 'boss':
        monkeypatch.setattr(mist, 'boss_hp_ratio', lambda _: .9)
    if bad == 'combo':
        ui.is_combo.return_value = True
    if bad == 'auto':
        ui.is_auto_fighting.return_value = True
    if bad == 'battle':
        ui.is_field_combat.return_value = True
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'flying':
        ui.is_flying.return_value = True
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'close':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    if bad == 'hud':
        ui.hud = not ui.hud
    if bad == 'strong':
        p.similarity = .8
    if bad == 'missing_icon':
        del p.icon
    if bad == 'other_hit':
        ui.plates.append(SimpleNamespace(icon=(560, 182), similarity=.712))
    if bad == 'shift':
        p.icon = x + 7, y
    if bad == 'duplicate':
        ui.plates.append(p)
    if bad == 'cyan':
        ui.device.image[y-2:y+4, x+5] = (37, 171, 235)
    if bad == 'level':
        ui.device.image[y-5:y+5, x-45:x-29] = (235, 243, 250)
    if bad == 'glyph':
        ui.device.image[y:y+2, x:x+2] = 241
    if bad == 'flat':
        ui.device.image[y-14:y+15, x-75:x+15] = (74, 91, 126)
    result = camps._purification_guard(ui, landing=spec)
    if bad == 'flat' and spec.id == 20126:
        # A featureless patch without cyan or highlights follows the existing weak-hit path.
        assert result == camps._purification_guard(ui) == 'wait'
    else:
        assert result == (SKIP if bad else 'wait_landing')
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('event', [
    'clean', 'one_hit', 'no_prior', 'not_opening', 'late', 'persistent', 'missing', 'changed', 'frozen', 'repeat',
    'stale', 'masked', 'combat_before', 'lock', 'special', 'wild', 'close', 'dialog', 'off_world', 'missing_total',
    'off_site', 'short',
])
def test_three_clean_frames_then_two_new_zero_wave_reads(arrival, monkeypatch, event):
    ui, spec, fix = arrival
    ui.field_fight.return_value = 'avoid'
    was_hud = ui.hud
    reads = []
    flash = ui.device.image.copy()

    def frames(**kw):
        assert kw['timeout'] == (12. if event == 'not_opening' else 18.)
        for i in range(1 if event == 'no_prior' else 0, 6 if event == 'short' else 7):
            ui.i = i
            ui.now = i * .45 if event != 'late' or i == 0 else i + 6.
            ui.device.image = flash.copy() if i == 1 else np.zeros_like(flash)
            shade = 0 if event == 'frozen' else 60 if event == 'repeat' and i == 6 else i * 30
            ui.device.image[120:180, 640:690] = shade
            ui.hud = was_hud if i <= 1 else event != 'missing'
            ui.is_combo.return_value = (event == 'combat_before' and i == 0) or (i >= 5 and event != 'missing')
            ui.field_kibo_plates.return_value = ui.plates[:1] if i == 1 and event == 'one_hit' else (
                ui.plates if i == 1 or i == 2 and event == 'persistent' else [])
            if event == 'masked' and i == 1:
                ui.device.image[120:124, 340:345] = 255
                ui.device.image[196:200, 772:776] = 255
            if i == 4:
                if event == 'special':
                    ui.field_special_kibo.return_value = 'special'
                if event == 'lock':
                    ui.is_field_locked_on.return_value = True
                if event == 'wild':
                    ui.field_kibo_plates.return_value = [SimpleNamespace(icon=(510, 122), similarity=.91)]
                if event == 'close':
                    monkeypatch.setattr(camps, '_close_plate', lambda _: True)
                if event == 'dialog':
                    ui.popup = POPUP_CONFIRM
                if event == 'off_world':
                    ui.is_in_main.return_value = False
                if event == 'stale':
                    fix.local = False
                if event == 'off_site':
                    fix.position = spec.pos[:2]
            ui.field_fight.assert_not_called()
            yield None

    def current(_):
        reads.append(ui.i)
        return '1' if event == 'changed' and ui.i >= 5 else '0'

    ui.loop.side_effect = frames
    camps.OCR_WAVE_CURRENT.ocr_single_line.side_effect = current
    camps.OCR_WAVE_TOTAL.ocr_single_line.side_effect = lambda _: '' if event == 'missing_total' and ui.i >= 5 else '3'
    if event == 'not_opening':
        assert camps._observe(ui, 3, False, False, spec) == (SKIP, None)
    else:
        assert camps.clear_camp(ui, spec) == SKIP
    if event in ('clean', 'one_hit'):
        assert reads[-3:] == [2, 5, 6]
        ui.field_fight.assert_called_once_with(provoke=False, timeout=100, shiny_action='abort')
    else:
        ui.field_fight.assert_not_called()


def _opening(arrival):
    ui, spec, fix = arrival
    fix.position = (423.21, 96.46) if spec.id == 20126 else (-355.63, 714.31)
    fix.camera = 347. if spec.id == 20126 else 287.7
    ui.is_hp_bar.return_value = ui.hud = True
    ui.hp_ratio.return_value = .88
    ui.device.image[:] = (145, 156, 196)
    points = ((478, 365), (523, 530), (354, 531)) if spec.id == 20126 else ((346, 218), (298, 498), (383, 566))
    for x, y in points:
        ui.device.image[y-3:y+3, x-2:x+3] = 224, 233, 250
    ui.plates = [SimpleNamespace(icon=p, similarity=.711) for p in points]
    ui.field_kibo_plates.return_value = ui.plates
    return ui, spec, fix


@pytest.mark.parametrize('bad', [
    None, 'special', 'close', 'plate', 'label', 'ring', 'unknown', 'two', 'duplicate', 'popup', 'auto', 'combo',
    'early', 'wave', 'absent', 'outside', 'hp', 'wrong_plane', 'global', 'gate', 'stale', 'jp', 'no_mist',
])
def test_three_specks_at_an_active_core_can_only_request_a_pause(arrival, monkeypatch, bad):
    ui, spec, fix = _opening(arrival)
    x, y = ui.plates[0].icon
    if bad == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'close':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    if bad == 'plate':
        ui.plates[1].similarity = .76
    if bad == 'label':
        ui.device.image[y-3:y+4, x-50:x-28] = 54
    if bad == 'ring':
        ui.device.image[y-8:y+9, x-3:x] = 117, 200, 237
    if bad == 'unknown':
        ui.plates[0].icon = None
    if bad == 'two':
        ui.plates.pop()
    if bad == 'duplicate':
        ui.plates[1] = ui.plates[0]
    if bad == 'popup':
        ui.popup = POPUP_CONFIRM
    if bad == 'auto':
        ui.is_auto_fighting.return_value = True
    if bad == 'combo':
        ui.is_combo.return_value = True
    if bad == 'wave':
        monkeypatch.setattr(mist, '_zero', lambda _: False)
    if bad == 'absent':
        ui.hud = False
    if bad == 'outside':
        fix.position = (spec.pos[0] + 3., spec.pos[1])
    if bad == 'hp':
        ui.hp_ratio.return_value = .2
    if bad == 'wrong_plane':
        fix.plane = 100000
    if bad == 'global':
        fix.local = False
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'stale':
        spec = replace(spec, objects=())
    if bad == 'jp':
        monkeypatch.setattr(mist, 'game_lang', lambda: 'jp')
    if bad == 'no_mist':
        ui.device.image[:, 540:] = (65, 123, 80)
    guard = camps._purification_guard(ui, first=None if bad == 'early' else spec)
    if bad:
        assert guard == SKIP
    else:
        assert isinstance(guard, mist.LandingPause)
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('case', [
    None, 'turn', 'slide', 'repeated', 'frame', 'before', 'late', 'skip', 'combat_lock', 'new_plate', 'wave',
])
def test_three_fresh_clear_frames_then_two_new_readings_after_full_field_mist(arrival, case):
    ui, spec, fix = _opening(arrival)
    scene = ui.device.image.copy()
    reads = []

    def frames(**kw):
        for i in range(6):
            ui.i = i
            ui.now = .38 * i + (2.5 if case == 'late' else 0.)
            ui.device.image = scene.copy()
            ui.device.image[120:180, 640:690] = 30 * (4 if case == 'frame' and i == 5 else i)
            ui.field_kibo_plates.return_value = ui.plates if i == 0 or i == 1 and case == 'repeated' else []
            if i == 3:
                if case == 'turn':
                    fix.camera += 14.
                if case == 'slide':
                    fix.position = fix.position[0] + .7, fix.position[1]
                if case == 'skip':
                    ui.hud = False
                if case == 'new_plate':
                    ui.field_kibo_plates.return_value = [SimpleNamespace(icon=(505, 200), similarity=.99)]
                if case == 'combat_lock':
                    ui.is_field_locked_on.return_value = True
            ui.is_combo.return_value = i >= 4
            yield

    def current(_):
        reads.append(ui.i)
        return '1' if case == 'wave' and ui.i >= 4 else '0'

    ui.loop.side_effect = frames
    camps.OCR_WAVE_CURRENT.ocr_single_line.side_effect = current
    result = camps._observe(ui, 3, opening=case != 'before', spec=spec)
    assert result == (('combat', 0) if not case else (SKIP, None))
    if not case:
        assert reads == [0, 1, 4, 5]
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'no_approach', 'high_score', 'near', 'extra', 'level', 'glyph', 'ring', 'motion', 'light', 'header',
    'health', 'special', 'danger', 'combat', 'bar', 'position', 'camera', 'mounted', 'lost', 'boss', 'hp_missing',
])
def test_falling_spark_only_pauses_for_a_new_challenge_read(arrival, monkeypatch, bad):
    ui, spec, fix = arrival
    fix.position = (-354.68, 713.55)
    fix.camera = 283.
    ui.is_hp_bar.return_value = bad != 'hp_missing'
    ui.hp_ratio.return_value = .5 if bad == 'health' else 1.
    ui.hud = bad == 'header'
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_field_locked_on.return_value = bad == 'danger'
    ui.field_special_kibo.return_value = ('rare',) if bad == 'special' else None
    if bad == 'lost':
        fix.local = False
    if bad == 'position':
        fix.position = (-356.35, 713.4)
    if bad == 'camera':
        fix.camera = 163.
    image = ui.device.image = np.full((720, 1280, 3), (98, 111, 148), np.uint8)
    image[249:255, 507:511] = (146, 160, 197)
    image[251:254, 508:510] = (198, 208, 240)
    if bad == 'level':
        image[244:253, 465:482] = 15
    if bad == 'glyph':
        image[247:257, 504:514] = 225
    if bad == 'ring':
        image[243:245, 505:513] = (16, 200, 254)
    if bad == 'light':
        image[135:265] = 230
    if bad == 'motion':
        image[265:268, 517:522] = (154, 168, 201)
    if bad == 'bar':
        monkeypatch.setattr(mist, 'enemy_bars', lambda _: [object()])
    if bad == 'boss':
        monkeypatch.setattr(mist, 'boss_hp_ratio', lambda _: .9)
    ui.plates[:] = [SimpleNamespace(icon=(509, 252), similarity=.75 if bad == 'high_score' else .72)]
    if bad == 'extra':
        ui.plates.append(ui.plates[0])
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'near')
    guard = camps._purification_guard(ui, first=None if bad == 'no_approach' else spec)
    if spec.id != 20128 or bad:
        assert not isinstance(guard, mist.LandingPause)
        return
    assert isinstance(guard, mist.LandingPause)
    ui.plates.clear()
    assert guard.check(ui, spec) == 'wait'
    ui.hud = True
    for i in range(4):
        image[400:540, 500:600] = i * 50
        ui.now += .5
        assert guard.check(ui, spec) == ('wait' if i < 3 else None)
    camps.OCR_WAVE_CURRENT.ocr_single_line.assert_called_once()
    ui.field_fight.assert_not_called()


def test_header_after_three_seconds_cannot_clear_a_pre_wave_flash(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20128)
    ui.device.image = _flash(spec.id)
    ui.is_field_combat.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.appear.return_value = False
    monkeypatch.setattr(mist, '_at_landing', lambda *a: True)
    monkeypatch.setattr(mist, 'time', SimpleNamespace(monotonic=lambda: 0.))
    pause = mist.LandingPause(ui.device.image)
    assert pause.check(ui, spec) == 'wait'
    monkeypatch.setattr(mist, 'time', SimpleNamespace(monotonic=lambda: 3.1))
    ui.appear.return_value = True
    assert pause.check(ui, spec) == SKIP
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
