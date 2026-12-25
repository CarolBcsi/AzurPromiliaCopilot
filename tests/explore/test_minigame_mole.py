"""Verify that T24 only opens at the actual sign and never attacks unidentified targets."""
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_TIMER
from module.base.button import get_button
from tasks.explore.minigames import mole, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED, SKIP


def _session(monkeypatch, pl=12055):
    spec = minigame_spec(pl)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), image=None, screenshot_interval_set=Mock())
    ui.loop = lambda **kw: range(4)
    ui._mg_dismount = Mock()
    ui._mg_move_to = Mock(return_value=True)
    ui._mg_diag = Mock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda b: False
    ui.follower_state = lambda: 'away'
    ui.follower_set = Mock(return_value=True)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.96, inlier=.67))
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: ('阅读', 'sign'))
    ui._has_nav_context = lambda: False
    ui.camera_set = Mock(return_value=True)
    # Going round the board for its row: test_minigame_prompt
    monkeypatch.setattr('tasks.explore.minigames.prompt.open_prompt', lambda *a, **kw: False)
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


@pytest.mark.parametrize('frames, read', [((1,), True), ((1, 2, 3, 4), False)])
def test_t24_a_passing_plate_at_the_board_holds_the_reading(monkeypatch, frames, read):
    """12-16 11:38 / 11:40: sparkles matched the plate icon at .71 on one frame at the 20505 and 12056 boards."""
    ui, spec = _session(monkeypatch)
    # Call 0 is the arrival check
    calls = iter(range(100))
    ui.field_kibo_plates = lambda: [object()] if next(calls) in frames else []
    ui.solve_t24_pot_whack_wumi(spec)
    if read:
        ui.device.click.assert_called_once_with('sign')
    else:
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


@pytest.mark.parametrize('digits,expected', [
    ('00108', (0, 8, 8)), ('03108', (3, 5, 8)), ('08108', (8, 0, 8)),
    ('09108', (0, 0, 0)), ('0018', (0, 0, 0)), ('00109', (0, 0, 0)), ('80108', (0, 0, 0)),
    # PL12056 22:13: 02/15 at night, 35 frames in a row
    ('02115', (2, 13, 15)), ('021115', (2, 13, 15)), ('16115', (0, 0, 0)),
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


POST = mole.Post((0., 0.), 0.)


def _playback(monkeypatch, scores):
    """A round of frames: `scores` per frame (None: the HUD is gone). What the pilot does is test_mole_pilot"""
    ui, spec = _session(monkeypatch)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.joystick = Mock()
    ui._mg_settle = Mock()
    ui.field_attack = Mock()
    ui.nav_walk = lambda plane: None
    ui.is_field_locked_on = ui.is_mounted = ui.is_flying = lambda: False
    ui._mg_claim_all_rewards = Mock(return_value=DONE)
    ui._mg_is_challenge_hud = lambda: False
    ui.appear = lambda a: a in (MG_MOLE_GOAL, MG_MOLE_TIMER) and ui.score is not None
    hole = spec.object_world_pos(spec.objects_by_tag('hole')[0])
    fix = SimpleNamespace(position=(hole[0], hole[1] - 4.), rotation=0., camera=0., similarity=.95, inlier=.75)
    ui.minimap.update = lambda *a, **k: fix
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now))
    ui.pilot = Mock(strikes=0)
    ui.pilot.lost.return_value = True
    ui.pilot.swung_within.return_value = False
    monkeypatch.setattr(mole, 'Pilot', lambda *args, **kwargs: ui.pilot)

    def frames(**kw):
        for ui.i, score in enumerate(scores):
            ui.score = score
            clock.now = 1. + ui.i * .45
            yield None

    ui.loop = frames
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (ui.score, 10 - ui.score, 10))
    ui.field_tap = Mock()
    return ui, spec, [hole], fix


@pytest.mark.parametrize('last, result', [(3, FAILED), (29, SKIP)])
def test_a_lock_right_after_our_strike_is_her_own(monkeypatch, last, result):
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 12 if last == 3 else [0] * 30)
    # A lock from frame 1, after the strike on frame 0: she plays on for 2.5 s of it, one that stays ends the round
    ui.is_field_locked_on = lambda: 1 <= ui.i <= last
    ui.pilot.swung_within.side_effect = lambda seconds: ui.i * .45 < seconds
    monkeypatch.setattr(mole, '_reticle_idle', lambda image: False)
    assert mole._play(ui, spec, holes, POST) == result
    assert ui.pilot.act.call_count == (12 if last == 3 else 6)


def test_score_moves_on_two_equal_readings_also_down_after_a_decoy(monkeypatch):
    # 3 -> 1 (a decoy took two points), then 1 -> 2 after the next strike
    scores = [3, 3, 3, 1, 1, 1, 1, 2, 2, 2]
    ui, spec, holes, _ = _playback(monkeypatch, scores)
    seen = []
    monkeypatch.setattr(mole.logger, 'info', lambda text: seen.append(text))
    assert mole._play(ui, spec, holes, POST) == FAILED
    # The reach of her swing is learnt from what scored
    assert ui.pilot.scored.call_count == 2
    assert [t for t in seen if 'score' in t] == [
        'T24 pl=12055: score 0 -> 3/10', 'T24 pl=12055: score 3 -> 1/10', 'T24 pl=12055: score 1 -> 2/10']


@pytest.mark.usefixtures('slow_looks')
def test_full_score_must_be_confirmed_and_gold_reward_claimed(monkeypatch):
    ui, spec, holes, _ = _playback(monkeypatch, [9, 9, 9, 10, 10, 10, None, None])
    ui._mg_claim_all_rewards.return_value = FAILED
    assert mole._play(ui, spec, holes, POST) == FAILED
    ui._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)
    # Nothing is struck any more once ten are confirmed, and she stops: the last order was a run
    assert ui.pilot.act.call_count == 5
    calls = [name for name, *_ in ui.pilot.method_calls if name in ('act', 'halt')]
    assert calls[:6] == ['act'] * 5 + ['halt']


def test_one_reading_of_ten_is_no_success(monkeypatch):
    ui, spec, holes, _ = _playback(monkeypatch, [9, 9, 10, None, None])
    assert mole._play(ui, spec, holes, POST) == FAILED
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['special', 'plate', 'enemy', 'lock', 'flying', 'dialog', 'lost'])
def test_midgame_guards_prevent_a_strike(monkeypatch, bad):
    ui, spec, holes, fix = _playback(monkeypatch, [0, 0, 0])
    if bad == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    elif bad == 'plate':
        ui.field_kibo_plates = lambda: [object()]
        monkeypatch.setattr(mole, '_plates_near', lambda image: [object()])
    elif bad == 'enemy':
        monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()])
    elif bad == 'lock':
        ui.is_field_locked_on = lambda: True
    elif bad == 'flying':
        ui.is_flying = lambda: True
    elif bad == 'lost':
        fix.similarity = .5
    else:
        ui.appear = lambda asset: asset == POPUP_CONFIRM
    assert mole._play(ui, spec, holes, POST) != DONE
    ui.pilot.act.assert_not_called()
    if bad not in ('special', 'dialog'):
        ui.pilot.halt.assert_called()
    # The stick is let go however a round ends
    ui.joystick.release.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('last, result, strikes', [(3, FAILED, 6), (8, SKIP, 0)])
def test_a_passing_plate_holds_inputs_a_staying_one_ends_the_round(monkeypatch, last, result, strikes):
    """PL12055 01:53: a firefly read as a kibo plate for about a second."""
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 10)
    monkeypatch.setattr(mole, '_plates_near', lambda image: [object()] if ui.i <= last else [])
    assert mole._play(ui, spec, holes, POST) == result
    assert ui.pilot.act.call_count == strikes


@pytest.mark.parametrize('last, result, strikes', [(3, FAILED, 6), (8, SKIP, 0)])
def test_a_passing_enemy_bar_holds_inputs_a_staying_one_ends_the_round(monkeypatch, last, result, strikes):
    """12055 16:11: one enemy, mount or flight reading two seconds after a strike ended a running round."""
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 10)
    monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()] if ui.i <= last else [])
    assert mole._play(ui, spec, holes, POST) == result
    assert ui.pilot.act.call_count == strikes


def test_an_unread_counter_keeps_the_score_and_the_strikes(monkeypatch):
    """PL12056 22:13: the counter read (0, 0, 0) for 35 s and the round stopped looking for moles."""
    ui, spec, holes, _ = _playback(monkeypatch, [0] * 3)
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 0, 0))
    assert mole._play(ui, spec, holes, POST) == FAILED
    assert ui.pilot.act.call_count == 3
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('last, result, strikes', [(1, FAILED, 8), (30, SKIP, 0)])
def test_a_passing_lock_reading_holds_a_staying_one_ends_the_round(monkeypatch, last, result, strikes):
    """20016 07:07: the golden quest marker drifted over the lock button for one frame. 20015 11:41: a lock that
    stays is let go with the lock button twice before it ends the round."""
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 10 if last == 1 else [0] * 30)
    ui.is_field_locked_on = lambda: ui.i <= last
    monkeypatch.setattr(mole, '_reticle_idle', lambda image: False)
    assert mole._play(ui, spec, holes, POST) == result
    assert ui.pilot.act.call_count == strikes
    if result == SKIP:
        assert [c.args for c in ui.field_tap.call_args_list] == [(mole.FIGHT_LOCKON,)] * 2


def test_a_released_lock_lets_the_round_go_on(monkeypatch):
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 12)
    ui.is_field_locked_on = lambda: not ui.field_tap.called
    monkeypatch.setattr(mole, '_reticle_idle', lambda image: False)
    assert mole._play(ui, spec, holes, POST) == FAILED
    ui.field_tap.assert_called_once_with(mole.FIGHT_LOCKON)
    assert ui.pilot.act.call_count > 0


@pytest.mark.parametrize('second, clears', [
    ('00:59:10', 1), ('00：59：83', 1), ('01:03:10', 0), ('01:07:10', 0),
    ('00:15:05', 0), ('00:00:00', 0), ('00:69:21', 0), ('01:59:10', 0), ('0/10', 0),
])
def test_12055_only_real_clock_progress_extends_wait(monkeypatch, second, clears):
    ui, spec, holes, _ = _playback(monkeypatch, [])
    fake_clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: fake_clock.now, time=lambda: fake_clock.now))
    monkeypatch.setattr(mole.OCR_MOLE_CLOCK, 'ocr_single_line', Mock(side_effect=['01:03:10', second]))

    def frames(**kw):
        ui.score = 0
        for fake_clock.now in (4., 8.):
            yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes, POST) == FAILED
    assert ui.device.stuck_record_clear.call_count == clears
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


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
    assert mole._play(ui, spec, holes, POST) == FAILED
    if bad is None:
        ui.device.click.assert_called_once()
        assert tuple(ui.device.click.call_args.args[0].button) == (424, 605, 539, 631)
    else:
        ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _complete(stars):
    """The finished round panel of 12055 09:15: COMPLETE!!, the exit door, `stars` gold stars."""
    image = np.full((720, 1280, 3), 60, np.uint8)
    image[228:298, 330:630] = get_button(mole.MG_MOLE_COMPLETE).templates[0].image
    image[555:611, 363:409] = get_button(mole.MG_MOLE_RESULT_EXIT).templates[0].image
    for x, y in mole._STARS[:stars]:
        image[y - 16:y + 16, x - 16:x + 16] = (250, 215, 90)
    return image


@pytest.mark.parametrize('stars', [0, 1, 2, 3])
def test_complete_panel_counts_its_stars(stars):
    button, lit = mole._complete_exit(_complete(stars))
    assert lit == stars and button == (425, 570, 540, 596)
    # 12055 00:07: the translucent door matched .779 over the blurred field, the banner .97
    image = _complete(stars)
    image[555:611, 363:409] = 90
    assert mole._complete_exit(image) == ((425, 570, 540, 596), stars)
    assert mole._complete_exit(np.full((720, 1280, 3), 60, np.uint8)) is None


@pytest.mark.parametrize('stars, frames, gold', [(1, 2, False), (3, 2, True), (1, 1, None)])
@pytest.mark.usefixtures('slow_looks')
def test_complete_panel_exits_then_opens_the_earned_chests(monkeypatch, stars, frames, gold):
    """12055 09:15: 4/10 showed COMPLETE with one star for 60 s, nothing recognised it."""
    from tasks.explore.minigames import rewards

    ui, spec, holes, _ = _playback(monkeypatch, [])
    page = _complete(stars)
    screens = [page] * frames + ['world'] * 3

    def loop(**kw):
        for screen in screens[:]:
            screens.pop(0)
            ui.device.image = page if screen is page else np.zeros((720, 1280, 3), np.uint8)
            ui.screen = screen
            yield None

    ui.loop = loop
    ui.score = None
    ui.is_in_main = lambda: ui.screen == 'world'
    collect = Mock(return_value=DONE)
    monkeypatch.setattr(rewards, 'collect_result', collect)
    mole._play(ui, spec, holes, POST)
    if gold is None:
        ui.device.click.assert_not_called()
        collect.assert_not_called()
    else:
        assert ui.device.click.call_args.args[0].name == 'T24_RESULT_EXIT'
        assert tuple(ui.device.click.call_args.args[0].button) == (425, 570, 540, 596)
        collect.assert_called_once_with(ui, spec, gold=gold)


def _sunlit():
    image = np.full((720, 1280, 3), (207, 165, 102), np.uint8)
    image[501:561, 801:861] = get_button(mole.MG_MOLE_UNLOCKED).templates[0].image
    return image


def test_t24_pl12055_sand_colour_behind_white_reticle_does_not_mask_a_real_lock():
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=_sunlit())
    assert not ui.is_field_locked_on()
    assert not mole._locked(ui)
    # A real selected target has a pronounced dark ring and gold interior.
    patch = ui.device.image[501:561, 801:861]
    patch[(24 ** 2 <= mole._R2) & (mole._R2 <= 28 ** 2)] = (55, 51, 42)
    assert ui.is_field_locked_on() and mole._locked(ui)
    # Bare ground, no button at all
    ui.device.image[:] = (207, 165, 102)
    assert not mole._locked(ui)


@pytest.mark.parametrize('riding', [False, True])
def test_yellow_ground_behind_the_saddle_is_no_ride(riding):
    """PL12056 19:14 and PL20015 22:47: 260-300 yellow pixels from the grass and sand behind the white saddle."""
    from tasks.map.control.state import MOUNT_AREA

    ui = WorldMinigames.__new__(WorldMinigames)
    image = np.full((720, 1280, 3), (235, 195, 110), np.uint8)
    x1, y1, x2, y2 = MOUNT_AREA
    image[y1 + 12:y2 - 12, x1 + 12:x2 - 12] = (240, 200, 90) if riding else (245, 245, 245)
    ui.device = SimpleNamespace(image=image, stuck_record_add=lambda *a: None)
    assert ui.is_mounted() == riding


@pytest.mark.parametrize('ground, rim', [((140, 130, 77), 14), ((205, 175, 100), 7)])
def test_white_reticle_on_yellow_grass_is_idle(ground, rim):
    """PL12056 19:14 grass and PL20505 07:25 wheat behind the idle button."""
    ui = WorldMinigames.__new__(WorldMinigames)
    image = np.full((720, 1280, 3), ground, np.uint8)
    template = get_button(mole.MG_MOLE_UNLOCKED).templates[0].image
    patch = image[501:561, 801:861]
    patch[mole._RIM] = np.clip(patch[mole._RIM].astype(int) + rim, 0, 255)
    patch[mole._arrow_mask()] = template[mole._arrow_mask()]
    ui.device = SimpleNamespace(image=image)
    assert not ui.is_field_locked_on()
    assert not mole._locked(ui)
    assert mole._reticle_idle(image)
    # Without its white arrow heads it is not the idle button
    patch[mole._arrow_mask()] = (210, 170, 60)
    assert not mole._reticle_idle(image)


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
        # Read every 0.1 s during the round, back to the default after it
        assert [c.args for c in ui.device.screenshot_interval_set.call_args_list] == [(.1,), ()]


@pytest.mark.parametrize('rows_after_step', [True, False])
def test_no_reading_row_at_the_board_takes_one_step_towards_the_field(monkeypatch, rows_after_step):
    """12055 14:14: drop-landed 1.5 m east of the board, no interaction row."""
    ui, spec = _session(monkeypatch)
    sign = spec.object_world_pos(spec.objects_by_spawner(6040761)[0])
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=(sign[0] + 1.2, sign[1] + 1.), camera=0., similarity=.96, inlier=.67))
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now))
    pulse = Mock()
    monkeypatch.setattr(mole, 'walk_pulse', pulse)

    def frames(**kw):
        for i in range(16):
            clock.now = i * .5
            yield None

    ui.loop = frames
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: (
        ('阅读', 'sign') if rows_after_step and pulse.called else None))
    assert mole.observe_mole(ui, spec) == FAILED
    pulse.assert_called_once()
    _, heading, milliseconds = pulse.call_args.args
    # To 1.2 m in front of the board towards the field: about 1.1 m west of where it landed
    assert milliseconds == pytest.approx(470, abs=40) and -85. < (heading + 180.) % 360. - 180. < -70.
    if rows_after_step:
        ui.device.click.assert_called_once_with('sign')
        ui._mg_diag.assert_not_called()
    else:
        ui.device.click.assert_not_called()
        ui._mg_diag.assert_called_once_with(spec, 'no_read')


@pytest.mark.parametrize('state', ['out', 'away', ''])
def test_follower_put_away_for_the_round_and_back_after(monkeypatch, state):
    """12056 00:11: the follower kibo hovered over the near holes and hid their question marks."""
    ui, spec = _session(monkeypatch)
    ui.follower_state = lambda: state
    played = Mock(return_value=FAILED)
    monkeypatch.setattr(mole, '_read_and_play', played)
    assert mole.observe_mole(ui, spec) == FAILED
    played.assert_called_once()
    if state == 'out':
        assert [c.args for c in ui.follower_set.call_args_list] == [(False,), (True,)]
    else:
        ui.follower_set.assert_not_called()


@pytest.mark.usefixtures('slow_looks')
def test_complete_panel_waits_for_its_stars_and_counts_the_score(monkeypatch):
    """20016 09:12: 6/8 read 0/3 stars, the stars had not lit yet."""
    from tasks.explore.minigames import rewards

    ui, spec, holes, _ = _playback(monkeypatch, [])
    page = _complete(0)
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now))
    screens = ['game'] * 3 + ['panel'] * 10 + ['world'] * 3
    clicked = []

    def loop(**kw):
        for i, screen in enumerate(screens):
            clock.now = i * .45
            ui.score = 6 if screen == 'game' else None
            ui.device.image = page if screen == 'panel' else np.zeros((720, 1280, 3), np.uint8)
            ui.screen = screen
            yield None

    ui.loop = loop
    ui.score = 6
    ui.is_in_main = lambda: ui.screen == 'world'
    ui.device.click = Mock(side_effect=lambda b: clicked.append(clock.now))
    collect = Mock(return_value=DONE)
    monkeypatch.setattr(rewards, 'collect_result', collect)
    mole._play(ui, spec, holes, POST)
    # The panel came at 1.35 s; no exit before 3 s of it, then 6/10 counts as two stars (tiers 3, 6)
    assert clicked and clicked[0] >= 1.35 + 3.
    collect.assert_called_once_with(ui, spec, gold=False)


@pytest.mark.parametrize('to', [(1150, 100), (150, 360), (640, 200), (1100, 330)])
@pytest.mark.parametrize('at', [(450, 260), (230, 120)])
def test_plates_are_seen_wherever_a_mole_is_struck_at(at, to):
    """With the icon a species gets with its first catch, and without it. 15 of 35 holes stood outside the old band"""
    plates = image_load(str(Path(__file__).parents[2] / 'collection' / 'kibo' / 'plate_names.webp'))
    image = np.full((720, 1280, 3), 60, np.uint8)
    image[to[1] - 40:to[1] + 50, to[0] - 100:to[0] + 60] = plates[at[1] - 40:at[1] + 50, at[0] - 100:at[0] + 60]
    found = mole._plates_near(image)
    assert found and math.dist(found[0].icon, to) < 40


def test_no_swing_at_the_first_sign_of_a_special_kibo(monkeypatch):
    """field_special_kibo() looks once a second, the picture of a swing may be one where nobody looked"""
    monkeypatch.setattr(mole, '_plates_near', lambda image: [])
    looks = []

    def look(**kwargs):
        looks.append(kwargs)
        ui._special_hits = 1

    ui = SimpleNamespace(_special_hits=0, special_look=look)
    guard = mole._Guard(ui)
    assert not guard.clear(None) and looks == [dict(interval=0., fight=True)]
    # Looked at twice, one picture would count as two
    guard.seen = -math.inf
    assert not guard.clear(None) and len(looks) == 1
    ui._special_hits, ui.special_look = 0, lambda **kw: None
    guard.seen = -math.inf
    assert guard.clear(None)


def test_round_frames_search_plates_every_2_s_and_before_a_swing(monkeypatch):
    """12056 18:42: plates took 123 ms of a frame."""
    ui, spec, holes, fix = _playback(monkeypatch, [0] * 12)
    searched, clears = [], []
    monkeypatch.setattr(mole, '_plates_near', lambda image: searched.append(1) or [])
    seen = []
    monkeypatch.setattr(mole.logger, 'info', lambda text: seen.append(text))
    ui.pilot.act.side_effect = lambda clear: clears.append(clear)
    ui.special_look = lambda **kw: None
    assert mole._play(ui, spec, holes, POST) == FAILED
    # 12 frames .45 s apart over 4.95 s: at 0, 2.25 and 4.5 s
    assert len(searched) == 3
    assert clears[0]() and len(searched) == 4
    monkeypatch.setattr(mole, '_plates_near', lambda image: [object()])
    assert not clears[0]()
    # A plate that one look misses still stands there
    monkeypatch.setattr(mole, '_plates_near', lambda image: [])
    assert not clears[0]()
    mole.time.monotonic = lambda: 1000.
    assert clears[0]()
    assert any('12 frames read in median' in t and 'screenshots median' in t for t in seen)
