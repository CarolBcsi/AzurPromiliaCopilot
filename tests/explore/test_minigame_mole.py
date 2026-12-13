"""Verify that T24 only opens at the actual sign and never attacks unidentified targets."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_MOUND, MG_MOLE_QUESTION, MG_MOLE_TIMER
from module.base.button import get_button
from tasks.explore.minigames import mole, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED, SKIP


def _session(monkeypatch, pl=12055):
    spec = minigame_spec(pl)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), image=None)
    ui.loop = lambda **kw: range(4)
    ui._mg_dismount = Mock()
    ui._mg_move_to = Mock(return_value=True)
    ui._mg_diag = Mock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda b: False
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.96, inlier=.67))
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: ('阅读', 'sign'))
    return ui, spec


@pytest.mark.parametrize('missing', [6040761, 6040770])
def test_unmapped_board_cannot_guess_entry_or_collect_rewards(monkeypatch, missing):
    ui, spec = _session(monkeypatch, 20267)
    broken = replace(spec, objects=tuple(o for o in spec.objects if o.spawner != missing))
    assert ui.solve_t24_pot_whack_wumi(broken) == SKIP
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl, sign', [
    (20267, (446.64, 1016.71, 252.084)),
    (20268, (330.53, 312.59, 204.855)),
])
def test_t24_recovered_sign_requires_arrival_before_reading(monkeypatch, pl, sign):
    ui, spec = _session(monkeypatch, pl)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    assert ui._mg_move_to.call_args.args == (spec.plane, sign)
    ui.device.click.assert_not_called()
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=sign[:2], similarity=.96, inlier=.67)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    ui.device.click.assert_called_once_with('sign')


@pytest.mark.parametrize('guard', ['special', 'plate', 'dialog', 'unrelated', 'one_frame', 'offsign', 'lost'])
def test_t24_sign_requires_two_safe_matching_readings(monkeypatch, guard):
    ui, spec = _session(monkeypatch)
    if guard == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    elif guard == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    elif guard == 'dialog':
        ui.appear = lambda b: b == POPUP_CONFIRM
    elif guard == 'unrelated':
        monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: ('阅读详情', 'other'))
    elif guard == 'one_frame':
        ui.loop = lambda **kw: range(1)
    elif guard == 'offsign':
        ui, spec = _session(monkeypatch, 20015)  # Its sign is 17 m from the challenge anchor.
    else:
        ui._mg_move_to.return_value = False
    assert ui.solve_t24_pot_whack_wumi(spec) != DONE
    ui.device.click.assert_not_called()


def test_t24_special_guard_rechecked_after_sign(monkeypatch):
    ui, spec = _session(monkeypatch)
    ui.field_special_kibo = lambda: ('rare',) if ui.device.click.called else None
    assert ui.solve_t24_pot_whack_wumi(spec) == SKIP
    ui.device.click.assert_called_once_with('sign')
    ui._mg_diag.assert_not_called()


def test_t24_countdown_is_not_active_play(monkeypatch):
    ui, spec = _session(monkeypatch)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    ui.device.click.assert_called_once_with('sign')
    ui._mg_diag.assert_not_called()


def test_12055_question_and_raised_target_must_be_present_together():
    image = np.full((720, 1280, 3), 85, np.uint8)
    # The scene includes a yellow flower, a leafy decoy and a real question mark.
    image[305:320, 420:440] = (215, 72, 39)
    image[320:338, 405:445] = (73, 162, 63)
    image[280:312, 790:820] = (245, 196, 74)
    image[288:319, 419:452] = get_button(MG_MOLE_QUESTION).templates[0].image
    assert not mole.mole_targets(image)
    image[319:382, 380:451] = get_button(MG_MOLE_MOUND).templates[0].image
    hits = mole.mole_targets(image)
    assert len(hits) == 1
    assert hits[0][:2] == pytest.approx((415, 350), abs=3)
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix = SimpleNamespace(position=(-214.88, -575.64), camera=0.)
    assert mole._visible_hole(image, fix, holes)[1] == holes[4]
    fix.camera = 180.
    assert mole._visible_hole(image, fix, holes) is None


def test_080237_small_question_and_daytime_mound_at_same_hole():
    import cv2

    image = np.full((720, 1280, 3), 85, np.uint8)
    day = get_button(MG_MOLE_MOUND).templates[2].image
    image[327:370, 747:795] = cv2.resize(day, (48, 43), interpolation=cv2.INTER_AREA)
    assert not mole.mole_targets(image)
    question = get_button(MG_MOLE_QUESTION).templates[0].image
    image[304:325, 782:804] = cv2.resize(question, (22, 21), interpolation=cv2.INTER_AREA)
    fix = SimpleNamespace(position=(-214.8, -577.02), camera=349.)
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    found = mole._visible_hole(image, fix, holes)
    assert found and found[1] == holes[3]
    image[327:370, 747:795] = (51, 135, 85)
    assert not mole.mole_targets(image)


def test_050900_rejects_far_mole_behind_near_hole(monkeypatch):
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix = SimpleNamespace(position=(-214.88, -575.64), camera=0.)
    monkeypatch.setattr(mole, 'mole_targets', lambda _: [(657, 317, .65)])
    assert mole._visible_hole(None, fix, holes) is None


@pytest.mark.parametrize('digits,expected', [
    ('00108', (0, 8, 8)), ('03108', (3, 5, 8)), ('08108', (8, 0, 8)),
    ('09108', (0, 0, 0)), ('0018', (0, 0, 0)), ('00109', (0, 0, 0)), ('80108', (0, 0, 0)),
])
def test_20016_counter_requires_exact_two_digit_goal(digits, expected):
    assert mole.OCR_MOLE_GOAL.format_result(digits) == expected


@pytest.mark.parametrize('bad', [None, 'title', 'timer', 'label', 'other', 'jp'])
def test_20016_white_goal_keeps_clock_observation_only_during_a_verified_round(monkeypatch, bad):
    spec = minigame_spec(12055 if bad == 'other' else 20016)
    ui = Mock()
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui.appear.side_effect = lambda a, **kw: (
        (a == MG_MOLE_TIMER and bad != 'timer') or (a == mole.MG_SUBMAP_CHALLENGE_CHECK and bad != 'title'))
    ui.match_white.return_value = bad != 'label'
    assert mole._round_hud(ui, spec) == (bad is None)
    if bad is None:
        ui.match_white.assert_called_once_with(MG_MOLE_GOAL, threshold=190, similarity=.86)
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()


def _playback(monkeypatch, scores):
    ui, spec = _session(monkeypatch)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.joystick = SimpleNamespace(camera_turn=Mock())
    ui._mg_settle = Mock()
    ui.field_attack = Mock()
    ui.is_field_locked_on = ui.is_mounted = ui.is_flying = lambda: False
    ui._mg_claim_all_rewards = Mock(return_value=DONE)
    ui._mg_is_challenge_hud = lambda: False
    ui.appear = lambda a: a in (MG_MOLE_GOAL, MG_MOLE_TIMER) and ui.score is not None
    hole = spec.object_world_pos(spec.objects_by_tag('hole')[0])
    fix = SimpleNamespace(position=(hole[0], hole[1] - 2.), rotation=0., camera=0., similarity=.95, inlier=.75)
    ui.minimap.update = lambda *a, **k: fix

    def frames(**kw):
        for score in scores:
            ui.score = score
            yield None

    ui.loop = frames
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (ui.score, 10 - ui.score, 10))
    monkeypatch.setattr(mole, '_visible_hole', lambda *args: (2., hole))
    monkeypatch.setattr(mole, 'walk_pulse', Mock())
    return ui, spec, [hole], fix


@pytest.mark.parametrize('bad', [
    'none', 'single', 'wrong_bearing', 'nonlocal', 'masked', 'wrong_score', 'unsafe_ground', 'plate',
])
def test_080237_front_ring_allows_one_short_walk_and_no_attack(monkeypatch, bad):
    ui, spec, _, fix = _playback(monkeypatch, [0] if bad == 'single' else [0] * 4)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix.position = (-214.8, -577.02)
    fix.local = bad != 'nonlocal'
    fix.camera = 180. if bad == 'wrong_bearing' else 349.
    ui.nav_walk = lambda _: SimpleNamespace(mesh=object())
    if bad != 'masked':
        ui.device.image[350:376, 731:811] = get_button(mole.MG_MOLE_RING).templates[0].image
    if bad == 'wrong_score':
        monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 0, 0))
    if bad == 'plate':
        ui.field_kibo_plates = Mock(side_effect=[[], [object()]])
    monkeypatch.setattr(mole, '_level_walk', lambda *args: bad != 'unsafe_ground')
    monkeypatch.setattr(mole, '_visible_hole', lambda *args: None)
    assert mole._play(ui, spec, holes) != DONE
    if bad == 'none':
        mole.walk_pulse.assert_called_once_with(ui.device, pytest.approx(-342., abs=1.), 1450)
    else:
        mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_080237_walk_from_sign_to_front_of_ring_stays_dry_and_level():
    from tasks.map.route.walk import load_walk

    spec = minigame_spec(12055)
    mesh = load_walk(spec.plane).mesh
    point = spec.object_world_pos(spec.objects_by_tag('hole')[3])
    assert mole._level_walk(mesh, (-214.8, -577.02), point, 1.9)
    assert not mole._level_walk(mesh, (-214.8, -577.02), (*point[:2], 143.), 1.9)
    assert not mole._level_walk(None, (-214.8, -577.02), point, 1.9)


def test_12055_turn_from_market_to_holes_does_not_authorise_movement(monkeypatch):
    ui, spec, _, fix = _playback(monkeypatch, [0, 0, 0])
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix.position = (-215.71, -575.59)
    fix.camera = 289.
    assert mole._view_hole(fix, holes) == holes[3]
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    ui.joystick.camera_turn.side_effect = lambda _: setattr(fix, 'camera', 8.)
    assert mole._play(ui, spec, holes) == FAILED
    ui.joystick.camera_turn.assert_called_once_with(pytest.approx(41.8, abs=1.))
    mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['single', 'unstable', 'lost', 'off_course', 'special', 'enemy'])
def test_12055_no_camera_input_without_two_safe_stable_readings(monkeypatch, bad):
    ui, spec, holes, fix = _playback(monkeypatch, [0] if bad == 'single' else [0, 0])
    fix.camera = 289.
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    if bad == 'unstable':
        fixes = [SimpleNamespace(**vars(fix)), fix]
        fix.camera = 264.
        ui.minimap.update = Mock(side_effect=fixes)
    elif bad == 'lost':
        fix.similarity = .45
    elif bad == 'off_course':
        fix.position = (0., 0.)
    elif bad == 'special':
        ui.field_special_kibo = Mock(side_effect=[None, ('shiny',)])
    elif bad == 'enemy':
        monkeypatch.setattr(mole, 'enemy_bars', Mock(side_effect=[[], [object()]]))
    assert mole._play(ui, spec, holes) != DONE
    ui.joystick.camera_turn.assert_not_called()
    mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()


def test_12055_camera_correction_is_bounded_even_if_lost_input(monkeypatch):
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 16)
    fix.camera = 289.
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    assert mole._play(ui, spec, holes) == FAILED
    assert ui.joystick.camera_turn.call_count == 4
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('second, clears', [
    ('00:59:10', 1), ('00：59：83', 1), ('01:03:10', 0), ('01:07:10', 0),
    ('00:15:05', 0), ('00:00:00', 0), ('00:69:21', 0), ('01:59:10', 0), ('0/10', 0),
])
def test_12055_only_real_clock_progress_extends_wait(monkeypatch, second, clears):
    ui, spec, holes, _ = _playback(monkeypatch, [])
    fake_clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: fake_clock.now))
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    monkeypatch.setattr(mole.OCR_MOLE_CLOCK, 'ocr_single_line', Mock(side_effect=['01:03:10', second]))

    def frames(**kw):
        ui.score = 0
        for fake_clock.now in (4., 8.):
            yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes) == FAILED
    assert ui.device.stuck_record_clear.call_count == clears
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['special', 'plate', 'enemy', 'lock', 'flying', 'missing', 'wrong_score', 'dialog'])
def test_midgame_guards_prevent_unverified_strike(monkeypatch, bad):
    ui, spec, holes, _ = _playback(monkeypatch, [0, 0, 0])
    if bad == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    elif bad == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    elif bad == 'enemy':
        monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()])
    elif bad == 'lock':
        ui.is_field_locked_on = lambda: True
    elif bad == 'flying':
        ui.is_flying = lambda: True
    elif bad == 'missing':
        monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    elif bad == 'wrong_score':
        monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 0, 0))
    else:
        ui.appear = lambda asset: asset == POPUP_CONFIRM
    assert mole._play(ui, spec, holes) != DONE
    mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_12055_far_target_or_misalignment_requires_another_observation(monkeypatch):
    ui, spec, holes, fix = _playback(monkeypatch, [0, 0])
    fix.rotation = 90.
    assert mole._play(ui, spec, holes) == FAILED
    mole.walk_pulse.assert_called_once()
    ui.field_attack.assert_not_called()
    fix.rotation = 0.
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: (6.3, holes[0]))
    assert mole._play(ui, spec, holes) == FAILED
    ui.field_attack.assert_not_called()


def test_no_repeat_on_miss_or_transient_score_and_no_unearned_chest(monkeypatch):
    ui, spec, holes, _ = _playback(monkeypatch, [0, 0, 0, 1, 0, 0, 0, None, None])
    assert mole._play(ui, spec, holes) == FAILED
    ui.field_attack.assert_called_once_with(taps=1)
    ui._mg_claim_all_rewards.assert_not_called()


def test_full_score_must_be_confirmed_and_gold_reward_claimed(monkeypatch):
    ui, spec, holes, _ = _playback(monkeypatch, [8, 8, 8, 8, 9, 9, 9, 9, 10, 10, None, None])
    ui._mg_claim_all_rewards.return_value = FAILED
    assert mole._play(ui, spec, holes) == FAILED
    assert ui.field_attack.call_count == 2
    ui._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


@pytest.mark.parametrize('bad', ['title', 'door', 'one_frame', 'other_height', 'dialog', None])
def test_t24_failed_result_only_exits_a_recognised_panel(monkeypatch, bad):
    ui, spec, holes, _ = _playback(monkeypatch, [None] if bad == 'one_frame' else [None] * 3)
    if bad == 'dialog':
        ui.appear = lambda a: a == POPUP_CONFIRM
    image = ui.device.image
    if bad != 'title':
        y = 185 if bad == 'other_height' else 241
        image[y:y+22, 557:720] = get_button(mole.MG_LINK_RESULT_HEADER).templates[0].image
    if bad != 'door':
        image[590:646, 362:408] = get_button(mole.MG_CLOUD_RESULT_EXIT).templates[0].image
    assert mole._play(ui, spec, holes) == FAILED
    if bad is None:
        ui.device.click.assert_called_once()
        assert tuple(ui.device.click.call_args.args[0].button) == (424, 605, 539, 631)
    else:
        ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _sunlit():
    image = np.full((720, 1280, 3), (207, 165, 102), np.uint8)
    image[501:561, 801:861] = get_button(mole.MG_MOLE_UNLOCKED).templates[0].image
    return image


def test_t24_pl12055_sand_colour_behind_white_reticle_does_not_mask_a_real_lock():
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=_sunlit())
    assert ui.is_field_locked_on()
    assert not mole._locked(ui)
    # A real selected target has a pronounced dark ring and gold interior.
    patch = ui.device.image[501:561, 801:861]
    patch[mole._RIM] = (55, 51, 42)
    assert ui.is_field_locked_on() and mole._locked(ui)
    ui.device.image[:] = (207, 165, 102)
    assert mole._locked(ui)


def test_t24_sunlit_mound_needs_its_own_question_mark():
    image = _sunlit()
    image[334:375, 515:561] = get_button(MG_MOLE_MOUND).templates[-1].image
    assert not mole.mole_targets(image)
    image[311:333, 549:569] = get_button(MG_MOLE_QUESTION).templates[-1].image
    hit, = mole.mole_targets(image)
    assert hit[:2] == pytest.approx((538, 354), abs=3)
    image[334:375, 515:561] = (53, 147, 90)
    assert not mole.mole_targets(image)


def test_t24_094256_confirmed_sunlit_ring_permits_a_walk_but_not_a_strike(monkeypatch):
    ui, spec, _, fix = _playback(monkeypatch, [0] * 5)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix.position = (-214.8, -575.)
    fix.camera, fix.local = 352., True
    ui.device.image = _sunlit()
    ui.device.image[371:397, 707:778] = get_button(mole.MG_MOLE_RING).templates[-1].image
    ui.is_field_locked_on = lambda: True
    ui.nav_walk = lambda _: SimpleNamespace(mesh=object())
    monkeypatch.setattr(mole, '_level_walk', lambda *args: True)
    monkeypatch.setattr(mole, '_visible_hole', lambda *args: None)
    assert mole._play(ui, spec, holes) == FAILED
    mole.walk_pulse.assert_called_once_with(ui.device, pytest.approx(-343.6, abs=.2), 1450)
    ui.field_attack.assert_not_called()


def test_t24_094256_distant_mound_on_front_ring_bearing_is_not_in_reach(monkeypatch):
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix = SimpleNamespace(position=(-214.8, -575.), camera=352.)
    monkeypatch.setattr(mole, 'mole_targets', lambda _: [(722, 334, .8)])
    assert mole._visible_hole(None, fix, holes) is None


@pytest.mark.parametrize('bad', [
    'none', 'missing_ring', 'duplicate', 'wrong_scale', 'far', 'other_board', 'other_server', 'wrong_side',
])
def test_t24_12055_side_mound_bearing_jitter_only_recovers_a_distant_walk(monkeypatch, bad):
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix = SimpleNamespace(position=(-214.84, -575.), camera=352.9, local=True)
    # watch_5672442825: the one-ring model missed this middle frame by .4px.
    # Check that the existing single-landmark path alone cannot accept it.
    image = _sunlit()
    if bad != 'missing_ring':
        image[371:397, 707:778] = get_button(mole.MG_MOLE_RING).templates[-1].image
    if bad == 'duplicate':
        holes.append((-217.49, -569.23, 138.841))
    if bad == 'other_board':
        spec = minigame_spec(12056)
    if bad == 'other_server':
        monkeypatch.setattr(mole, 'game_lang', lambda: 'other')
    hit = (538, 354, 1.)
    if bad == 'wrong_scale':
        hit = (542, 354, 1.)
    if bad == 'far':
        hit = (722, 334, .8)
    if bad == 'wrong_side':
        hit = (930, 354, 1.)
    monkeypatch.setattr(mole, 'mole_targets', lambda _: [hit])
    assert mole._visible_hole(image, fix, holes) is None
    result = mole._visible_hole(image, fix, holes, spec)
    if bad == 'none':
        assert result[1] == holes[4] and result[0] == pytest.approx(6.34, abs=.03)
    else:
        assert result is None


def test_12055_second_side_frame_completes_an_approach_only(monkeypatch):
    detect = mole._visible_hole
    ui, spec, _, fix = _playback(monkeypatch, [0, 0])
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    ui.device.image = _sunlit()
    ui.device.image[371:397, 707:778] = get_button(mole.MG_MOLE_RING).templates[-1].image
    fixes = [SimpleNamespace(position=p, local=True, camera=a, similarity=.98, inlier=.73, rotation=349.)
             for p, a in [((-214.82, -575.), 352.4), ((-214.84, -575.), 352.9)]]
    ui.minimap.update = Mock(side_effect=fixes)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: 0.))
    monkeypatch.setattr(mole, '_visible_hole', detect)
    monkeypatch.setattr(mole, 'mole_targets', Mock(side_effect=[[(537, 350, 1.)], [(538, 354, 1.)]]))
    assert mole._play(ui, spec, holes) == FAILED
    mole.walk_pulse.assert_called_once()
    assert mole.walk_pulse.call_args.args[2] == 1450
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['none', 'missing', 'far', 'ambiguous', 'nonlocal'])
def test_t24_094256_side_mound_needs_an_independent_ring(monkeypatch, bad):
    spec = minigame_spec(12055)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    fix = SimpleNamespace(position=(-214.82, -575.), camera=352., local=bad != 'nonlocal')
    image = _sunlit()
    if bad != 'missing':
        image[371:397, 707:778] = get_button(mole.MG_MOLE_RING).templates[-1].image
    image[334:375, 515:561] = get_button(MG_MOLE_MOUND).templates[-1].image
    image[311:333, 549:569] = get_button(MG_MOLE_QUESTION).templates[-1].image
    if bad == 'far':
        monkeypatch.setattr(mole, 'mole_targets', lambda _: [(538, 331, .8)])
    if bad == 'ambiguous':
        holes.append((-217.48, -569.23, 138.84))
    result = mole._visible_hole(image, fix, holes)
    if bad == 'none':
        assert result[1] == holes[4] and result[0] > 6.
    else:
        assert result is None


def _next_ring(image, index, x, y, scale):
    import cv2

    template = get_button(mole.MG_MOLE_RING).templates[index].image
    rim = cv2.resize(template, None, fx=scale, fy=scale)
    h, w = rim.shape[:2]
    image[y - h//2:y - h//2 + h, x - w//2:x - w//2 + w] = rim


@pytest.mark.parametrize('bad', ['none', 'stalled', 'sideways', 'missing', 'multiple', 'unsafe',
                                 'stale', 'plate', 'special', 'enemy', 'one_frame', 'other_hole'])
def test_t24_remeasure_the_enlarged_rim_before_a_second_step(monkeypatch, bad):
    from tasks.map.route.walk import load_walk

    ui, spec, _, fix = _playback(monkeypatch, [])
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    mesh = load_walk(spec.plane).mesh
    ui.nav_walk = lambda _: SimpleNamespace(mesh=mesh)
    fix.position = (-214.83, -574.98)
    fix.camera, fix.local, fix.plane = 352., True, spec.plane
    # 09:43 measured start, followed by a synthetic forward displacement
    # of 1.90m over the real plaza. Predicted rim centre (749,413).
    first, after = _sunlit(), _sunlit()
    _next_ring(first, 1, 742, 384, 1.)
    if bad != 'missing':
        _next_ring(after, 1, 749, 413, 1.245)
    if bad == 'multiple':
        after = _sunlit()
        _next_ring(after, 1, 700, 413, 1.245)
        _next_ring(after, 1, 798, 413, 1.245)
    if bad == 'unsafe':
        original = mole._level_walk
        monkeypatch.setattr(mole, '_level_walk', lambda m, p, *args: p[1] < -574 and original(m, p, *args))
    monkeypatch.setattr(mole, '_visible_hole', lambda *args: None)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: 0.))

    def frames(**kw):
        ui.score = 0
        ui.device.image = first
        yield None
        yield None
        ui.device.image = after
        if bad != 'stalled':
            fix.position = (-214.64, -573.09) if bad != 'sideways' else (-216.8, -573.)
        if bad == 'stale':
            fix.local = False
        if bad == 'other_hole':
            holes.append((-214.75, -569.36, 138.82))
        yield None
        if bad == 'plate':
            ui.field_kibo_plates = lambda: [object()]
        if bad == 'special':
            ui.field_special_kibo = lambda: 'protected'
        if bad == 'enemy':
            monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()])
        if bad != 'one_frame':
            yield None
        yield from [None] * (2 if bad == 'none' else 0)

    ui.loop = frames
    assert mole._play(ui, spec, holes) != DONE
    assert mole.walk_pulse.call_count == (2 if bad == 'none' else 1)
    if bad == 'none':
        assert 1200 <= mole.walk_pulse.call_args.args[2] <= 1300
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['camera', 'motion', 'nonlocal', 'wrong_plane', 'expired'])
def test_t24_near_mole_pair_must_still_be_current(monkeypatch, bad):
    ui, spec, holes, fix = _playback(monkeypatch, [])
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now))

    def frames(**kw):
        ui.score = 0
        yield None
        if bad == 'camera':
            fix.camera += 20.
        if bad == 'motion':
            fix.position = fix.position[0] + .6, fix.position[1]
        if bad == 'nonlocal':
            fix.local = False
        if bad == 'wrong_plane':
            fix.plane = 101000
        if bad == 'expired':
            clock.now += 3.
        yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes) != DONE
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', ['none', 'plate', 'single'])
def test_t24_blocked_ring_does_not_hide_a_newly_exposed_mole(monkeypatch, bad):
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 5)
    fix.local = True
    ui.nav_walk = lambda _: SimpleNamespace(mesh=object())
    ring = (-214.27, -569.38, 138.827)
    visible = Mock(side_effect=[None] * 3 + [(2., holes[0]), None if bad == 'single' else (2., holes[0])])
    monkeypatch.setattr(mole, '_visible_hole', visible)
    monkeypatch.setattr(mole, '_front_ring', lambda *args: ring)
    monkeypatch.setattr(mole, '_level_walk', Mock(return_value=False))
    if bad == 'plate':
        ui.field_kibo_plates = Mock(side_effect=[[], [], [], [], [object()]])
    assert mole._play(ui, spec, holes) != DONE
    assert mole._level_walk.call_count == 2
    assert ui.field_attack.call_count == int(bad == 'none')
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', ['none', 'one_frame', 'question_only', 'decoy', 'wrong_facing'])
def test_t24_12055_walk_and_reacquire_at_close_range_with_real_templates(monkeypatch, bad):
    import cv2

    from tasks.map.route.walk import load_walk

    detect = mole._visible_hole
    ui, spec, _, fix = _playback(monkeypatch, [])
    monkeypatch.setattr(mole, '_visible_hole', detect)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: 0.))
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    ui.nav_walk = load_walk
    fix.local, fix.plane, fix.camera = True, spec.plane, 352.
    fix.rotation = 185. if bad == 'wrong_facing' else 6.
    first, after, final = _sunlit(), _sunlit(), _sunlit()
    _next_ring(first, 1, 742, 384, 1.)
    _next_ring(after, 1, 749, 413, 1.245)
    # Project actual templates at the simulated 2.1m stop. A nearby
    # mound alone, or a marker over a leaf, cannot be a verified pair.
    for asset, x, y in ((MG_MOLE_MOUND, 720, 420), (MG_MOLE_QUESTION, 756, 366)):
        if bad == 'question_only' and asset == MG_MOLE_MOUND:
            continue
        tile = cv2.resize(get_button(asset).templates[-1].image, None, fx=1.7, fy=1.7)
        h, w = tile.shape[:2]
        final[y - h//2:y - h//2 + h, x - w//2:x - w//2 + w] = tile
    if bad == 'decoy':
        final[390:450, 685:754] = (51, 135, 85)

    def frames(**kw):
        ui.score = 0
        for frame, position in [(first, (-214.83, -574.98)), (after, (-214.64, -573.09)),
                                (final, (-214.48, -571.47))]:
            ui.device.image, fix.position = frame, position
            yield None
            if frame is final and bad == 'one_frame':
                break
            yield None
        if bad == 'none':
            yield None
            yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes) == FAILED
    assert mole.walk_pulse.call_count == 2 + int(bad == 'wrong_facing')
    if bad == 'none':
        ui.field_attack.assert_called_once_with(taps=1)
    else:
        ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['single', 'special', 'plate', 'combat', 'unstable', None])
def test_t24_104024_face_the_field_before_reading_after_two_fixes(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    ui.joystick = SimpleNamespace(camera_turn=Mock())
    ui._mg_settle = Mock()
    holes = [spec.object_world_pos(o) for o in spec.objects_by_tag('hole')]
    yaw = iter([308., 274.] if bad == 'unstable' else [308., 307.])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(-214.98, -574.96), camera=next(yaw), similarity=.99, inlier=.8)
    ui.loop = lambda **kw: range(1 if bad == 'single' else 2)
    if bad == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    if bad == 'plate':
        ui.field_kibo_plates = Mock(side_effect=[[], [object()]])
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    result = mole._face_field(ui, spec.pos, holes)
    if bad:
        assert result in (FAILED, SKIP)
        ui.joystick.camera_turn.assert_not_called()
    else:
        assert result is None
        ui.joystick.camera_turn.assert_called_once()
        assert 18 < ui.joystick.camera_turn.call_args.args[0] < 40
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('duration', [1, 3, 5])
def test_t24_plate_at_countdown_blocks_inputs_then_requires_two_fresh_hud_frames(monkeypatch, duration):
    ui, spec = _session(monkeypatch)
    ui.i = 0
    ui.appear = lambda a: a in (mole.MG_SUBMAP_CHALLENGE_CHECK, MG_MOLE_GOAL, MG_MOLE_TIMER)
    ui.field_kibo_plates = lambda: [object()] if ui.device.click.called and ui.i < duration else []

    def frames(**kw):
        for ui.i in range(5):
            yield None

    ui.loop = frames
    play = Mock(return_value=FAILED)
    monkeypatch.setattr(mole, '_play', play)
    assert mole.observe_mole(ui, spec) == (SKIP if duration == 5 else FAILED)
    ui.device.click.assert_called_once_with('sign')
    if duration == 5:
        play.assert_not_called()
    else:
        play.assert_called_once()
        assert ui.i == duration + 1
