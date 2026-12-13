from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, scarecrow
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import DONE, FAILED, SKIP


def _scene(monkeypatch, spec, frames):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui._mg_dismount = lambda: None
    ui._mg_move_to = lambda *a, **k: True
    ui._mg_face_nearby = lambda *a: None
    ui.is_in_main = lambda: True
    ui.actions = []
    ui.device = SimpleNamespace(click=ui.actions.append, image=None, screenshot_interval_set=Mock(),
                                stuck_record_clear=Mock())
    ui.field_special_kibo = lambda: 'special' if ui.device.image == 'special' else None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image in ('quiet', 'wave')
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: False
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: .94
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.95, inlier=.8, camera=0., local=True, plane=spec.plane))
    ui.joystick = MagicMock()
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda img: ['enemy'] if img == 'wave' else [])
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda img: scarecrow.enemy_bars(img))
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(scarecrow, 'boss_active_layer_ratio', lambda _: None)
    ui.now = 0.
    monkeypatch.setattr(scarecrow, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: f'01:{30 - int(ui.now):02}:00')
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: '100%')
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda img, **kw: ('修复稻草人', 'repair') if img == 'prompt' else None)

    def combat(bars):
        assert bars == ['enemy'] and ui.device.image == 'wave'
        ui.actions.append('wave')

    ui.control_reset = Mock()
    ui.control_release = Mock()
    ui.control_end = Mock()
    ui.control_step = combat
    ui.field_fight = Mock(side_effect=AssertionError('Do not leave the scarecrow to chase a distant target'))
    stream = iter(frames)

    def loop(**kw):
        for frame in stream:
            ui.now = max(100. if frame == 'end' else 0., ui.now + 1.)
            ui.device.image = frame
            yield frame

    ui.loop = loop
    monkeypatch.setattr(scarecrow, 'open_reward', lambda ui, spec, tag: ui.actions.append(tag) or True)
    return ui


def test_scarecrow_requires_prompt_and_waits_for_later_waves(monkeypatch):
    for spec in minigame_specs(types=[23]):
        ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3 + ['quiet'] * 5 + ['wave'] * 2 + ['end'] * 3)
        assert ui.solve_t23_defense_wave(spec) == DONE
        assert ui.actions == ['repair', 'wave', 'wave', 'chest']
        ui.control_reset.assert_called_once_with(keep_team=True, record_ocr=False)
        ui.control_end.assert_called_once_with()
        ui.device.screenshot_interval_set.assert_called_once_with()


@pytest.mark.parametrize('bad', ['bar', 'combo', None])
def test_scarecrow_pl20396_slow_the_last_step_and_never_turn_during_a_fight(monkeypatch, bad):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['empty', 'empty', 'prompt', 'prompt'])
    ui.minimap.position = (591.35, 727.51)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(592.2, 727.45), similarity=.97, inlier=.71, camera=351.)
    ui._mg_move_to = Mock(return_value=True)
    ui._mg_face_nearby = Mock()
    ui.is_combo = lambda: bad == 'combo'
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [object()] if bad == 'bar' else [])
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    assert scarecrow._start(ui, spec, dummy) == (FAILED if bad else 'triggered')
    ui._mg_move_to.assert_called_once_with(spec.plane, dummy, threshold=1.6, allow_fly=False, speed='walk', timeout=10.)
    assert ui._mg_face_nearby.call_count == int(not bad)
    assert ui.actions == ([] if bad else ['repair'])


def test_scarecrow_20396_reads_a_ready_prompt_before_turning_away(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt', 'prompt', 'empty', 'empty'])
    # 12:18:44: four valid 调查 rows were lost by an unnecessary step.
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(592.2, 727.45), similarity=.97, inlier=.71, camera=351.)
    ui._mg_face_nearby = Mock()
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda image, **kw: ('调查', 'investigate'))
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    assert scarecrow._start(ui, spec, dummy) == 'triggered'
    assert ui.actions == ['investigate']
    ui._mg_face_nearby.assert_not_called()


@pytest.mark.parametrize('bad', ['combat', 'auto', 'special', 'popup', 'far', None])
def test_scarecrow_faces_the_dummy_only_after_steady_safe_misses(monkeypatch, bad):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['empty'] * 4 + ['prompt'] * 2)
    ui._mg_face_nearby = Mock()
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    elif bad == 'auto':
        ui.is_auto_fighting = lambda: True
    elif bad == 'special':
        ui.field_special_kibo = lambda: 'special' if ui.now >= 2 else None
    elif bad == 'popup':
        ui.appear = lambda a, **kw: a == scarecrow.POPUP_CONFIRM
    elif bad == 'far':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=(593., 736.), similarity=.97, inlier=.71, camera=351.)
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    result = scarecrow._start(ui, spec, dummy)
    if bad:
        ui._mg_face_nearby.assert_not_called()
        assert result in (SKIP, FAILED)
        assert not ui.actions
    else:
        assert result == 'triggered'
        ui._mg_face_nearby.assert_called_once_with(dummy)
        assert ui.actions == ['repair']


@pytest.mark.parametrize('frames, actions, expected', [
    (['empty'] * 5, [], FAILED),
    (['prompt', 'empty', 'prompt'], [], FAILED),
    (['prompt'] * 2 + ['other'] * 6, ['repair'], FAILED),
    (['prompt'] * 2 + ['quiet', 'quiet', 'special'], ['repair'], SKIP),
    (['prompt'] * 2 + ['wave', 'wave', 'special'], ['repair'], SKIP),
    (['special'], [], SKIP),
])
def test_scarecrow_never_provokes_or_claims_without_verified_guard(monkeypatch, frames, actions, expected):
    spec = minigame_spec(20351)
    ui = _scene(monkeypatch, spec, frames)
    assert ui.solve_t23_defense_wave(spec) == expected
    assert ui.actions == actions


@pytest.mark.parametrize('similarity, timer, hp, expected', [
    (.746, '01:27:65', '100%', True),  # PL20351, timer MM:SS:hundredths
    (.746, '00:56:40', '48%', True),
    (.105, '01:28:62', '', False),  # entrance, timer alone before the objectives
    (.746, '01:27:65', '', False),
    (.746, '', '100%', False),
    (.746, '01:55:65', '99%', False),
    (.746, '00:00:00', '80%', False),
    (.746, '01:27:65', '0%', False),
    (.746, '01:27:65', '110%', False),
    (.132, '01:27:65', '100%', False),
])
def test_scarecrow_pl20351_faint_heading_requires_timer_and_hp(monkeypatch, similarity, timer, hp, expected):
    ui = _scene(monkeypatch, minigame_spec(20351), [])
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and similarity >= kw['similarity']
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: timer)
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: hp)
    assert scarecrow._active(ui) is expected


def test_scarecrow_pl20351_verified_timer_and_visible_plate_still_stop_immediately(monkeypatch):
    ui = _scene(monkeypatch, minigame_spec(20351), ['prompt', 'prompt', 'wheat', 'plate', 'wave', 'wave'])
    ui.appear = lambda a, **kw: (a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image != 'prompt'
                               and .746 >= kw['similarity'])
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: '01:27:65')
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: '100%')
    ui.field_kibo_plates = lambda: [(594, 190)] if ui.device.image == 'plate' else []
    assert ui.solve_t23_defense_wave(minigame_spec(20351)) == SKIP
    assert ui.actions == ['repair']


def test_scarecrow_pl20396_failed_at_53_seconds_left_never_goes_to_chest(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3 + ['failed'] * 3 + ['wave'] * 5)
    clock = iter(['01:26:88', '01:25:81'])
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: next(clock))
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['repair', 'wave']
    assert ui.control_release.called
    ui.control_end.assert_called_once_with()


@pytest.mark.parametrize('danger', ['special', 'plate', 'boss', 'layer', 'dialog', 'low_hp'])
def test_scarecrow_interrupts_the_current_wave_before_another_input(monkeypatch, danger):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 7)
    if danger == 'special':
        ui.field_special_kibo = lambda: 'special' if ui.now >= 6 else None
    elif danger == 'plate':
        ui.field_kibo_plates = lambda: ['wild'] if ui.now >= 6 else []
    elif danger in ('boss', 'layer'):
        key = 'boss_hp_ratio' if danger == 'boss' else 'boss_active_layer_ratio'
        monkeypatch.setattr(scarecrow, key, lambda _: .8 if ui.now >= 6 else None)
    elif danger == 'dialog':
        appear = ui.appear
        ui.appear = lambda a, **kw: (a == scarecrow.POPUP_CONFIRM and ui.now >= 6) or appear(a, **kw)
    else:
        ui.hp_ratio = lambda: .15 if ui.now >= 6 else .85
    expected = FAILED if danger in ('dialog', 'low_hp') else SKIP
    assert ui.solve_t23_defense_wave(spec) == expected
    assert ui.actions == ['repair', 'wave']
    ui.control_end.assert_called_once_with()
    ui.device.screenshot_interval_set.assert_called_once_with()


@pytest.mark.parametrize('reason', ['frozen_clock', 'no_hp', 'combo_only', 'auto', 'lost_position'])
def test_scarecrow_unverified_target_never_starts_manual_input(monkeypatch, reason):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 7)
    if reason == 'frozen_clock':
        monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: '00:53:04')
    elif reason == 'no_hp':
        monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: '')
    elif reason == 'combo_only':
        ui.is_combo = lambda: ui.device.image == 'wave'
        monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    elif reason == 'auto':
        ui.is_auto_fighting = lambda: ui.device.image == 'wave'
    else:
        ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=None if ui.now >= 5 else spec.pos[:2], similarity=.95, inlier=.8, camera=None,
            local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['repair']
    ui.control_reset.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'jp', 'quiet', 'same_side', 'stale', 'interrupted'])
def test_20396_crossing_the_dummy_only_limits_the_displaced_combo_frame(monkeypatch, bad):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 5)
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui.is_combo = lambda: ui.device.image == 'wave' and bad != 'quiet'
    ui.control_step = Mock(return_value='attack')
    first = (593.45, 728.3) if bad == 'same_side' else (592.2, 724.4)
    after = (594., 729.2)

    def update(*a, **k):
        return SimpleNamespace(position=first if ui.now < 6. else after, plane=spec.plane,
                               local=bad != 'interrupted' or ui.now != 5., similarity=.95, inlier=.8, camera=13.)

    ui.minimap.update = update
    if bad == 'stale':
        monkeypatch.setattr(scarecrow, 'time', SimpleNamespace(monotonic=lambda: 2.*ui.now))
        monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: f'01:{30 - 2*int(ui.now):02}:00')
    assert ui.solve_t23_defense_wave(spec) == FAILED
    calls = ui.control_step.call_args_list
    assert calls and all(c.args[0] == ['enemy'] for c in calls)
    assert sum(c.kwargs.get('throttle', False) for c in calls) == int(bad is None)
    assert calls[-1].kwargs == {}
    if bad is None:
        assert calls[-2].kwargs == {'throttle': True}


def test_scarecrow_drifts_away_then_returns_towards_dummy_without_chasing(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 4 + ['failed'] * 3)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0], anchor[1] + 8) if ui.now >= 6 else anchor[:2], similarity=.9, inlier=.8, camera=3.,
        local=True, plane=spec.plane)
    ui.joystick = MagicMock()
    contact = MagicMock()
    contact.down.return_value = contact.move.return_value = contact.up.return_value = contact
    contact.wait.return_value = contact.commit.return_value = contact
    monkeypatch.setattr(scarecrow, 'TouchBuilder', Mock(return_value=contact))
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['repair', 'wave']
    contact.down.assert_called_once_with(*scarecrow.JOYSTICK_CENTER)
    assert contact.move.call_args.args == scarecrow.angle_to_point(180., scarecrow.RADIUS_RUN)
    assert contact.wait.call_args.args == (650,)
    contact.up.assert_called_once()
    contact.send.assert_called_once()
    ui.joystick.__enter__.return_value.hold.assert_not_called()


@pytest.mark.parametrize('idx', [2, 6])
def test_scarecrow_rejects_unknown_wave_before_opening(monkeypatch, idx):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3)
    spec = replace(spec, objects=tuple(replace(o, expand_id=0) if o.idx == idx else o for o in spec.objects))
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert not ui.actions


def test_scarecrow_resumes_from_ticking_clock_without_reopening(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['quiet', 'wave', 'wave', 'wave', 'quiet'] + ['finished'] * 3)
    clock = iter(['00:03:00', '00:02:00'])
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: next(clock))
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions == ['wave', 'chest']


def test_scarecrow_does_not_count_debounce_time_towards_survival(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['quiet', 'wave', 'wave', 'wave'] + ['failed'] * 3)
    clock = iter(['00:05:00', '00:04:00'])
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: next(clock))
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['wave']


def test_scarecrow_rechecks_clock_until_guard_end_and_cleans_up_on_error(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 13 + ['wave'] * 3)
    ui.control_step = Mock(side_effect=RuntimeError('lost connection'))
    with pytest.raises(RuntimeError, match='lost connection'):
        ui.solve_t23_defense_wave(spec)
    assert ui.device.stuck_record_clear.call_count == 2
    ui.control_end.assert_called_once_with()
    ui.device.screenshot_interval_set.assert_called_once_with()


def test_scarecrow_flying_elite_below_timer_needs_both_gauges(monkeypatch):
    # PL20396 06:42:21, three rows of muted red and a one-pixel white secondary gauge.
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (83, 91, 126), np.uint8)
    red = [(221, 125, 131), (167, 71, 79), (141, 73, 86)]
    frame[66:69, 623:682] = np.asarray(red, np.uint8)[:, None]
    assert not scarecrow._wave_bars(frame)
    frame[72, 623:682] = (247, 243, 255)
    assert scarecrow._wave_bars(frame) == [scarecrow.EnemyBar(623, 66, 59, 3)]
    frame[70:77, 623:682] = 235  # Flash rather than a thin secondary gauge.
    assert not scarecrow._wave_bars(frame)
    frame[70:77, 623:682] = (83, 91, 126)
    frame[72, 623:682] = 255
    for dx, dy in ((0, -30), (-570, 0), (490, 150)):
        assert not scarecrow._wave_bars(np.roll(frame, (dy, dx), axis=(0, 1)))


def test_scarecrow_close_attacker_needs_level_and_shaded_fill(monkeypatch):
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (45, 70, 90), np.uint8)
    frame[134:144, 864:976] = (230, 68, 87)
    frame[134:136, 864:976] = (249, 156, 154)
    assert not scarecrow._wave_bars(frame)
    frame[112:118, 893:900] = 246
    assert scarecrow._wave_bars(frame) == [scarecrow.EnemyBar(864, 134, 112, 10)]
    frame[134:136, 864:976] = (230, 68, 87)
    assert not scarecrow._wave_bars(frame)


@pytest.mark.parametrize('x,y,w,h', [(1016, 204, 82, 3), (884, 274, 227, 12), (886, 200, 47, 3)])
def test_scarecrow_right_flank_requires_disc_glyph_level_and_bar(monkeypatch, x, y, w, h):
    # 20396_104139, three distances of a Lv.51 attacker against the wheat.
    import cv2

    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (45, 70, 90), np.uint8)
    frame[y:y+h, x:x+w] = (213, 77, 93)
    frame[y, x:x+w] = (235, 155, 141)
    assert not scarecrow._wave_bars(frame)
    size = max(20, h * 5)
    cx, cy = x + size // 4, y - size // 2
    cv2.circle(frame, (cx, cy), size // 4, (239, 145, 61), -1)
    assert not scarecrow._wave_bars(frame)
    frame[cy-2:cy+2, cx-2:cx+2] = 241
    assert not scarecrow._wave_bars(frame)
    frame[cy-1:cy+2, x+size:x+size+3] = 172
    assert scarecrow._wave_bars(frame) == [scarecrow.EnemyBar(x, y, w, h)]
    # A bright field next to the badge, a flat streak and a bar over the
    # portraits themselves must not provide the extra sighting.
    sky = frame.copy()
    sky[y-size:y-2, x+int(.75*size):x+w] = 211
    assert not scarecrow._wave_bars(sky)
    assert not scarecrow._wave_bars(np.roll(frame, 1095 - x, axis=1))
    frame[y, x:x+w] = (213, 77, 93)
    assert not scarecrow._wave_bars(frame)


def test_scarecrow_20396_overlap_does_not_inflate_attacker_count(monkeypatch):
    # Same bar in both the left and central windows at x=252 / 253.
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (45, 70, 90), np.uint8)
    frame[176:179, 252:345] = (213, 77, 93)
    frame[176, 252:345] = (236, 145, 121)
    frame[163:169, 262:276] = 240
    frame[182, 252:345] = 240
    bars = scarecrow._wave_bars(frame)
    assert len(bars) == 1 and bars[0].y == 176 and abs(bars[0].x - 252) <= 1


@pytest.mark.parametrize('bars', [
    ((897, 201, 74, 4), (1004, 224, 96, 6)),
    ((690, 204, 69, 4), (762, 233, 98, 6)),
    ((603, 265, 150, 9), (765, 339, 211, 12)),
])
@pytest.mark.parametrize('bad', [None, 'one', 'flat', 'level', 'glyph', 'offset', 'green', 'flash'])
def test_scarecrow_wheat_needs_a_shaded_pair_and_both_labels(bars, bad):
    frame = np.full((720, 1280, 3), (205, 161, 98), dtype=np.uint8)
    for i, (x, y, w, h) in enumerate(bars):
        if i and bad == 'one':
            break
        if i and bad == 'offset':
            y = bars[0][1] + 8
        if not i or bad != 'level':
            frame[y-3*h:y-h, x+4*h:x+5*h] = (244, 230, 225)
        if not i or bad != 'glyph':
            frame[y-3*h:y-h, x+h:x+2*h] = (244, 230, 225)
        if i and bad == 'flash':
            frame[y-4*h:y-2, x:x+w//2] = 235
        frame[y:y+h, x:x+w] = (242, 154, 134)
        if not i or bad != 'flat':
            frame[y+h//2:y+h, x:x+w] = (194, 75, 62)
        if i and bad == 'green':
            frame[y:y+h, x:x+w] = (100, 235, 190)
    assert scarecrow._wheat_pair(frame) == ([] if bad else list(bars))


@pytest.mark.parametrize('bad', [None, 'no_sighting', 'too_late', 'other', 'jp', 'auto', 'special'])
def test_scarecrow_pair_only_extends_current_verified_20396_sequence(monkeypatch, bad):
    spec = minigame_spec(20395 if bad == 'other' else 20396)
    frames = ['prompt'] * 2 + ['wave'] * (2 if bad == 'no_sighting' else 3)
    frames += ['quiet'] * (2 if bad == 'too_late' else 0)
    frames += ['special' if bad == 'special' else 'quiet']
    ui = _scene(monkeypatch, spec, frames)
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    pair = Mock(return_value=['enemy'])
    ui.control_step = lambda bars: ui.actions.append('wave') if bars == ['enemy'] else pytest.fail('unverified bars')
    monkeypatch.setattr(scarecrow, '_wheat_pair', lambda image: pair() if ui.now == len(frames) else [])
    ui.is_auto_fighting = lambda: bad == 'auto' and ui.device.image == 'quiet'
    assert ui.solve_t23_defense_wave(spec) in (FAILED, SKIP)
    assert pair.call_count == int(bad is None)
    assert ui.actions.count('wave') == (0 if bad == 'no_sighting' else 1 + int(bad is None))
    assert 'chest' not in ui.actions


def test_scarecrow_combo_can_link_fresh_bars_but_never_replace_them(monkeypatch):
    spec = minigame_spec(20396)
    frames = ['prompt'] * 2 + ['wave'] * 3 + ['quiet', 'wave', 'quiet', 'quiet', 'wave']
    ui = _scene(monkeypatch, spec, frames)
    ui.is_combo = lambda: ui.device.image != 'prompt'
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['repair', 'wave', 'wave']


def test_scarecrow_reacquires_by_camera_only_and_checks_protection_again(monkeypatch):
    spec = minigame_spec(20396)
    frames = ['prompt'] * 2 + ['wave'] * 3 + ['quiet'] * 10 + ['special', 'wave', 'wave']
    ui = _scene(monkeypatch, spec, frames)
    ui.is_combo = lambda: ui.device.image != 'prompt'
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert ui.joystick.camera_turn.called
    ui.joystick.__enter__.return_value.hold.assert_not_called()
    assert ui.actions == ['repair', 'wave']


@pytest.mark.parametrize('x,y,w,h', [(30, 217, 191, 8), (186, 148, 79, 2), (224, 170, 83, 3), (35, 300, 56, 4)])
def test_scarecrow_edge_threat_needs_both_level_and_shaded_bar(monkeypatch, x, y, w, h):
    # 08:06:55 / 08:07:08 / 08:07:12 / 08:07:15 on PL20396.
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (68, 96, 123), np.uint8)
    frame[y:y+h, x:x+w] = (225, 75, 96)
    frame[y, x:x+w] = (239, 146, 144)
    assert not scarecrow._wave_bars(frame)
    frame[y-17:y-10, x+8:x+17] = 217
    bar, = scarecrow._wave_bars(frame)
    assert abs(bar.x - x) <= 1 and bar.y == y and bar.w == w
    frame[y, x:x+w] = (225, 75, 96)
    assert not scarecrow._wave_bars(frame)


def test_scarecrow_ignores_map_disc_and_flat_overlay(monkeypatch):
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame = np.full((720, 1280, 3), (68, 96, 123), np.uint8)
    for x, y in ((110, 125), (56, 265)):
        frame[y:y+4, x:x+66] = (225, 75, 96)
        frame[y, x:x+66] = (239, 146, 144)
        frame[y-17:y-10, x+8:x+17] = 217
    frame[269:272, 56:122] = 245
    assert not scarecrow._wave_bars(frame)


def test_scarecrow_sees_a_distant_threat_twice_or_waits(monkeypatch):
    ui = _scene(monkeypatch, minigame_spec(20396), ['prompt'] * 2 + ['quiet'] * 2 + ['wave', 'quiet', 'wave'])
    assert ui.solve_t23_defense_wave(minigame_spec(20396)) == FAILED
    assert ui.actions == ['repair']
    ui.control_reset.assert_not_called()


def test_scarecrow_camera_turns_back_to_guard_after_dash_without_pursuit(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 3)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(595.6, 726.8), similarity=.99, inlier=.8, camera=21., local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.joystick.camera_turn.call_count == 1
    assert -82. <= ui.joystick.camera_turn.call_args.args[0] < -70.
    ui.joystick.__enter__.return_value.hold.assert_not_called()
    assert ui.actions == ['repair']


def test_scarecrow_pl20396_first_wave_preserves_a_good_view_past_the_dummy(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 7 + ['wave'] * 2)
    # 09:46:29 yaw 354°, only 1.2m north of the dummy. Aiming at its centre
    # would turn 179° away from the first incoming flock.
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(593.1, 727.55), similarity=.99, inlier=.8, camera=354., local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    ui.joystick.camera_turn.assert_not_called()
    assert ui.actions == ['repair', 'wave']


def test_scarecrow_pl20396_first_wave_oblique_camera_adjusts_once_then_waits(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 7)
    # 08:06:52 yaw 128°, turning to the close dummy used to choose the long arc.
    def update(*a, **kw):
        yaw = 128. if ui.now <= 5 else (70. if ui.now <= 6 else 12.)
        return SimpleNamespace(position=(594.1, 725.8), similarity=.99, inlier=.8, camera=yaw,
                               local=True, plane=spec.plane)

    ui.minimap.update = update
    assert ui.solve_t23_defense_wave(spec) == FAILED
    ui.joystick.camera_turn.assert_called_once_with(-72.)
    assert ui.actions == ['repair']


def test_scarecrow_camera_does_not_reverse_during_ultimate_recovery(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3 + ['cut'] * 2 + ['quiet'] * 4)
    ui.is_in_main = lambda: ui.device.image != 'cut'
    yaw = iter([354., 354., 354., 354., 354., 202., 333., 194., 246.])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(593.1, 727.55), camera=next(yaw), similarity=.95, inlier=.8, local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    ui.joystick.camera_turn.assert_not_called()
    assert ui.actions == ['repair', 'wave']


def test_scarecrow_never_pans_or_attacks_near_an_enlarged_plate(monkeypatch):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 3 + ['wave'] * 4)
    monkeypatch.setattr(scarecrow, '_close_plate', lambda _: ui.now >= 4.)
    assert ui.solve_t23_defense_wave(spec) == SKIP
    ui.joystick.camera_turn.assert_not_called()
    assert ui.actions == ['repair']


def test_scarecrow_low_elite_health_at_edge_needs_the_entire_secondary_gauge(monkeypatch):
    # 09:46:58.67, a short red fragment above the bright 72px gauge.
    frame = np.full((720, 1280, 3), (68, 96, 123), np.uint8)
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    frame[279:283, 210:240] = (220, 84, 95)
    assert not scarecrow._wave_bars(frame)
    frame[287, 210:240] = 245
    assert not scarecrow._wave_bars(frame)
    frame[287, 240:283] = 245
    bar, = scarecrow._wave_bars(frame)
    assert bar.y == 279 and bar.w == 30


@pytest.mark.parametrize('bad', ['global', 'plane', 'late'])
def test_scarecrow_cannot_act_on_a_relocation_or_late_health_read(monkeypatch, bad):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.98, inlier=.81, camera=20.,
        local=bad != 'global', plane=0 if bad == 'plane' else spec.plane)

    def read_hp():
        if bad == 'late' and ui.now == 5.:
            ui.now = 95.
        return .92

    ui.hp_ratio = read_hp
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert ui.actions == ['repair']
    ui.control_reset.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()


@pytest.mark.parametrize('bad', ['special', 'plate', 'stale', 'camera', 'duplicate', None])
def test_scarecrow_pl20396_return_needs_a_fresh_safe_position(monkeypatch, bad):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3)
    ui.field_special_kibo = lambda: ('shiny',) if bad == 'special' and ui.now >= 6 else None
    ui.field_kibo_plates = lambda: [object()] if bad == 'plate' and ui.now >= 6 else []
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(593.0, 731.85) if ui.now >= 6 else spec.pos[:2], similarity=.95, inlier=.8,
        camera=None if bad == 'camera' else 30., local=True, plane=spec.plane)
    step = Mock()
    monkeypatch.setattr(scarecrow, '_return_step', step)

    def frames(**kw):
        for i, scene in enumerate(['prompt', 'prompt', 'wave', 'wave', 'wave', 'wave', 'wave'], 1):
            ui.now = 6.1 if i == 7 and bad == 'duplicate' else float(i)
            ui.device.image = scene
            yield None

    ui.loop = frames
    if bad == 'stale':
        def delayed():
            if ui.now >= 6:
                ui.now += .8
            return .95
        ui.hp_ratio = delayed
    assert ui.solve_t23_defense_wave(spec) == (SKIP if bad in ('special', 'plate') else FAILED)
    assert step.call_count == {None: 2, 'duplicate': 1}.get(bad, 0)
    assert ui.actions == ['repair', 'wave']
