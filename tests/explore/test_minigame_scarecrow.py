import math
import threading
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import cv2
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
                                stuck_record_clear=Mock(),
                                touch_send=lambda builder: ui.touches.append(''.join(builder.commands)))
    ui.touches = []
    ui.field_special_kibo = lambda: 'special' if ui.device.image == 'special' else None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image in ('quiet', 'wave')
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: False
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: .94
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.95, inlier=.8, camera=0., local=True, plane=spec.plane))
    ui.joystick = MagicMock()
    ui.follower_state = lambda: ui.follower
    ui.follower = 'away'
    ui.follower_set = Mock(side_effect=lambda out: setattr(ui, 'follower', 'out' if out else 'away') or True)
    ui.follower_later = Mock()
    monkeypatch.setattr(scarecrow, 'chest_indicators', lambda ui: [])
    monkeypatch.setattr(scarecrow, '_round_won', lambda ui: ui.device.image == 'banner')
    ui.handle_guide_card = lambda **kw: False
    ui._mg_try_start_intro_drawer = Mock()
    monkeypatch.setattr('tasks.explore.minigames.prompt.open_prompt', lambda *a, **kw: False)
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda img: ['enemy'] if img == 'wave' else [])
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda img: scarecrow.enemy_bars(img))
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(scarecrow, 'boss_active_layer_ratio', lambda _: None)
    # The frame-level tests below were written for holding the post; 'tag' has its own tests
    monkeypatch.setattr(scarecrow, 'GUARD_MODE', {spec.id: 'hold'})
    monkeypatch.setattr(scarecrow, 'PLAYED', True)
    # Most posts are left out because of the wild kibo around them, the fight itself is tested on all
    monkeypatch.setattr(scarecrow, '_wild_places', lambda spec, anchor: [])
    ui.now = 0.
    monkeypatch.setattr(scarecrow, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: f'01:{30 - int(ui.now):02}:00')
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: '100%')
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda img, **kw: ('修复稻草人', 'repair') if img == 'prompt' else None)

    def combat(bars, no_burst=False, **kw):
        assert bars == (['enemy'] if ui.device.image == 'wave' else [])
        ui.actions.append(ui.device.image)
        return 'attack'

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


@pytest.mark.parametrize('idx', [2, 6])
def test_scarecrow_rejects_unknown_wave_before_opening(monkeypatch, idx):
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3)
    spec = replace(spec, objects=tuple(replace(o, expand_id=0) if o.idx == idx else o for o in spec.objects))
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert not ui.actions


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


def _defence(monkeypatch, frames, pid=20396):
    spec = minigame_spec(pid)
    ui = _scene(monkeypatch, spec, frames)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=anchor[:2], similarity=.95, inlier=.8, camera=0., local=True, plane=spec.plane)
    ui.reads = 0

    def clock(_):
        ui.reads += 1
        return f'01:{30 - int(ui.now):02}:00'

    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', clock)
    return ui, spec, anchor


@pytest.mark.parametrize('pid', [spec.id for spec in minigame_specs(types=[23])])
def test_scarecrow_strikes_with_a_bar_now_or_a_second_ago(monkeypatch, pid):
    # 20355 12-27 13:57:36: a skill with no bird in view, while wild kibo live around the post
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 3 + ['wave'] + ['quiet'] * 8 + ['end'] * 3, pid)
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions == ['repair', 'wave', 'quiet', 'chest']
    ui.control_reset.assert_called_once_with(keep_team=True, record_ocr=False)
    ui.control_end.assert_called_once_with()


@pytest.mark.parametrize('after', ['banner', 'chest', 'nothing'])
def test_scarecrow_an_early_end_is_won_with_the_banner_or_the_chest(monkeypatch, after):
    end = {'banner': ['failed', 'banner'], 'chest': ['failed'] * 3 + ['chest'], 'nothing': ['failed'] * 9}[after]
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 4 + end)
    ui.follower = 'out'
    monkeypatch.setattr(scarecrow, 'chest_indicators',
                        lambda ui: [SimpleNamespace(distance=1)] if ui.device.image == 'chest' else [])
    assert ui.solve_t23_defense_wave(spec) == (FAILED if after == 'nothing' else DONE)
    assert ui.actions == ['repair'] + ['wave'] * 3 + ['chest'] * (after != 'nothing')
    # Put away once, before the round, and due after the next teleport
    assert ui.follower == 'away' and ui.follower_set.call_args_list == [((False,),)]
    ui.follower_later.assert_called_once_with()


@pytest.mark.parametrize('states, sets, away, later', [
    (['away'], 0, True, 0), (['out'], 1, True, 1), (['', '', 'away'], 0, True, 0), (['', 'out'], 1, True, 1),
    # Never read: nobody knows if it was out, and it does not come back by itself
    ([''], 1, False, 0), (['out'], 1, False, 1)])
def test_the_own_kibo_is_put_away_and_comes_back_only_if_it_was_out(states, sets, away, later):
    reads = iter(states)
    ui = SimpleNamespace(follower_state=lambda: next(reads, states[-1]), follower_set=Mock(return_value=away),
                         follower_later=Mock(), loop=lambda **kw: range(9), _t23_kibo_out=False)
    assert scarecrow._kibo_away(ui) == away
    assert ui.follower_set.call_args_list == [((False,),)] * sets and ui.follower_later.call_count == later


def test_the_own_kibo_comes_back_when_its_button_is_unread_after_the_round(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 4 + ['end'] * 3)
    ui.follower, due = 'out', []
    # What is due goes with every follower_set()
    ui.follower_set.side_effect = lambda out: due.clear() or setattr(ui, 'follower', 'away') or True
    ui.follower_later.side_effect = lambda: due.append(True)
    ui.follower_state = lambda: '' if ui.now > 8 else ui.follower
    ui.solve_t23_defense_wave(spec)
    assert ui.follower_set.call_count == 2 and due == [True]


def test_scarecrow_no_round_while_the_own_kibo_cannot_be_put_away(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 6)
    ui.follower = 'out'
    ui.follower_set.side_effect, ui.follower_set.return_value = None, False
    assert ui.solve_t23_defense_wave(spec) == SKIP and ui.actions == []


def test_scarecrow_nothing_is_struck_while_the_own_kibo_is_out(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 8 + ['end'] * 3)
    steps, tries = [], []
    ui.control_step = lambda bars, **kw: steps.append(ui.now) or 'attack'
    # It comes out by itself, and the button does not take the first two taps
    ui.follower_state = lambda: 'out' if ui.now >= 6 and len(tries) < 3 else 'away'
    ui.follower_set.side_effect = lambda out: tries.append((ui.now, out))
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert tries == [(6., False), (7., False), (8., False)] and not {6., 7., 8.} & set(steps) and 9. in steps


def test_scarecrow_strong_attacks_wait_for_a_look_at_the_plates_and_the_kibo_never_joins(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 40)
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda image: [SimpleNamespace(center=(640, 200), w=60)] * 3)
    plates, steps = [], []
    monkeypatch.setattr(scarecrow, '_plates', lambda ui, spec: plates.append(ui.now) or [])
    ui.control_step = lambda bars, **kw: steps.append((ui.now, kw)) or 'attack'
    stream = ui.loop

    def quick(**kw):
        for frame in stream(**kw):
            ui.now -= .8 if ui.now > 5 else 0.
            yield frame

    ui.loop = quick
    ui.solve_t23_defense_wave(spec)
    assert all(kw['no_kibo'] and kw['basic'] == (now not in plates) for now, kw in steps)
    assert {kw['basic'] for _, kw in steps} == {True, False}


def test_scarecrow_the_chest_at_a_post_left_out_is_fetched(monkeypatch):
    # 20352 12-21 20:31: won, taken for lost, and wild kibo live 13 m from the post
    spec = minigame_spec(20352)
    ui = _scene(monkeypatch, spec, ['empty'] * 12)
    monkeypatch.setattr(scarecrow, '_wild_places', WILD_PLACES)
    monkeypatch.setattr(scarecrow, '_chest_shown', lambda ui, spec: ui.chest)
    ui.chest = True
    assert ui.solve_t23_defense_wave(spec) == DONE and ui.actions == ['chest']
    ui.chest = False
    assert ui.solve_t23_defense_wave(spec) == SKIP and ui.actions == ['chest']


def test_scarecrow_the_own_kibo_is_away_when_a_special_one_shows(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 6)
    ui.follower = 'out'
    ui.field_special_kibo = lambda: 'rare' if ui.now >= 6 else None
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert ui.follower == 'away'


@pytest.mark.parametrize('distance, there', [(5, True), (0, True), (19, False)])
def test_scarecrow_sees_the_chest_of_an_earlier_round_from_the_post(monkeypatch, distance, there):
    # 20355 12-27 14:00: 94 s at the post with the chest 6 m away on the HUD, its row shows from about 4 m
    spec = minigame_spec(20355)
    ui = _scene(monkeypatch, spec, ['empty'] * 12)
    monkeypatch.setattr(scarecrow, 'chest_indicators', lambda ui: [SimpleNamespace(distance=distance)])
    ui._mg_face_nearby = Mock()
    monkeypatch.setattr(scarecrow, '_face_post', lambda *a: None)
    assert ui.solve_t23_defense_wave(spec) == (DONE if there else FAILED)
    assert ui.actions == ['chest'] * there


def test_scarecrow_reads_the_clock_every_few_seconds_once_running(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 12)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    # 2 reads to confirm, then one per CLOCK_INTERVAL of the 10 remaining one-second frames
    assert ui.reads == 2 + 5


def test_scarecrow_lost_before_the_end_never_goes_to_the_chest(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 4 + ['failed'] * 3)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert 'chest' not in ui.actions
    ui.control_end.assert_called_once_with()


@pytest.mark.parametrize('when', ['before', 'during'])
def test_scarecrow_special_kibo_always_leaves(monkeypatch, when):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 6)
    start = 3 if when == 'before' else 6
    ui.field_special_kibo = lambda: 'rare' if ui.now >= start else None
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert ui.actions == ['repair'] + ['wave'] * (0 if when == 'before' else 2)


@pytest.mark.parametrize('level, real', [(0, False), (5, False), (9, True)])
def test_scarecrow_plate_needs_its_level_text(level, real):
    # 20355 07:12: a 0.71 icon match on a far hillside had no white Lv.NN and skipped the challenge
    image = np.full((720, 1280, 3), (150, 120, 60), np.uint8)
    image[200, 870:870 + level] = 230
    assert scarecrow._plate_level(image, SimpleNamespace(icon=(919, 205))) is real


def test_scarecrow_returns_only_from_a_steady_reading(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 8)
    away = (anchor[0] + 16., anchor[1])
    path = {5: (anchor[0] + 16.9, anchor[1]), 6: away, 7: away}
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=path.get(int(ui.now), anchor[:2]), similarity=.95, inlier=.8, camera=0., local=True,
        plane=spec.plane)
    steps = []
    monkeypatch.setattr(scarecrow, '_return_step', lambda ui, fix, anchor, distance: steps.append(ui.now))
    assert ui.solve_t23_defense_wave(spec) == FAILED
    # 5: still moving after a skill, 6: moved 0.9 m since, 7: steady, one pulse back
    assert steps == [7.]
    assert ui.actions == ['repair', 'wave'] + ['wave'] * 3


def test_scarecrow_walks_back_from_far(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 6)
    far = (anchor[0] + 20., anchor[1])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=far if 5 <= ui.now <= 6 else anchor[:2], similarity=.95, inlier=.8, camera=0., local=True,
        plane=spec.plane)
    ui._mg_move_to = Mock(return_value=True)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    # The approach to the post, then back from 20 m on each frame: past HOLD_LIMIT nothing waits for a steady fix
    assert ui._mg_move_to.call_count == 3
    ui._mg_move_to.assert_called_with(spec.plane, anchor, threshold=2., allow_fly=False, speed='run', timeout=8.)


def test_scarecrow_quiet_view_turns_to_the_current_lane(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 8)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    spawns = [spec.object_world_pos(o) for idx in spec.parsed_params()['MonsterGroupIndexes'].split(',')
              for o in spec.objects if str(o.idx) == idx]
    view = scarecrow._lane_view(anchor, spawns, 0., 10)
    turns = [c.args[0] for c in ui.joystick.camera_turn.call_args_list]
    expected = scarecrow._view_turn(0., view)
    assert turns[0] == expected and len(turns) == 3


def test_scarecrow_quiet_view_looks_for_the_birds_at_the_post_when_the_lane_is_empty():
    plan = scarecrow.GuardPlan(1, 'hold', (0., 0., 0.), [(0., 18., 0.)] * 4, 10)
    at = SimpleNamespace(position=(0., 11.), camera=0.)
    assert scarecrow._quiet_view(plan, at, 5.) in (100., -100.)
    assert scarecrow._quiet_view(plan, replace_at(at, camera=180.), 5.) in (100., -100.)
    assert scarecrow._quiet_view(plan, replace_at(at, position=(0., 2.)), 5.) is None


def test_scarecrow_an_ordinary_chest_of_the_field_does_not_end_the_visit(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['empty'] * 5 + ['prompt'] * 2 + ['wave'] * 4 + ['banner'])
    monkeypatch.setattr(scarecrow, 'chest_indicators', lambda ui: [SimpleNamespace(distance=4)])
    ui._mg_face_nearby = Mock()
    tries = []
    monkeypatch.setattr(scarecrow, 'open_reward', lambda *a: tries.append(ui.device.image) or len(tries) > 1)
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert tries == ['empty', 'banner'] and 'repair' in ui.actions


def replace_at(at, **changes):
    return SimpleNamespace(**{**vars(at), **changes})


@pytest.mark.parametrize('name, won', [('won_day', True), ('won_night', True), ('lost', False)])
def test_scarecrow_the_banner_tells_a_won_round(name, won):
    # 20355 12-27 with 47.83 s left, 20352 12-21 with 45.70 s, and 20394 12-14: lost, two birds still there
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui.device = SimpleNamespace(stuck_record_add=Mock(), image=cv2.cvtColor(
        cv2.imread(f'collection/explore/scarecrow/{name}.webp'), cv2.COLOR_BGR2RGB))
    assert bool(scarecrow._round_won(ui)) is won


def test_scarecrow_hold_goes_back_at_once_past_the_limit_and_keeps_lock_on(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 6)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0] + 19., anchor[1]) if ui.now == 5 else anchor[:2], similarity=.95, inlier=.8, camera=0.,
        local=True, plane=spec.plane)
    steps = []
    monkeypatch.setattr(scarecrow, '_return_step', lambda ui, fix, target, distance: steps.append((ui.now, target)))
    locks = []
    step = ui.control_step

    def control_step(bars, no_burst=False, **kw):
        locks.append(ui._manual_locked)
        return step(bars)

    ui.control_step = control_step
    assert ui.solve_t23_defense_wave(spec) == FAILED
    assert steps == [(5., anchor)]
    # 20396 18:56: fliers hover 8-10 m from the post, the controller's lock-on is left to work on them
    assert locks and not any(locks)


def test_guard_plan_meets_each_trio_on_its_lane_and_stays_out_after_the_last():
    anchor, spawns = (0., 0., 0.), [(18., 0., 0.), (0., 18., 0.), (-18., 0., 0.), (0., -18., 0.)]
    plan = scarecrow.GuardPlan(1, 'tag', anchor, spawns, 10)
    # Birds walk 2 m/s from 18 m: they pass 9 m out about 4 s after their spawn
    assert plan.target(0.) == ((9., 0., 0.), scarecrow.TAG_RADIUS)
    assert plan.target(8.9)[0] == (9., 0., 0.)
    # 22:58: birds left behind go back to the post, the later trios are met at their spawn
    assert plan.target(9.1)[0] == (0., 15., 0.)
    assert plan.target(29.1)[0] == (0., -15., 0.)
    # The last trio was met out there: stay away from the post with the birds that follow
    assert plan.target(60.)[0] == (0., -15., 0.)
    assert scarecrow.GuardPlan(1, 'hold', anchor, spawns, 10).target(0.) == (anchor, scarecrow.HOLD_RADIUS)
    assert scarecrow.GuardPlan(1, 'other', anchor, spawns, 10).mode == 'tag'


def test_guard_plan_fights_at_the_post_for_a_while_when_it_loses_hp_and_logs_each_wave():
    anchor, spawns = (0., 0., 0.), [(18., 0., 0.)] * 4
    plan = scarecrow.GuardPlan(1, 'tag', anchor, spawns, 10)
    for t, hp in ((1., 100), (3., 100), (5., 99), (9., 97), (11., 96)):
        plan.record(t, hp)
    # Wave 1 closes with the first reading after 10 s (96%), as 10:26:40 carried 20396's first loss
    assert plan.waves == [4] and plan.lane(11.) == 1 and plan.lane(8.) == 0
    plan.record(14., 93)
    assert plan.lane(14.) == 1
    # 20396 wave 5: 82% -> 58% in about 4 s
    plan.record(15., 82)
    assert plan.target(15.) == (anchor, scarecrow.POST_RADIUS)
    assert plan.target(15. + scarecrow.POST_STAY - .1)[0] == anchor
    assert plan.target(15. + scarecrow.POST_STAY)[0] == plan.points[2]
    assert plan.summary().startswith('tag')


def test_scarecrow_tag_runs_to_the_first_lane(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 4)
    monkeypatch.setattr(scarecrow, 'GUARD_MODE', {})
    monkeypatch.setattr(scarecrow, '_return_step', lambda *a: None)
    ui._mg_move_to = Mock(return_value=True)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    first = [spec.object_world_pos(o) for idx in spec.parsed_params()['MonsterGroupIndexes'].split(',')
             for o in spec.objects if str(o.idx) == idx][0]
    point = scarecrow.GuardPlan(spec.id, 'tag', anchor, [first], 10).points[0]
    assert math.dist(point[:2], anchor[:2]) == pytest.approx(scarecrow.TAG_DISTANCE)
    ui._mg_move_to.assert_any_call(spec.plane, point, threshold=2., allow_fly=False, speed='run', timeout=4.)


def test_scarecrow_taps_lock_on_again_every_cycle_while_birds_are_in_view(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 8)
    ui._manual_locked = False
    taps = []

    def control_step(bars, no_burst=False, **kw):
        if bars and not ui._manual_locked:
            ui._manual_locked = True
            taps.append(ui.now)
        return 'attack'

    ui.control_step = control_step
    assert ui.solve_t23_defense_wave(spec) == FAILED
    # One look a second: lock-on on the first wave look, then again after each LOCK_CYCLE
    assert len(taps) >= 3 and all(b - a >= scarecrow.LOCK_CYCLE for a, b in zip(taps[1:], taps[2:]))


def test_scarecrow_steps_in_when_no_row_appears_after_facing(monkeypatch):
    # 20351 10:25:27-36: 1.41 m from the post, ten empty interaction reads, the challenge never started
    spec = minigame_spec(20351)
    ui = _scene(monkeypatch, spec, ['empty'] * 8 + ['prompt'] * 2)
    post = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    monkeypatch.setattr(scarecrow, '_position', lambda ui: (post[0] + 1.41, post[1]))
    ui._mg_face_nearby = Mock()
    ui._mg_move_to = Mock(return_value=True)
    faces = []
    monkeypatch.setattr(scarecrow, '_face_post', lambda ui, dummy, duration: faces.append(duration))
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    assert scarecrow._start(ui, spec, dummy) == 'triggered'
    ui._mg_move_to.assert_called_with(spec.plane, dummy, threshold=1., allow_fly=False, speed='walk', timeout=4.)
    ui._mg_face_nearby.assert_called_once_with(dummy)
    assert faces == [90]


def test_scarecrow_pushes_toward_the_post_twice_when_the_back_stays_turned(monkeypatch):
    # 20396 14:15: 0.87 m from the post, the character's back to it on 14 empty reads after the step-in
    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['empty'] * 13 + ['prompt'] * 2)
    post = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    monkeypatch.setattr(scarecrow, '_position', lambda ui: (post[0] + .87, post[1]))
    ui._mg_face_nearby = Mock()
    ui._mg_move_to = Mock(return_value=True)
    faces = []
    monkeypatch.setattr(scarecrow, '_face_post', lambda ui, dummy, duration: faces.append(duration))
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    assert scarecrow._start(ui, spec, dummy) == 'triggered'
    assert faces == [90, 160]
    assert ui._mg_move_to.call_count == 2  # the approach and one step-in


def test_scarecrow_claims_the_chest_when_the_defence_is_already_over(monkeypatch):
    # 20351 12:05: no scarecrow, a 宝箱 row on every read and the chest marker 3 m away
    spec = minigame_spec(20351)
    ui = _scene(monkeypatch, spec, ['chest'] * 3)
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda img, **kw: ('宝箱', 'box') if img == 'chest' and '宝箱' in kw['keywords'] else None)
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions == ['chest']
    ui.control_reset.assert_not_called()


def test_scarecrow_20396_refused_entry_check_falls_back_to_facing(monkeypatch):
    # 20396 12:06: face_and_verify refused at 1.6 m and ended the challenge in 1.6 s
    from tasks.explore.minigames import scarecrow_entry

    spec = minigame_spec(20396)
    ui = _scene(monkeypatch, spec, ['empty'] * 3 + ['prompt'] * 2)
    ui._mg_face_nearby = Mock()
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(scarecrow_entry, 'face_and_verify', lambda *a: FAILED)
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    assert scarecrow._start(ui, spec, dummy) == 'triggered'
    ui._mg_face_nearby.assert_called_once_with(dummy)
    assert ui.actions == ['repair']


def test_scarecrow_keeps_the_ultimate_and_the_kibo_for_two_birds(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 2 + ['wave'] * 2 + ['pair'] * 2)
    pair = [SimpleNamespace(x=300, y=200, w=80, h=6), SimpleNamespace(x=700, y=210, w=80, h=6)]
    bars = {'pair': pair, 'wave': ['enemy']}
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda img: bars.get(img, []))
    live = ('quiet', 'wave', 'pair')
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image in live
    seen = []
    ui.control_step = lambda bars, no_burst=False, **kw: seen.append((len(bars), no_burst)) or 'attack'
    ui.solve_t23_defense_wave(spec)
    assert (1, True) in seen and (2, False) in seen


def _taps_at_once(monkeypatch):
    """The taps ahead go out in the look they belong to, not whenever a thread gets its turn beside this clock"""
    monkeypatch.setattr(scarecrow, 'threading', SimpleNamespace(Thread=lambda target, **kw: SimpleNamespace(
        start=target, is_alive=lambda: False, join=lambda *a: None)))


def test_scarecrow_the_attack_chain_goes_on_between_two_looks(monkeypatch):
    _taps_at_once(monkeypatch)
    # 12-21 20396: one tap a look made .95 attacks a second, a third of what the fights in the dungeons make
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 6 + ['end'] * 3)
    steps = iter(['attack', 'skill', 'attack', 'switch', 'attack'])
    ui.control_step = lambda bars, no_burst=False, **kw: next(steps, 'wait')
    assert ui.solve_t23_defense_wave(spec) == DONE
    x, y = scarecrow.FIGHT_ATTACK
    # The device waits for the swing before it, the look goes on
    assert ui.touches == [f'w 300\nd 3 {x} {y} 100\nc\nw 40\nu 3\nc\n'] * 3


def test_scarecrow_no_tap_ahead_with_an_unread_plate_in_view(monkeypatch):
    _taps_at_once(monkeypatch)
    # It may be far enough from the strike now, and in its way .3 s later
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 7 + ['end'] * 3)
    _name_plates(monkeypatch, lambda: 'unknown' if 6 <= ui.now <= 7 else None)
    monkeypatch.setattr(scarecrow, '_hold_strike', lambda *a: None)
    sent, attacks = [], []
    ui.device.touch_send = lambda builder: sent.append(ui.now)
    ui.control_tap = lambda button: attacks.append(ui.now)
    ui.control_step = lambda bars, no_burst=False, **kw: attacks.append(ui.now) or 'attack'
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert set(attacks) - set(sent) == {6., 7.} and len(sent) >= 3


def test_scarecrow_no_tap_goes_out_after_the_end_of_the_round(monkeypatch):
    _taps_at_once(monkeypatch)
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 92)
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line',
                        lambda _: f'{int(90 - ui.now) // 60:02}:{int(90 - ui.now) % 60:02}:00')
    sent, attacks = [], []
    ui.device.touch_send = lambda builder: sent.append(ui.now)
    ui.control_step = lambda bars, no_burst=False, **kw: attacks.append(ui.now) or 'attack'
    ui.solve_t23_defense_wave(spec)
    assert attacks[-1] == 89. and sent and max(sent) == 88.


def test_scarecrow_the_taps_ahead_need_the_bar_too(monkeypatch):
    _taps_at_once(monkeypatch)
    # The strike of the look a second after the last bar is the last one, its tap ahead would be too late
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 3 + ['quiet'] * 6 + ['end'] * 3)
    sent, attacks = [], []
    ui.device.touch_send = lambda builder: sent.append(ui.device.image)
    ui.control_step = lambda bars, no_burst=False, **kw: attacks.append(ui.device.image) or 'attack'
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert attacks == ['wave'] * 2 + ['quiet'] and sent == ['wave'] * 2


def test_scarecrow_no_taps_on_top_of_those_still_going_out():
    sent, go = [], threading.Event()
    ui = SimpleNamespace(device=SimpleNamespace(touch_send=lambda builder: sent.append(1) or go.wait(5.)))
    taps = scarecrow.AttackTaps(ui)
    taps.follow()
    taps.follow()
    go.set()
    taps.done()
    taps.follow()
    taps.done()
    assert len(sent) == 2


def test_scarecrow_looks_for_plates_twice_a_second_and_always_with_one_there(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 40)
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda image: [SimpleNamespace(center=(640, 200), w=60)])
    looks = []
    ui.control_step, ui.control_tap = lambda bars, no_burst=False, **kw: 'attack', lambda button: None
    monkeypatch.setattr(scarecrow, '_plates', lambda ui, spec: looks.append(round(ui.now, 1)) or [])
    _name_plates(monkeypatch, lambda: 'ordinary' if 6. <= ui.now <= 6.9 else None)
    stream = ui.loop

    def quick(**kw):
        for frame in stream(**kw):
            # Five looks a second once the defence runs
            ui.now -= .8 if ui.now > 5 else 0.
            yield frame

    ui.loop = quick
    ui.solve_t23_defense_wave(spec)
    before, during = [t for t in looks if 5. < t < 6.], [t for t in looks if 6. <= t <= 6.9]
    assert len(before) <= 2 and len(during) >= 4


def test_scarecrow_steps_off_a_flat_post_it_stands_on(monkeypatch):
    # 20395 12-19 06:04: on top of the damaged post at 0.29 m, no row on any read
    spec = minigame_spec(20395)
    ui = _scene(monkeypatch, spec, ['empty'] * 8 + ['prompt'] * 2)
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    monkeypatch.setattr(scarecrow, '_position', lambda ui: (dummy[0] + .2, dummy[1] + .2))
    ui._mg_face_nearby = Mock()
    ui._mg_move_to = Mock(return_value=True)
    monkeypatch.setattr(scarecrow, '_face_post', lambda *a: None)
    assert scarecrow._start(ui, spec, dummy) == 'triggered'
    point = [c.args[1] for c in ui._mg_move_to.call_args_list if c.kwargs.get('threshold') == .5][0]
    assert math.dist(point[:2], dummy[:2]) == pytest.approx(scarecrow.STEP_OFF)


@pytest.mark.parametrize('kind, held', [('attacker', False), ('ordinary', True), ('unknown', True)])
def test_scarecrow_every_plate_but_an_attackers_holds_the_strike(monkeypatch, kind, held):
    # A 闪光 kibo has the name of any other, so the name of another species is no permission
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 7 + ['end'] * 3)
    _name_plates(monkeypatch, lambda: kind if 6 <= ui.now <= 7 else None)
    bar = SimpleNamespace(center=(640, 200), w=60)
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda image: [bar] if image == 'wave' else [])
    ui.control_step = lambda bars, **kw: ui.actions.append(ui.device.image) or 'attack'
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions == ['repair'] + ['wave'] * (4 if held else 6) + ['chest']


def test_scarecrow_beside_an_unread_plate_only_single_hits(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 7 + ['end'] * 3)
    _name_plates(monkeypatch, lambda: 'unknown' if 6 <= ui.now <= 7 else None)
    bar = SimpleNamespace(center=(1000, 200), w=60)
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda image: [bar] if image == 'wave' else [])
    ui.control_step = lambda bars, no_burst=False, **kw: ui.actions.append('step') or 'attack'
    ui.control_tap = lambda button: ui.actions.append(button)
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions[3:7] == [scarecrow.FIGHT_ATTACK] * 2 + ['step'] * 2 and ui.actions[1:3] == ['step'] * 2


def test_scarecrow_a_special_kibo_read_in_the_round_ends_it(monkeypatch):
    ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 7 + ['end'] * 3)
    _name_plates(monkeypatch, lambda: 'special' if ui.now >= 6 else None)
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert ui.actions == ['repair'] + ['wave'] * 2
    assert ui.control_end.called


def _name_plates(monkeypatch, kind):
    from tasks.explore.minigames.plate_identity import PlateReader
    from tasks.kibo.plate import KiboPlate

    monkeypatch.setattr(PlateReader, 'look', lambda self, plates, now: (
        [(KiboPlate((600, 200), .8), kind())] if kind() else []))


WILD_PLACES = scarecrow._wild_places


def _post(pid):
    spec = minigame_spec(pid)
    return spec, spec.object_world_pos(spec.objects_by_tag('dummy')[0])


def test_scarecrow_posts_beside_a_wild_kibo_are_left_out(monkeypatch):
    played = []
    for spec in minigame_specs(types=[23]):
        ui, spec, _ = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 3 + ['end'] * 3, spec.id)
        monkeypatch.setattr(scarecrow, '_wild_places', WILD_PLACES)
        if ui.solve_t23_defense_wave(spec) == DONE:
            played.append(spec.id)
        else:
            assert ui.actions == []
    assert played == [20355, 20356, 20394, 20396]


def test_scarecrow_the_nearest_wild_kibo_of_the_posts():
    for pid, metres in ((20355, 27.6), (20394, 22.8), (20396, 19.6), (20395, 12.5)):
        spec, post = _post(pid)
        assert min(math.dist(w, post[:2]) for w in WILD_PLACES(spec, post)) == pytest.approx(metres, abs=.1)


def test_scarecrow_strikes_nothing_near_the_place_of_a_wild_kibo(monkeypatch):
    # 20394: 11 m out towards the wild kibo 22.8 m away she is 11.8 m from it, within the 12 m she may fight in
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 7 + ['end'] * 3, 20394)
    wild = min(WILD_PLACES(spec, anchor), key=lambda w: math.dist(w, anchor[:2]))
    monkeypatch.setattr(scarecrow, '_wild_places', WILD_PLACES)
    out = 11. / math.dist(wild, anchor[:2])
    near = tuple(a + (w - a) * out for a, w in zip(anchor[:2], wild))
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=near if 6 <= ui.now <= 7 else anchor[:2], similarity=.95, inlier=.8, camera=0., local=True,
        plane=spec.plane)
    back = []
    monkeypatch.setattr(scarecrow, '_return_step', lambda ui, fix, target, distance: back.append((ui.now, target)))
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert ui.actions == ['repair'] + ['wave'] * 4 + ['chest']
    assert back == [(6., anchor), (7., anchor)]


def test_scarecrow_strikes_nothing_while_her_place_is_not_known(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 8 + ['end'] * 3)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=None if 6 <= ui.now <= 8 else anchor[:2], similarity=.95, inlier=.8, camera=0., local=True,
        plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == DONE
    # The place read at 5 s counts at 6, not at 7 and 8
    assert ui.actions == ['repair'] + ['wave'] * 5 + ['chest']


def test_scarecrow_stays_at_the_post_if_a_lane_ends_beside_a_wild_kibo(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 5 + ['end'] * 3, 20355)
    monkeypatch.setattr(scarecrow, 'GUARD_MODE', {})
    monkeypatch.setattr(scarecrow, '_wild_places', WILD_PLACES)
    ui._mg_move_to = Mock(return_value=True)
    assert ui.solve_t23_defense_wave(spec) == DONE
    assert all(math.dist(c.args[1][:2], anchor[:2]) < 3. for c in ui._mg_move_to.call_args_list)


def test_scarecrow_begins_no_strike_further_out_than_one_may_carry_her(monkeypatch):
    # 20394 12-27 21:09:45: a skill begun 13.7 m from the post took her to 18.8 m
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 8 + ['end'] * 3)
    out = {5: 12.5, 6: 12.5, 8: 8., 9: None, 10: 6.9}
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0] + out.get(int(ui.now), 0.), anchor[1]) if out.get(int(ui.now), 0.) is not None else None,
        similarity=.95, inlier=.8, camera=0., local=True, plane=spec.plane)
    struck = []
    ui.control_step = lambda bars, **kw: struck.append(int(ui.now)) or 'attack'
    monkeypatch.setattr(scarecrow, '_return_step', lambda *a: None)
    ui.solve_t23_defense_wave(spec)
    # 9: her place is not told, and from 8 m one strike more could end beyond 12 m
    assert struck == [4, 7, 8, 10]


@pytest.mark.parametrize('camera, kept', [(162., 163.), (None, None)])
def test_scarecrow_walks_back_from_the_view_of_this_picture(monkeypatch, camera, kept):
    # 20394 12-27 21:09:47: the walk began with 327 degrees from before the fight, the view was at 162
    ui, spec, anchor = _defence(monkeypatch, [])
    ui.map_camera = 327.
    ui._mg_move_to = Mock(side_effect=lambda *a, **k: ui.map_camera)
    assert scarecrow._walk(ui, spec, anchor, camera, 2., 8.) == (
        None if kept is None else pytest.approx(162. + scarecrow.GotoController.CONE_OFFSET))


def test_scarecrow_every_walk_of_the_round_tells_the_view(monkeypatch):
    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['quiet'] * 5)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0] + (20. if ui.now == 5 else 0.), anchor[1]), similarity=.95, inlier=.8, camera=162.,
        local=True, plane=spec.plane)
    ui.map_camera, seen = 327., []
    ui._mg_move_to = lambda *a, **k: seen.append(ui.map_camera) or True
    ui.solve_t23_defense_wave(spec)
    # The approach has its own
    assert seen == [327., (162. + scarecrow.GotoController.CONE_OFFSET) % 360]


def _around(monkeypatch, kibo, view=lambda now: 0.):
    """A round with 60 looks, .4 s apart. `kibo(now)`: direction and kind of the wild kibo there, or None"""
    from tasks.explore.minigames.plate_identity import PlateReader
    from tasks.kibo.plate import KiboPlate

    ui, spec, anchor = _defence(monkeypatch, ['prompt'] * 2 + ['wave'] * 60)
    ui.turned = 0.

    def camera():
        return (view(ui.now) + ui.turned) % 360

    def look(self, plates, now):
        at = kibo(ui.now)
        off = scarecrow.angle_diff(at[0], camera()) if at else 90.
        x = 640 + scarecrow.CAMERA_FOCAL * math.tan(math.radians(off)) if abs(off) < 44 else None
        return [] if x is None else [(KiboPlate((round(x), 200), .8), at[1])]

    def turn(degrees):
        ui.turned += degrees

    monkeypatch.setattr(PlateReader, 'look', look)
    ui.joystick.camera_turn_rest = Mock(side_effect=turn)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=anchor[:2], similarity=.95, inlier=.8, camera=camera(), local=True, plane=spec.plane)
    ui.struck = []
    ui.control_step = lambda bars, **kw: ui.struck.append(ui.now) or 'attack'
    ui.control_tap = lambda button: ui.struck.append(ui.now)
    monkeypatch.setattr(scarecrow, '_wave_bars', lambda image: [SimpleNamespace(center=(640, 200), w=60)])
    loop = ui.loop

    def quick(**kw):
        for frame in loop(**kw):
            ui.now -= .6 if ui.now > 5 else 0.
            # Another object each time, as each picture is
            ui.device.image = frame[:1] + frame[1:]
            yield frame

    ui.loop = quick
    return ui, spec


def test_scarecrow_a_wild_kibo_gone_since_the_start_is_looked_for_before_the_first_strike(monkeypatch):
    # 20394 12-27: a 浮云 beside the post, gone .2 s after 调查 in the same view
    ui, spec = _around(monkeypatch, lambda now: (5., 'ordinary') if now <= 2 else None)
    ui.solve_t23_defense_wave(spec)
    assert ui.struck and ui.struck[0] >= 4. + scarecrow.PLATE_GONE
    ui.joystick.camera_turn_rest.assert_not_called()


def test_scarecrow_the_view_goes_back_to_where_the_wild_kibo_stood(monkeypatch):
    ui, spec = _around(monkeypatch, lambda now: (5., 'ordinary') if now <= 2 else None,
                       view=lambda now: 0. if now <= 2 else 80.)
    ui.solve_t23_defense_wave(spec)
    (turn,), _ = ui.joystick.camera_turn_rest.call_args
    assert turn == pytest.approx(-75., abs=2.) and ui.struck


@pytest.mark.parametrize('kind', ['ordinary', 'unknown', 'special'])
def test_scarecrow_a_wild_kibo_that_stays_for_the_round_ends_it_without_a_strike(monkeypatch, kind):
    ui, spec = _around(monkeypatch, lambda now: (5., 'ordinary') if now <= 2 else (12., kind))
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert not ui.struck


def test_scarecrow_no_strike_if_the_place_of_a_wild_kibo_cannot_be_looked_at(monkeypatch):
    ui, spec = _around(monkeypatch, lambda now: (5., 'ordinary') if now <= 2 else None,
                       view=lambda now: 0. if now <= 2 else 80.)
    ui.joystick.camera_turn_rest = Mock()
    assert ui.solve_t23_defense_wave(spec) == SKIP
    assert not ui.struck and ui.joystick.camera_turn_rest.call_count > 3


def _at(degrees, kind, text='', word=''):
    """One plate so far off the centre of the view, and what its name read"""
    from tasks.explore.minigames.plate_identity import _Track
    from tasks.kibo.plate import KiboPlate

    plate = KiboPlate((round(640 + scarecrow.CAMERA_FOCAL * math.tan(math.radians(degrees))), 200), .8)
    raw = 'ordinary' if text in ('浮云', '小岩蹄') else kind
    return plate, kind, _Track(plate.icon, 0., text, raw, word=word)


def _looks(before, pictures, camera=0., now=0., step=.4, started=False):
    for plates in pictures:
        before.look([p[:2] for p in plates], camera, now, started, [p[2] for p in plates])
        now += step
    return now


def test_a_place_counts_as_empty_after_enough_looks_from_the_middle_or_the_same_view():
    def looks(camera, count, step=.5):
        before = scarecrow.PlatesBefore()
        _looks(before, [[_at(36., 'ordinary')]])
        _looks(before, [[]] * count, camera, 1., step, started=True)
        return not before.places

    # 36 degrees right of the view it was read in
    assert looks(0., 4) and looks(36., 4) and looks(18., 4)
    assert not looks(0., 3) and not looks(0., 4, step=.3) and looks(0., 7, step=.3)
    # At the edge of another view, out of view, view not known
    assert not looks(10., 9) and not looks(180., 9) and not looks(None, 9)


@pytest.mark.parametrize('kind', ['ordinary', 'unknown'])
def test_a_kibo_not_seen_any_more_before_the_start_is_still_looked_for_after_it(kind):
    # The reader misses 6 of 18 plates that are there, so 4 looks without one may only end the reading
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(5., kind)]] + [[]] * 9)
    assert not before.unread() and len(before.places) == 1
    now = _looks(before, [[]] * 3, now=now, started=True)
    assert before.places
    _looks(before, [[]] * 2, now=now, started=True)
    assert not before.places


def test_an_unread_kibo_that_shows_again_is_unread_again():
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(5., 'unknown')]] + [[]] * 6)
    assert not before.unread()
    _looks(before, [[_at(8., 'unknown')]], now=now)
    assert before.unread() and len(before.places) == 1


@pytest.mark.parametrize('order', [1, -1])
def test_an_unread_kibo_beside_an_ordinary_one_stays_unread(order):
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(0., 'ordinary', '小岩蹄'), _at(10., 'unknown', '云')][::order]])
    assert before.unread() and len(before.places) == 2
    # Nobody saw its place empty while the other one stands there
    now = _looks(before, [[_at(0., 'ordinary', '小岩蹄')]] * 20, now=now)
    assert before.unread() and len(before.places) == 2
    _looks(before, [[]] * 5, now=now)
    assert not before.unread()


@pytest.mark.parametrize('reads, known', [
    # 20394 12-27 21:09:15.9 to 17.5
    ([('浮云', ''), ('云', ''), ('得云', ''), None, ('', ''), ('浮云', '')], True),
    ([('浮云', ''), ('云', ''), ('得云', ''), ('浮云', ''), ('云', '')], True),
    # Another name between, a word above one of the two or above one between
    ([('浮云', ''), ('小吉', ''), ('浮云', '')], False),
    ([('浮云', ''), ('小岩蹄', ''), ('浮云', '')], False),
    ([('浮云', 'word'), ('云', ''), ('浮云', '')], False),
    ([('浮云', ''), ('云', ''), ('浮云', 'word')], False),
    ([('浮云', ''), ('云', 'word'), ('浮云', '')], False),
    # More than 5 s apart, once only
    ([('浮云', '')] + [('云', '')] * 13 + [('浮云', '')], False),
    ([('浮云', ''), ('云', ''), ('云', '')], False)])
def test_two_exact_reads_with_parts_of_the_name_between_tell_the_species(reads, known):
    before = scarecrow.PlatesBefore()
    _looks(before, [[] if read is None else [_at(5., 'unknown', *read)] for read in reads])
    assert before.unread() is not known


@pytest.mark.parametrize('beside', ['云', '柔风鹰'])
def test_two_exact_reads_do_not_count_with_a_second_plate_beside_it(beside):
    kind = 'attacker' if beside == '柔风鹰' else 'unknown'
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(5., 'unknown', '浮云')], [_at(5., 'unknown', '云'), _at(15., kind, beside)],
                          [_at(5., 'unknown', '浮云')]])
    assert before.unread()
    if kind == 'attacker':
        # Alone from here on: the last exact read counts
        _looks(before, [[_at(5., 'unknown', '浮云')]], now=now)
        assert not before.unread()


def test_plates_on_a_picture_without_a_direction_are_kept():
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(5., 'unknown')]] * 3, camera=None)
    assert before.unread() and len(before.places) == 1
    now = _looks(before, [[]] * 9, now=now)
    assert before.unread()
    # The next read with a direction is that one
    now = _looks(before, [[_at(5., 'unknown')]], now=now)
    assert len(before.places) == 1
    _looks(before, [[]] * 5, now=now)
    assert not before.unread()


def test_an_unread_plate_on_a_picture_without_a_direction_is_not_hidden_by_a_known_place():
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(0., 'ordinary', '小岩蹄')]], camera=100.)
    assert not before.unread()
    # The known one out of view, the cone not read, an unread one there
    now = _looks(before, [[_at(5., 'unknown', '云')]], camera=None, now=now)
    assert before.unread()
    # Missed on a second picture without a direction, then on some with one
    now = _looks(before, [[]], camera=None, now=now)
    assert before.unread()
    now = _looks(before, [[]] * (scarecrow.PLATE_LOOKS - 1), camera=250., now=now)
    assert before.unread()
    _looks(before, [[]], camera=250., now=now)
    assert not before.unread()


@pytest.mark.parametrize('degrees, name, found', [(0., '小岩蹄', False), (-60., '浮云', True)])
def test_only_a_plate_that_can_be_the_unread_one_ends_the_wait_for_it(degrees, name, found):
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(0., 'ordinary', '小岩蹄')]], camera=100.)
    now = _looks(before, [[_at(5., 'unknown', '云')]], camera=None, now=now)
    # The known one at its place is another kibo
    now = _looks(before, [[_at(0., 'ordinary', '小岩蹄')]], camera=100., now=now)
    assert before.unread()
    _looks(before, [[_at(degrees, 'ordinary', name)]], camera=100., now=now)
    assert before.unread() is not found


@pytest.mark.parametrize('empty, seconds, known', [(0, 4., True), (0, 6., False), (5, 1.2, False)])
def test_a_part_of_the_name_keeps_a_kibo_known_for_5_seconds_and_not_after_its_place_was_empty(empty, seconds, known):
    before = scarecrow.PlatesBefore()
    now = _looks(before, [[_at(5., 'unknown', '浮云')]] * 2 + [[]] * empty)
    assert not before.unread()
    _looks(before, [[_at(5., 'unknown')]] * round(seconds / .4), now=now)
    assert before.unread() is not known
