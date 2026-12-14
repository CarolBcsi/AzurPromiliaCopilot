"""The PL20100 preview is separate from build, start, teardown and payment confirmations."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.ocr.ocr import BoxedResult
from tasks.explore.minigames import runner, totem_entry, totem_pillow as pillow
from tasks.explore.minigames.data import minigame_spec


@pytest.fixture
def pillow_ui(monkeypatch):
    spec = minigame_spec(20100)
    ui = Mock()
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    for fn in (ui._mg_is_challenge_hud, ui.appear, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_combo,
               ui.is_auto_fighting, ui.is_field_locked_on, ui.nav_gate_at):
        fn.return_value = False
    ui.joystick.is_down = False
    ui.hp_ratio.return_value = 1.
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.fix = SimpleNamespace(plane=spec.plane, position=(-98.51, 622.22), camera=133.9, rotation=145.,
                             similarity=.98, inlier=.55, local=True)
    ui.minimap.update.return_value = ui.fix
    ui.row = BoxedResult((789, 351, 862, 377), '堆叠抱枕', .997)
    ui.now = 0.
    ui.second = lambda: None
    ui.frames = 2
    ui.delta = 64

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(ui.frames):
            ui.index = i
            ui.now += .5
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 260:360] = ui.index * ui.delta
            if ui.index == 1:
                ui.second()
            ui.device.click.assert_not_called()
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(pillow, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(pillow, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(pillow, '_pedestal_floor', lambda *a: True)
    monkeypatch.setattr(pillow, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(totem_entry, '_close_plate', lambda _: False)
    monkeypatch.setattr(pillow, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(pillow, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(pillow, 'boss_active_layer_ratio', lambda _: None)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', Mock(return_value=[ui.row]))
    return ui, spec


@pytest.fixture
def entry(pillow_ui):
    ui, spec = pillow_ui
    yield ui, spec
    ui.device.key_back.assert_not_called()
    ui.appear_then_click.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_dismiss_intro.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'angle', 'no_cone', 'one', 'gate', 'stale', 'plate', 'unknown', 'old', 'drift', 'no_turn', 'one_row',
])
def test_025759_north_edge_needs_two_independent_views_before_and_after_turn(entry, monkeypatch, bad):
    ui, spec = entry
    ui.frames = {'one': 1, 'stale': 2, 'one_row': 4}.get(bad, 5)
    ui.fix.position, ui.fix.rotation, ui.fix.camera = (-97.53, 622.94), 96., 344.
    ui.delta = 44

    def cone(tracker, fix, image, expected):
        assert expected == 344.
        return None if bad == 'no_cone' else 343.8

    def pulse(device, direction, ms):
        assert ui.index == 1 and ms == 110 and -183. < direction < -166.
        ui.fix.position = (-97.48, 622.6) if bad != 'drift' else (-97.21, 621.66)
        if bad != 'no_turn':
            ui.fix.rotation = 166.
        if bad == 'plate':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks

    def changed():
        if bad == 'angle':
            ui.fix.camera = 44.
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'stale':
            ui.now += 2.

    def rows(_):
        if bad == 'old' or bad == 'unknown' and ui.index >= 3:
            return [BoxedResult(ui.row.box, '推倒抱枕', .999)]
        return [] if ui.index < 3 else [ui.row]

    ui.second = changed
    monkeypatch.setattr(pillow, '_east_cone', cone)
    test_pulse = Mock(side_effect=pulse)
    monkeypatch.setattr(pillow, 'walk_pulse', test_pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert test_pulse.call_count == int(bad in (None, 'plate', 'drift', 'unknown', 'no_turn', 'one_row'))
    assert ui.device.click.call_count == int(bad is None)


def test_140831_western_stand_only_opens_the_preview(entry):
    ui, spec = entry
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    assert pillow.open_pillow(ui, spec, base)
    ui.device.click.assert_called_once()
    assert ui.device.click.call_args.args[0].area == ui.row.box
    assert ui.field_special_kibo.call_count == ui.field_kibo_plates.call_count == 2


@pytest.mark.parametrize('outer', [False, True])
@pytest.mark.parametrize('bad', [
    None, 'angle', 'no_cone', 'one', 'gate', 'stale', 'plate', 'unknown', 'old', 'drift', 'no_turn', 'one_row',
])
def test_recheck_both_inner_cones_and_a_new_build_row(entry, monkeypatch, bad, outer):
    ui, spec = entry
    ui.frames = {'one': 1, 'stale': 2, 'one_row': 4}.get(bad, 5)
    ui.fix.position, ui.fix.rotation, ui.fix.camera = (-96.83, 622.89), 95., None
    if outer:
        ui.fix.position, ui.fix.rotation, ui.fix.camera = (-96.05, 623.), 85., 346.9
    ui.delta = 44

    def cone(tracker, fix, image, expected):
        assert expected == (346. if outer else 336.)
        return None if bad == 'no_cone' else expected + .3

    def pulse(device, direction, ms):
        assert ui.index == 1 and ms == 110
        assert -128. < direction < -114. if outer else -143. < direction < -127.
        ui.fix.position = (-96.98, 622.57) if bad != 'drift' else (-97.21, 621.66)
        if outer and bad != 'drift':
            ui.fix.position = (-96.35, 622.68)
        if bad != 'no_turn':
            ui.fix.rotation = 222. if outer else 198.
        if bad == 'plate':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks

    def changed():
        if bad == 'angle':
            ui.fix.camera = 44.
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'stale':
            ui.now += 2.

    def rows(_):
        if bad == 'old' or bad == 'unknown' and ui.index >= 3:
            return [BoxedResult(ui.row.box, '推倒抱枕', .999)]
        return [] if ui.index < 3 else [ui.row]

    ui.second = changed
    monkeypatch.setattr(pillow, '_east_cone', cone)
    test_pulse = Mock(side_effect=pulse)
    monkeypatch.setattr(pillow, 'walk_pulse', test_pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert test_pulse.call_count == int(bad in (None, 'plate', 'drift', 'unknown', 'no_turn', 'one_row'))
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    None, 'angle', 'moving', 'stale', 'blocked', 'late_plate', 'gate', 'late_turn', 'still_away',
    'one_row', 'other_row', 'two_rows', 'one_frame', 'not_closer',
])
def test_184118_two_cones_after_eastern_overshoot_only_turn_to_reread(entry, monkeypatch, bad):
    ui, spec = entry
    ui.frames = {'one_frame': 1, 'stale': 2}.get(bad, 5)
    ui.delta = 44
    ui.fix.position, ui.fix.rotation, ui.fix.camera = (-95.19, 621.47), 121., 34.
    monkeypatch.setattr(pillow, '_east_cone', lambda *args: None if bad == 'angle' else 354.5)

    def changed():
        ui.fix.camera = 355.
        if bad == 'moving':
            ui.fix.position = (-95.53, 621.33)
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'stale':
            ui.now += 2.

    def pulse(device, direction, ms):
        assert ui.index == 1 and device is ui.device and ms == 320 and -80 <= direction <= -70
        if bad != 'not_closer':
            ui.fix.position = (-96.12, 621.52)
        if bad != 'still_away':
            ui.fix.rotation = 276.
        if bad == 'late_plate':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks

    def rows(_):
        if bad == 'blocked':
            return [ui.row]
        if ui.index < 3 or (bad == 'one_row' and ui.index == 4):
            return []
        if bad == 'other_row':
            return [BoxedResult(ui.row.box, '推倒抱枕', .999)]
        if bad == 'two_rows':
            return [ui.row, ui.row]
        if bad == 'late_turn' and ui.index == 4:
            ui.fix.camera = 128.
        return [ui.row]

    ui.second = changed
    test_pulse = Mock(side_effect=pulse)
    monkeypatch.setattr(pillow, 'walk_pulse', test_pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert test_pulse.call_count == int(bad not in ('angle', 'moving', 'gate', 'stale', 'blocked', 'one_frame'))
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    None, 'single', 'motion', 'heading', 'gate', 'stale', 'plate', 'unknown', 'demo', 'drift', 'no_turn',
    'no_offer', 'just_one',
])
def test_north_stop_needs_a_new_offer_after_the_turn(entry, monkeypatch, bad):
    ui, spec = entry
    ui.frames = {'single': 1, 'stale': 2, 'just_one': 4}.get(bad, 5)
    ui.fix.position, ui.fix.rotation, ui.fix.camera = (-97.72, 622.84), 101., 30.
    ui.delta = 44

    def pulse(device, direction, ms):
        assert ui.index == 1 and ms == 110 and 124. <= direction <= 136.
        ui.fix.position = (-97.5, 622.5) if bad != 'drift' else (-97.23, 621.6)
        if bad != 'no_turn':
            ui.fix.rotation = 157.
        if bad == 'plate':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks

    def changed():
        if bad == 'motion':
            ui.fix.position = (-97.12, 622.91)
        if bad == 'heading':
            ui.fix.camera = 347.
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'stale':
            ui.now += 2.

    def rows(_):
        if bad == 'unknown' or bad == 'demo' and ui.index >= 3:
            return [BoxedResult(ui.row.box, '推倒抱枕', .999)]
        return [] if ui.index < 3 or bad == 'no_offer' else [ui.row]

    ui.second = changed
    test_pulse = Mock(side_effect=pulse)
    monkeypatch.setattr(pillow, 'walk_pulse', test_pulse)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert test_pulse.call_count == int(bad in (None, 'plate', 'drift', 'demo', 'no_turn', 'no_offer', 'just_one'))
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [None, 'coast', 'angle', 'back', 'turn', 'near', 'wild', 'unclear', 'demolish'])
def test_eastern_pillow_prompt_after_coasting(entry, monkeypatch, bad):
    ui, spec = entry
    ui.fix.position = (-96.12, 622.24)
    ui.fix.camera, ui.fix.rotation = 64., 223.
    ui.frames = 2 if bad == 'coast' else 3

    def coast():
        ui.fix.position = (-96.76, 622.36)
        if bad == 'angle':
            ui.fix.camera = 28.
        if bad == 'back':
            ui.fix.rotation = 50.
        if bad == 'turn':
            ui.fix.rotation = 200.
        if bad == 'near':
            ui.fix.position = (-96.88, 622.09)
        if bad == 'wild':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks
        if bad == 'unclear':
            ui.fix.inlier = .4
        if bad == 'demolish':
            monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr',
                                Mock(return_value=[BoxedResult((789, 351, 862, 377), '推倒抱枕', .997)]))

    ui.second = coast
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'base', 'jp', 'no_nav', 'once', 'frozen', 'noise', 'stale_frame', 'interrupted',
    'lost', 'plane', 'low_fix', 'turn', 'camera', 'wrong_side', 'drift', 'no_rotation', 'face_away',
    'wrong_floor', 'gate', 'popup', 'rewards', 'drawer', 'running', 'paused', 'world', 'wild', 'special',
    'close', 'enemy', 'boss', 'mounted', 'flying', 'locked', 'battle', 'auto', 'combo', 'held', 'hp', 'saddle',
])
def test_no_turn_or_tap_from_an_empty_or_unconfirmed_view(entry, monkeypatch, bad):
    ui, spec = entry
    base = pillow._BASE
    if bad == 'other':
        spec = minigame_spec(10219)
    if bad == 'stale':
        spec = replace(spec, int_param='')
    if bad == 'base':
        base = spec.pos
    if bad == 'jp':
        monkeypatch.setattr(pillow, 'game_lang', lambda: 'jp')
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'once':
        ui.frames = 1
    if bad in ('frozen', 'noise'):
        ui.delta = 0 if bad == 'frozen' else 5

    def changed():
        if bad == 'stale_frame':
            ui.now += 2.
        if bad == 'interrupted':
            def replace_frame(frame):
                ui.device.image = frame.copy()
                return [ui.row]

            monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', replace_frame)
        if bad == 'lost':
            ui.fix.local = False
        if bad == 'plane':
            ui.fix.plane = 100000
        if bad == 'low_fix':
            ui.fix.inlier = .3
        if bad == 'turn':
            ui.fix.rotation = 119.
        if bad == 'camera':
            ui.fix.camera = 154.
        if bad == 'wrong_side':
            ui.fix.position = (-96.88, 623.01)
        if bad == 'drift':
            ui.fix.position = (-98.84, 622.22)
        if bad == 'no_rotation':
            ui.fix.position, ui.fix.rotation = (-96.74, 621.33), None
        if bad == 'face_away':
            ui.fix.rotation = 328.
        if bad == 'wrong_floor':
            monkeypatch.setattr(pillow, '_pedestal_floor', lambda *a: False)
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        overlay = {'popup': pillow.POPUP_CONFIRM, 'rewards': pillow.GET_REWARD, 'drawer': pillow.MG_DRAWER_START,
                   'running': pillow.MG_TOTEM_CHECK, 'paused': pillow.MG_TOTEM_PAUSED}.get(bad)
        if overlay:
            ui.appear.side_effect = lambda a: a == overlay
        if bad == 'world':
            ui.is_in_main.return_value = False
        if bad == 'wild':
            ui.field_special_kibo.return_value = 'special'  # a plain plate no longer blocks
        if bad == 'special':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'close':
            ui.field_special_kibo.return_value = 'special'  # a plain close plate no longer blocks
        if bad == 'enemy':
            monkeypatch.setattr(pillow, 'enemy_bars', lambda _: [1])
        if bad == 'boss':
            monkeypatch.setattr(pillow, 'boss_active_layer_ratio', lambda _: .8)
        for name, fn in (('mounted', ui.is_mounted), ('flying', ui.is_flying), ('locked', ui.is_field_locked_on),
                         ('battle', ui.is_field_combat), ('auto', ui.is_auto_fighting), ('combo', ui.is_combo)):
            if name == bad:
                fn.return_value = True
        if bad == 'held':
            ui.joystick.is_down = True
        if bad == 'hp':
            ui.hp_ratio.return_value = .8
        if bad == 'saddle':
            monkeypatch.setattr(pillow, '_saddle_colour', lambda _: 'yellow')

    ui.second = changed
    assert not pillow.open_pillow(ui, spec, base)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('first,second,expected', [(.9, .42, True), (.9, .9, False), (.35, .9, False),
                                                  (1.3, .32, False), (1.11, .38, False)])
def test_slow_west_observation_never_authorises_input_on_its_own(entry, monkeypatch, first, second, expected):
    ui, spec = entry

    def rows(_):
        ui.now += second if ui.index else first
        return [ui.row]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is expected
    assert ui.device.click.call_count == int(expected)


@pytest.mark.parametrize('bad', [
    '推倒抱枕', '拆除祖赞卡之梯', '搭建祖赞卡之梯', '再次堆叠抱枕', '重新搭建', '重置', '重试', '挑战开始',
    '购买', '消耗秘虹晶', '堆叠抱', '确认', 'empty', 'mixed', 'weak', 'late', 'moved', 'long', 'second_only',
])
def test_exact_build_row_never_matches_an_alternative_action(entry, monkeypatch, bad):
    ui, spec = entry

    def rows(_):
        if bad == 'second_only':
            return [] if not ui.index else [ui.row]
        if bad == 'empty':
            return []
        if bad == 'mixed':
            return [ui.row, BoxedResult((800, 200, 872, 225), '推倒抱枕', .99)]
        if bad == 'weak':
            return [BoxedResult(ui.row.box, ui.row.ocr_text, .89)]
        if bad == 'moved':
            return [BoxedResult((796, 351, 869, 377), ui.row.ocr_text, .99)] if ui.index else [ui.row]
        if bad == 'long':
            return [BoxedResult((759, 351, 891, 377), ui.row.ocr_text, .99)]
        if bad == 'late':
            ui.now += .8
            return [ui.row]
        return [BoxedResult(ui.row.box, bad, .99)] if not ui.index else [ui.row]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert not pillow.open_pillow(ui, spec, pillow._BASE)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'angle', 'origin', 'unknown', 'deletion', 'extra', 'no_star', 'unread', 'wrong_location', 'covered', 'frozen',
])
def test_southwest_exact_offer_and_independent_quest_marker(entry, monkeypatch, bad):
    ui, spec = entry
    ui.fix.position = (-98.35, 621.34) if bad != 'origin' else (-98.31, 620.94)
    ui.fix.camera, ui.fix.rotation = 263. if bad != 'angle' else 240., 85.
    if bad == 'frozen':
        ui.delta = 0
    star = Mock()
    star.area.center.return_value = (913, 503) if bad != 'wrong_location' else (895, 517)
    tile = Mock()
    tile.match_template.return_value = star if bad != 'no_star' else None
    tile.match_template_white.return_value = bad != 'covered'
    monkeypatch.setattr(pillow, 'get_button', lambda _: SimpleNamespace(templates=[tile]))
    pin = BoxedResult((889, 525, 938, 544), '939m' if bad != 'unknown' else '确认', .5 if bad == 'unread' else .998)
    row = BoxedResult(ui.row.box, '推倒抱枕', .995) if bad == 'deletion' else ui.row
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr',
                        lambda _: [row, pin, pin] if bad == 'extra' else [row, pin])
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    None, 'no_ocr_icon', 'unknown', 'no_icon', 'frozen', 'overlay', 'wrong_action', 'distance', 'weak', 'misplaced',
])
def test_white_tent_above_1m_is_not_an_extra_action(entry, monkeypatch, bad):
    from module.base.button import get_button

    ui, spec = entry
    ui.fix.position = (-98.33, 622.2)
    ui.fix.rotation = 116.
    tile = get_button(pillow.MG_PILLOW_MARKER).templates[0].image
    icon = BoxedResult((953, 485, 981, 523), '确认' if bad == 'unknown' else '杰', .5)
    number = BoxedResult((954, 519, 976, 541), '2m' if bad == 'distance' else '1m', .6 if bad == 'weak' else .999)
    row = BoxedResult(ui.row.box, '推倒抱枕', .997) if bad == 'wrong_action' else ui.row
    if bad == 'frozen':
        ui.delta = 0

    def read(image):
        if bad != 'no_icon':
            x = 935 if bad == 'misplaced' else 954
            image[489:517, x:x+24] = tile
        if bad == 'overlay':
            return [row, icon, number, row]
        return [row, number] if bad == 'no_ocr_icon' else [row, icon, number]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad in (None, 'no_ocr_icon'))
    assert ui.device.click.call_count == int(bad in (None, 'no_ocr_icon'))


@pytest.mark.parametrize('bad', [None, 'stale', 'rotation', 'camera', 'shift', 'low_fix', 'demo', 'gate', 'frozen'])
def test_short_west_coast_keeps_a_visible_offer_without_another_turn(entry, monkeypatch, bad):
    ui, spec = entry
    ui.fix.position = (-97.88, 622.25)
    ui.fix.camera, ui.fix.rotation = 344., 114.
    if bad == 'frozen':
        ui.delta = 0

    def second():
        if bad == 'stale':
            ui.now += 3.
        if bad == 'rotation':
            ui.fix.rotation = 107.
        if bad == 'camera':
            ui.fix.camera = 351.
        if bad == 'shift':
            ui.fix.position = (-97.65, 622.25)
        if bad == 'low_fix':
            ui.fix.inlier = .52
        if bad == 'gate':
            ui.nav_gate_at.return_value = True

    ui.second = second
    row = BoxedResult(ui.row.box, '推倒抱枕', .997) if bad == 'demo' else ui.row
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row])
    assert pillow.open_pillow(ui, spec, pillow._BASE) is (bad is None)
    assert ui.device.click.call_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    None, 'title', 'gold', 'silver', 'start', 'other_board', 'jp', 'popup', 'paused', 'same', 'one', 'compressed',
    'reward', 'unstable', 'duplicate', 'misplaced', 'partial', 'complete', 'missing_start', 'still_active',
])
def test_pillow_preview_requires_its_own_title_conditions_and_start(pillow_ui, monkeypatch, bad):
    from tasks.explore.minigames import totem
    from tasks.map.world.world import DONE, FAILED

    ui, spec = pillow_ui
    ui.is_in_main.return_value = False
    ui.frames = 1 if bad == 'one' else 2
    if bad == 'same':
        ui.delta = 0
    if bad == 'compressed':
        ui.delta = 16
    shown = {pillow.MG_PILLOW_TITLE, pillow.MG_PILLOW_GOLD, pillow.MG_DRAWER_GOLD, pillow.MG_DRAWER_SILVER,
             pillow.MG_DRAWER_START}
    shown.discard({'title': pillow.MG_PILLOW_TITLE, 'gold': pillow.MG_PILLOW_GOLD,
                   'silver': pillow.MG_DRAWER_SILVER, 'start': pillow.MG_DRAWER_START}.get(bad))
    for reason, overlay in (('popup', pillow.POPUP_CONFIRM), ('paused', pillow.MG_TOTEM_PAUSED),
                            ('reward', pillow.GET_REWARD)):
        if bad == reason:
            shown.add(overlay)
    ui.appear.side_effect = lambda button: button in shown
    checks = {'complete': (308, 340, 372), 'partial': (372,), 'duplicate': (308, 308), 'misplaced': (320,)}

    def checked(*args, **kw):
        labels = (308,) if ui.index == 1 and bad == 'unstable' else checks.get(bad, ())
        return [SimpleNamespace(area=(835, y, 851, y+16)) for y in labels]

    ui.match_multi.side_effect = checked
    if bad in ('other_board', 'jp'):
        if bad == 'jp':
            monkeypatch.setattr(pillow, 'game_lang', lambda: 'jp')
        assert pillow.inspect_pillow(ui, minigame_spec(10220) if bad == 'other_board' else spec) is None
        ui.loop.assert_not_called()
        return
    ui._t16_start.return_value = True
    ui.appear_then_click.return_value = bad != 'missing_start'
    ui._mg_exit_unresolved = False
    ui.device.key_back.side_effect = lambda: setattr(ui.is_in_main, 'return_value', True)

    def play(*args):
        ui.is_in_main.return_value = bad != 'still_active'
        return FAILED

    solver = Mock(side_effect=play)
    monkeypatch.setattr(totem, 'play_totem', solver)
    assert runner.WorldMinigames.solve_t16_zuzanka_stack(ui, spec) == (DONE if bad == 'complete' else FAILED)
    assert solver.call_count == int(bad in (None, 'still_active'))
    assert ui.appear_then_click.call_count == int(bad in (None, 'missing_start', 'still_active'))
    if bad in ('partial', 'complete'):
        ui.device.key_back.assert_called_once()
    if bad == 'still_active':
        assert ui._mg_exit_unresolved
    ui.device.click.assert_not_called()
