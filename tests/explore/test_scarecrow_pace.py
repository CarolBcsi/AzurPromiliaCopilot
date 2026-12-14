"""Reproduce the two T23 return clusters without changing the configured team."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.combat.controller import detect_attack_telegraph
from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import scarecrow, scarecrow_pace
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_scarecrow import _scene


_MEASURED = {
    20395: ((417.26, 598.), (417.29, 597.99), .615),
    20351: ((696.79, 600.59), (696.79, 600.59), .487),
}


@pytest.mark.parametrize('pl, path', [
    (20396, [(0., 596.43, 729.19, 32.), (1.01, 593.85, 735., 356.),
             (1.21, 593.81, 735.03, 353.), (1.41, 593.79, 735.06, 354.)]),
    (20393, [(0., 428.28, 453.9, 4.), (1.42, 428.72, 453.86, 4.), (1.65, 428.97, 454.82, 3.),
             (1.93, 428.97, 455.48, 0.), (2.26, 428.99, 454.8, 3.), (2.68, 429.02, 454.73, 2.)]),
])
@pytest.mark.parametrize('bad', [None, 'frozen', 'camera', 'weak', 'stale', 'turned_again'])
def test_settle_after_skill_before_first_return(pl, path, bad):
    spec = minigame_spec(pl)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    image = np.zeros((720, 1280, 3), np.uint8)
    pace.record(1., 'skill')
    if pl == 20396:
        pace.record(2., 'attack')
    for i, (t, x, z, view) in enumerate(path):
        fix = SimpleNamespace(position=(x, z), camera=view, similarity=.96, inlier=.73)
        if bad != 'frozen':
            image[120:240, 240:420] = 30 * i
        last = i == len(path)-1
        if last and bad == 'camera':
            fix.camera += 38.
        if last and bad == 'weak':
            fix.similarity = .8
        if last and bad == 'stale':
            assert pace.returning(fix, image, 8.) is None
            return
        assert pace.returning(fix, image, t+3.) is (last and bad in (None, 'turned_again'))
    if bad == 'turned_again':
        # A failed return still cannot be repeated in the same direction.
        fix.position = x, z+1.6
        assert pace.returning(fix, image, t+4.) is False
        image[120:240, 240:420] = 255
        assert pace.returning(fix, image, t+4.5) is False


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'moving', 'camera', 'still_wrong', 'late', 'early', 'beyond', 'weak', 'missing', 'closer',
    'normal', 'reset',
])
def test_wrong_way_guard_return_needs_a_settled_different_heading(monkeypatch, bad):
    spec = minigame_spec(20396)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    image = np.zeros((720, 1280, 3), np.uint8)
    fix = SimpleNamespace(position=(anchor[0], anchor[1] + 7.4), camera=324., similarity=.961, inlier=.73)
    assert pace.returning(fix, image, 1.)
    fix.position = (anchor[0], anchor[1]+(14.1 if bad == 'beyond' else 6. if bad == 'normal' else 9.8))
    if bad == 'normal':
        assert pace.returning(fix, image, 2.5)
        return
    fix.camera = 321. if bad == 'still_wrong' else 155.
    if bad == 'weak':
        fix.inlier = .52
    first = pace.returning(fix, None if bad == 'missing' else image, 2.5)
    if bad in ('beyond', 'weak', 'missing'):
        assert first is None
        return
    assert first is False
    if bad == 'reset':
        pace.reset_return()
    if bad == 'moving':
        fix.position = (anchor[0]+.5, anchor[1]+9.8)
    if bad == 'closer':
        fix.position = (anchor[0], anchor[1]+6.8)
    if bad == 'camera':
        fix.camera = 173.
    if bad != 'duplicate':
        image[120:227, 290:366] = 128
    stamp = {'early': 2.521, 'late': 5.61}.get(bad, 3.2)
    result = pace.returning(fix, image, stamp)
    if bad == 'late':
        assert result is None
    else:
        assert result is (bad in (None, 'reset', 'closer'))


@pytest.mark.parametrize('bad', [
    None, 'rotation', 'combo', 'slot', 'unread', 'low', 'dodge', 'close', 'two', 'thick', 'far', 'other_profile',
])
def test_only_the_recognised_pursuit_kit_holds_a_single_distant_opening(monkeypatch, bad):
    from tasks.combat.profile import character_profile

    spec = minigame_spec(20396)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    ui = Mock()
    ui._control_slot = 2
    ui._control_slot_read = 1 if bad == 'slot' else 2
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    profile = character_profile(109001)
    if bad == 'other_profile':
        profile = replace(profile, skill_followup=False)
    ui._control_members = {} if bad == 'unread' else {2: SimpleNamespace(profile=profile)}
    ui.is_combo.return_value = bad == 'combo'
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .18 if bad == 'low' else 1.
    ui.control_detect_telegraph.return_value = 'red' if bad == 'dodge' else 'none'
    fix = SimpleNamespace(position=(anchor[0], anchor[1] + (3.4 if bad == 'far' else 1.3)))
    bar = EnemyBar(824, 330 if bad == 'close' else 67, 72, 7 if bad == 'thick' else 4)
    assert pace.incoming_flier(ui, fix, [bar] * (2 if bad == 'two' else 1)) is (bad is None)
    ui.control_step.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'later', 'no_frame', 'late', 'moved', 'far', 'many', 'near', 'thick', 'boss', 'combo', 'low',
    'weak', 'telegraph', 'rotation', 'jp', 'different',
])
def test_20395_distant_opening_limits_only_an_existing_decision(monkeypatch, bad):
    spec = minigame_spec(20395)
    if bad == 'different':
        spec = replace(spec, int_param='')
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    ui = Mock()
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    ui.is_combo.return_value = bad == 'combo'
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .18 if bad == 'low' else 1.
    ui.control_detect_telegraph.return_value = 'gold' if bad == 'telegraph' else 'none'
    p = (412., 599.06) if bad == 'far' else (413.03, 599.06)
    fix = SimpleNamespace(position=p, similarity=.97, inlier=.49 if bad == 'weak' else .68)
    prev = (9.5, (413.61, 599.06) if bad == 'moved' else p)
    if bad == 'late':
        prev = (7., p)
    if bad == 'no_frame':
        prev = None
    bar = EnemyBar(891, {'boss': 54, 'near': 322}.get(bad, 248), 53, 5 if bad == 'thick' else 3)
    if bad == 'later':
        assert pace.distant_opening(ui, (6.6, p), 7., fix, [bar])
    assert pace.distant_opening(ui, prev, 10., fix, [bar] * (2 if bad == 'many' else 1)) is (bad is None)
    ui.control_step.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'small', 'off_axis', 'same_side', 'rotation', 'telegraph', 'non_combo', 'stale',
    'weak', 'wrong_action', 'plate', 'rare', 'boss', 'low', 'jp', 'interrupted',
])
def test_20395_crossing_the_post_limits_one_followup_without_replacing_defence(monkeypatch, bad):
    spec = minigame_spec(20395)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 6)
    start, end = (410.72, 597.36), (414.80, 601.64)
    if bad == 'small':
        start = (413.70, 598.6)
    if bad == 'off_axis':
        start, end = (411.13, 601.37), (417.13, 601.37)
    if bad == 'same_side':
        start = (415.13, 602.37)
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui.is_combo = lambda: ui.device.image == 'wave' and bad != 'non_combo'
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    ui.control_detect_telegraph = lambda: 'gold' if bad == 'telegraph' else 'none'
    ui.field_kibo_plates = lambda: [1] if bad == 'plate' and ui.now == 6 else []
    ui.field_special_kibo = lambda: 'special' if bad == 'rare' and ui.now == 6 else None
    ui.hp_ratio = lambda: .16 if bad == 'low' and ui.now == 6 else 1.
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: .8 if bad == 'boss' and ui.now == 6 else None)
    ui.control_step = Mock(side_effect=['evade' if bad == 'wrong_action' else 'followup', 'attack', 'attack', 'attack'])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2] if ui.now < 5 else start if ui.now == 5 else end,
        plane=spec.plane, local=bad != 'interrupted' or ui.now != 5, camera=28., similarity=.975,
        inlier=.49 if bad == 'weak' else .78)
    if bad == 'stale':
        monkeypatch.setattr(scarecrow, 'time', SimpleNamespace(monotonic=lambda: 2.*ui.now))
        monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: f'01:{30 - 2*int(ui.now):02}:00')
    assert ui.solve_t23_defense_wave(spec) == (SKIP if bad in ('plate', 'rare', 'boss') else FAILED)
    if not bad:
        assert ui.control_step.call_args_list == [call(['enemy']), call(['enemy'], throttle=True),
                                                  call(['enemy']), call(['enemy'])]
    else:
        assert all(not c.kwargs for c in ui.control_step.call_args_list)
    if bad in ('plate', 'rare', 'boss', 'low'):
        ui.control_step.assert_called_once()
    ui.field_fight.assert_not_called()
    assert ui.actions == ['repair'] and not ui.chest_count


@pytest.mark.parametrize('spec', minigame_specs(types=[23]), ids=lambda spec: str(spec.id))
def test_first_lane_bias_tracks_real_board_geometry_without_triggering_combat(monkeypatch, spec):
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['quiet'] * 3)
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'cn')
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0], anchor[1] + 1.25), camera=340., similarity=.97, inlier=.68, local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == FAILED
    ui.joystick.camera_turn.assert_called_once_with(pytest.approx(27.8, abs=.2))
    ui.control_reset.assert_not_called()
    assert ui.actions == ['repair'] and not ui.chest_count


@pytest.mark.parametrize('bad', [
    'west', 'east', 'jp', 'low', 'weak', 'unstable', 'combo', 'plate', 'rare', 'single', 'after_bar', 'boss',
])
def test_20396_initial_camera_bias_requires_two_safe_quiet_looks(monkeypatch, bad):
    spec = minigame_spec(20396)
    frames = ['quiet'] * (2 if bad == 'single' else 3)
    if bad == 'after_bar':
        frames = ['quiet', 'wave', 'quiet', 'quiet']
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + frames)
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui.hp_ratio = lambda: .12 if bad == 'low' else 1.
    ui.is_combo = lambda: bad == 'combo' and ui.now > 2
    ui.field_kibo_plates = lambda: [1] if bad == 'plate' and ui.now == 5 else []
    ui.field_special_kibo = lambda: 'rare' if bad == 'rare' and ui.now == 5 else None
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: .8 if bad == 'boss' and ui.now == 5 else None)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(592.97, 727.60), camera=354. if bad == 'unstable' and ui.now < 5 else 340.,
        similarity=.86 if bad == 'weak' else .97, inlier=.68, local=True, plane=spec.plane)
    if bad in ('west', 'east'):
        yaw = 296. if bad == 'west' else 128.
        ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=(592.97, 727.60), camera=yaw, similarity=.97, inlier=.68, local=True, plane=spec.plane)
    assert ui.solve_t23_defense_wave(spec) == (SKIP if bad in ('plate', 'rare', 'boss') else FAILED)
    if bad == 'west':
        ui.joystick.camera_turn.assert_called_once_with(pytest.approx(55., abs=.3))
    elif bad == 'east':
        ui.joystick.camera_turn.assert_called_once_with(-72.)
    else:
        ui.joystick.camera_turn.assert_not_called()
    ui.control_reset.assert_not_called()
    assert ui.actions == ['repair'] and not ui.chest_count


def _session(monkeypatch, pid):
    spec = minigame_spec(pid)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    radius = min(math.dist(spec.object_world_pos(o)[:2], anchor[:2])
                 for o in spec.objects if o.expand_id == 23110) / 4.
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'cn')
    pace = scarecrow_pace.GuardPace(spec, anchor, radius)
    ui = SimpleNamespace(is_combo=lambda: True, is_hp_bar=lambda: True, hp_ratio=lambda: .81,
                         control_detect_telegraph=lambda: 'none')

    def fix(distance):
        return SimpleNamespace(position=(anchor[0], anchor[1] + distance), plane=spec.plane, local=True,
                               similarity=.952, inlier=.72, camera=10.)

    return ui, pace, fix


@pytest.mark.parametrize('pid,actions,before,after,when,limited', [
    (20396, [(17.811, 'ultimate')], 2.5, 3.2, 18.255, True),
    (20396, [(24.025, 'skill'), (24.64, 'followup')], 1.6, 1.6, 25.302, True),
    (20355, [(52.582, 'attack')], 3.8, 3.8, 53.645, True),
    (20355, [(74.1, 'attack')], 3.8, 4., 75.233, True),
    (20396, [(17.811, 'ultimate')], 3.2, 2.5, 18.255, False),
    (20396, [(17.811, 'ultimate')], 2.5, 3.2, 19.155, False),
    (20396, [(24.025, 'skill'), (24.64, 'followup')], 1.6, .9, 25.302, False),
    (20355, [(52.582, 'attack')], 3.8, 3.8, 53.111, False),
    (20355, [(52.582, 'attack')], 3.8, 4.3, 53.645, False),
    (20355, [(52.582, 'attack')], 3.9, 3.2, 53.645, False),
    (20355, [(24.025, 'skill'), (24.64, 'followup')], 1.6, 1.6, 25.8, False),
    (20351, [(17.811, 'ultimate')], 2.5, 3.2, 18.255, False),
])
def test_short_only_after_the_observed_sequences(monkeypatch, pid, actions, before, after, when, limited):
    ui, pace, fix = _session(monkeypatch, pid)
    for t, action in actions:
        pace.record(t, action)
    assert pace.limit(ui, (actions[-1][0], fix(before).position), when, fix(after), [1]) == limited
    if limited:
        pace.record(when, 'attack')
        assert not pace.limit(ui, (when, fix(3.8).position), when+1., fix(3.9), [1])
        pace.record(when+1., 'ultimate')
        assert not pace.limit(ui, (when+1., fix(2.5).position), when+1.6, fix(3.2), [1])


@pytest.mark.parametrize('bad', [
    'red', 'gold', 'low', 'no_hp', 'quiet', 'no_bar', 'interrupted', 'old', 'global', 'weak', 'plane',
    'rotation', 'different_frame', 'jp',
])
def test_pacing_never_replaces_defensive_responses_or_a_configured_rotation(monkeypatch, bad):
    ui, pace, fix = _session(monkeypatch, 20396)
    if bad == 'jp':
        monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'jp')
        pace = scarecrow_pace.GuardPace(minigame_spec(20396), pace.anchor, pace.radius)
    if bad in ('red', 'gold'):
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[245:280, 475:515] = (255, 45, 50) if bad == 'red' else (252, 217, 46)
        ui.control_detect_telegraph = lambda: detect_attack_telegraph(frame)
        assert ui.control_detect_telegraph() == bad
    ui.is_hp_bar = lambda: bad != 'no_hp'
    ui.is_combo = lambda: bad != 'quiet'
    ui.hp_ratio = lambda: .42 if bad == 'low' else 1.
    if bad == 'rotation':
        ui._control_rotation_runner = object()
    pace.record(17.811, 'ultimate')
    previous = None if bad == 'interrupted' else (17.7 if bad == 'different_frame' else 17.811, fix(2.5).position)
    here = fix(3.2)
    here.local = bad != 'global'
    if bad == 'weak':
        here.inlier = .36
    if bad == 'plane':
        here.plane = 100000
    assert not pace.limit(ui, previous, 20. if bad == 'old' else 18.255, here, [] if bad == 'no_bar' else [1])


@pytest.mark.parametrize('pid', [20355, 20396])
@pytest.mark.parametrize('bad', [None, 'telegraph', 'interrupted', 'rotation', 'wild', 'rare', 'boss', 'low'])
def test_real_scarecrow_loop_only_limits_one_existing_input_and_still_aborts(monkeypatch, pid, bad):
    spec = minigame_spec(pid)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 6)
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'cn')
    ui.is_combo = lambda: ui.device.image == 'wave'
    ui.control_detect_telegraph = lambda: 'gold' if bad == 'telegraph' else 'none'
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    ui.control_step = Mock(side_effect=['ultimate', 'attack', 'attack', 'attack'])
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.now == 6 else []
    ui.field_special_kibo = lambda: 'special' if bad == 'rare' and ui.now == 6 else None
    ui.hp_ratio = lambda: .15 if bad == 'low' and ui.now == 6 else .91
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: .5 if bad == 'boss' and ui.now == 6 else None)

    def update(*a, **k):
        distance = 2.5 if ui.now < 6 else 3.2
        return SimpleNamespace(position=(spec.pos[0], spec.pos[1]+distance), plane=spec.plane, similarity=.95,
                               local=not (bad == 'interrupted' and ui.now == 6), inlier=.78, camera=17.)

    ui.minimap.update = update
    status = ui.solve_t23_defense_wave(spec)
    assert status == (SKIP if bad in ('wild', 'rare', 'boss') else FAILED)
    if bad is None:
        assert ui.control_step.call_args_list == [call(['enemy']), call(['enemy'], throttle=True),
                                                  call(['enemy']), call(['enemy'])]
    else:
        assert all(not c.kwargs for c in ui.control_step.call_args_list)
    if bad in ('wild', 'rare', 'boss', 'low'):
        ui.control_step.assert_called_once_with(['enemy'])
    ui.control_reset.assert_called_once_with(keep_team=True, record_ocr=False)
    ui.control_end.assert_called_once()
    ui.field_fight.assert_not_called()
    assert ui.actions == ['repair']
    assert not ui.chest_count


@pytest.mark.parametrize('pid', _MEASURED)
@pytest.mark.parametrize('bad', [
    None, 'other_side', 'drift', 'inward', 'wrong_action', 'short', 'late', 'interrupted', 'two_bars',
    'quiet', 'telegraph', 'counter', 'rotation', 'low', 'no_hp', 'no_combo', 'wrong_plane', 'global',
    'weak', 'inlier', 'jp', 'different_anchor', 'different_board', 'different_radius',
])
def test_adjacent_skill_is_local_to_a_verified_single_bar_at_the_same_position(monkeypatch, pid, bad):
    ui, pace, new_fix = _session(monkeypatch, pid)
    old, pos, elapsed = _MEASURED[pid]
    fix = new_fix(0.)
    fix.position = pos
    if bad == 'other_side':
        old = fix.position = tuple(2 * a - b for a, b in zip(pace.anchor, pos))
    if bad == 'drift':
        old = pos[0], pos[1] + .65
    if bad == 'inward':
        old = pos[0] + (.3 if pid == 20395 else -.3), pos[1]
    if bad in ('different_anchor', 'different_board', 'different_radius', 'jp'):
        spec = minigame_spec(pid)
        anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
        if bad == 'different_anchor':
            anchor = spec.pos
        if bad == 'different_board':
            spec = replace(spec, objects=spec.objects[:-1])
        if bad == 'jp':
            monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'jp')
        pace = scarecrow_pace.GuardPace(spec, anchor, 4.3 if bad == 'different_radius' else pace.radius)
    if bad == 'short':
        elapsed = .2
    if bad == 'late':
        elapsed = .9
    if bad in ('telegraph', 'counter'):
        ui.control_detect_telegraph = lambda: 'red' if bad == 'telegraph' else 'gold'
    if bad == 'rotation':
        ui._control_rotation_runner = object()
    ui.is_hp_bar = lambda: bad != 'no_hp'
    ui.hp_ratio = lambda: .45 if bad == 'low' else .89
    ui.is_combo = lambda: bad != 'no_combo'
    fix.plane = 100000 if bad == 'wrong_plane' else 101000
    fix.local = bad != 'global'
    fix.similarity = .86 if bad == 'weak' else .96
    fix.inlier = .48 if bad == 'inlier' else .74
    bars = [] if bad == 'quiet' else [1, 2] if bad == 'two_bars' else [1]
    pace.record(4., 'switch' if bad == 'wrong_action' else 'skill')
    previous = None if bad == 'interrupted' else (4., old)
    assert pace.limit(ui, previous, 4. + elapsed, fix, bars) is (bad is None)
    if bad is None:
        pace.record(5., 'skill')
        assert not pace.limit(ui, (5., old), 5. + elapsed, fix, bars)
        pace.record(7., 'skill')
        assert pace.limit(ui, (7., old), 7. + elapsed, fix, bars)


@pytest.mark.parametrize('pid', _MEASURED)
@pytest.mark.parametrize('bad', [None, 'wild', 'rare', 'boss', 'rotation', 'telegraph', 'low'])
def test_only_the_second_decision_is_limited_and_the_original_guard_still_owns_the_turn(monkeypatch, pid, bad):
    spec = minigame_spec(pid)
    old, pos, elapsed = _MEASURED[pid]
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 6)
    source = ui.loop

    def frames(**kw):
        for frame in source(**kw):
            if ui.now == 6.:
                ui.now = 5. + elapsed
            yield frame

    ui.loop = frames
    ui.is_combo = lambda: ui.device.image == 'wave'
    ui.control_detect_telegraph = lambda: 'red' if bad == 'telegraph' else 'none'
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    ui.control_step = Mock(side_effect=['skill', 'attack', 'attack', 'attack'])
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.now > 5. else []
    ui.field_special_kibo = lambda: 'rare' if bad == 'rare' and ui.now > 5. else None
    ui.hp_ratio = lambda: .18 if bad == 'low' and ui.now > 5. else .89
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: .5 if bad == 'boss' and ui.now > 5. else None)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2] if ui.now < 5. else old if ui.now == 5. else pos,
        similarity=.96, inlier=.75, camera=318. if pid == 20395 else 24.6, local=True, plane=spec.plane)
    result = ui.solve_t23_defense_wave(spec)
    assert result == (SKIP if bad in ('wild', 'rare', 'boss') else FAILED)
    if bad is None:
        assert ui.control_step.call_args_list == [call(['enemy']), call(['enemy'], throttle=True),
                                                  call(['enemy']), call(['enemy'])]
    else:
        assert all(not c.kwargs for c in ui.control_step.call_args_list)
    if bad in ('wild', 'rare', 'boss', 'low'):
        ui.control_step.assert_called_once()
    ui.control_end.assert_called_once()
    ui.field_fight.assert_not_called()
    assert ui.actions == ['repair'] and not ui.chest_count
